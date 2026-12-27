"""Decide which application families can pause and apply recoverable stops."""
import os
import signal
import sys
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from functools import partial

from app_freezer import UnsafeScope, inspect_scope
from desktop import (
    focused_clients,
    inhibitor_apps,
    inhibitor_matches,
    omarchy_idle_status,
    visible_clients,
    x11_clients,
)
from suspension import transition
from vs_policy import Policy, load_policy
from vs_processes import (
    Process,
    app_families,
    app_name,
    matches,
    own_display,
    pin,
    process_snapshot,
)


class View:
    """What is on screen, for one decision. Gaming keeps hidden_since
    between decisions and reads next_deadline afterwards."""
    def __init__(self, gaming=False, visible=None, delay=0, source=None, reason='on screen'):
        self.gaming, self.visible, self.delay = gaming, visible, delay
        # source() re-reads the protected PIDs; reason names them in the log.
        self.source, self.reason = source or visible_clients, reason
        self.last = None
        self.hidden_since = {}
        self.now = time.monotonic()
        self.next_deadline = None
        self.seen = set()

    def hidden_deadline(self, root):
        """Count hidden time even while a worker or player keeps the app awake."""
        key = (root.pid, root.started)
        self.seen.add(key)
        return self.hidden_since.setdefault(key, self.now) + self.delay

    def due(self, deadline):
        """Only eligible families need a wakeup at their deadline."""
        if deadline <= self.now:
            return True
        self.next_deadline = min(self.next_deadline or deadline, deadline)
        return False

    def forget_unseen(self):
        for key in set(self.hidden_since) - self.seen:
            del self.hidden_since[key]
        self.seen = set()


# Every family stays running: Stay Awake is on, or Omarchy's state is unknown.
KEEP_ALL = 'keep all'


def inhibitor_vetoes(policy):
    """Read Omarchy's keep-awake state once for this freeze decision.

    Returns None when inhibitors are overridden (the default) or Omarchy is
    not in use, KEEP_ALL when nothing may be frozen, otherwise the app names
    holding ScreenSaver inhibits. Unreadable state keeps apps running.
    """
    if not policy.respect_inhibitors or not policy.omarchy:
        return None
    try:
        status = omarchy_idle_status()
    except RuntimeError as error:
        print(f'{error}; keeping apps running', file=sys.stderr, flush=True)
        return KEEP_ALL
    if status['stayAwake'] or status.get('stayAwakeStateLoaded', True) is not True:
        print('Omarchy Stay Awake is on; keeping apps running', flush=True)
        return KEEP_ALL
    return inhibitor_apps(status)


def exemption(root, members, policy, playing, view=None, vetoes=None):
    """Any protected member keeps the whole family running."""
    names = set().union(*(p.names for p in members))
    gaming = view is not None and view.gaming
    if any(p.scope and p.scope != root.scope for p in members):
        return 'multiple displays'
    if matches(('Hyprland', 'Xorg', 'Xwayland', 'quickshell', 'qs', 'systemd'), names):
        return 'desktop or session manager'
    if matches(policy.ignore, names):
        return 'ignored'
    if gaming and matches(policy.gaming_ignore, names):
        return 'in gaming_ignore'
    if view is not None:
        if view.visible is None:
            return 'window list unknown'
        if any(p.pid in view.visible for p in members):
            if gaming:
                view.hidden_since.pop((root.pid, root.started), None)
            return view.reason
    if any(p.pid == os.getpid() for p in members):
        return 'controller'
    if gaming:
        deadline = view.hidden_deadline(root)
    if vetoes and any(inhibitor_matches(app, members) for app in vetoes):
        return 'keeping screen awake'
    if policy.worker_exceptions and any(matches(policy.background_workers, p.worker_names) for p in members):
        return 'background worker'
    if matches(policy.protect_media, root.names):
        if playing is None:
            return 'media unknown'
        if any(p.pid in playing for p in members):
            return 'playing'
    if gaming and not view.due(deadline):
        return f'off screen for less than {view.delay} s'
    return None


@dataclass
class Family:
    root: Process
    members: list[Process]
    reason: str | None
    source: str
    keys: set = field(default_factory=set)

    @property
    def name(self):
        return app_name(self.root)


@dataclass
class Decision:
    policy: Policy
    playing: set | None
    gaming_view: View | None
    vetoes: list[str] | str | None
    worker_watch: Callable | None = None
    views: dict = field(default_factory=dict)

    def view_for(self, display):
        if self.gaming_view is not None or self.policy.protect == 'none':
            return self.gaming_view
        if display not in self.views:
            focused = self.policy.protect == 'focused'
            source = focused_clients if focused else visible_clients
            if not own_display(display):
                source = partial(x11_clients, focused, display)
            self.views[display] = View(visible=source(), source=source,
                                       reason='focused' if focused else 'on screen')
        return self.views[display]

    def evaluate(self, root, members):
        if self.vetoes == KEEP_ALL:
            return 'Stay Awake or inhibitor status unavailable'
        return exemption(root, members, self.policy, self.playing, self.view_for(root.scope), self.vetoes)

    def refresh(self, view, display, plan, journal):
        """A late fork can reveal a newly protected window in another family."""
        previous, view.visible = view.visible, view.source()
        if previous == view.visible:
            return
        if view.visible is None and view.gaming:
            raise RuntimeError('Gaming cannot tell which windows are on screen')
        view.last = None  # Reconcile the new screen at the next Gaming event.
        for family in plan:
            if family.reason or family.root.scope != display:
                continue
            family.reason = self.evaluate(family.root, family.members)
            if family.reason:
                journal.keep.difference_update(family.keys)
                self.kept(family)

    def plan(self, display=None):
        skipped = []
        candidates = app_families(process_snapshot(), self.policy, display, skipped)
        families = [Family(root, members, self.evaluate(root, members), source)
                    for root, members, source in candidates]
        return families, skipped

    def kept(self, family):
        reason = family.reason
        if reason == 'background worker' and self.worker_watch is not None:
            for proc in family.members:
                if matches(self.policy.background_workers, proc.worker_names):
                    self.worker_watch(proc)
        if reason in ('playing', 'media unknown'):
            reason += ' (protect_media)'
        print(f'Kept {family.name} (PID {family.root.pid}): {reason}', flush=True)


class Cancelled(Exception):
    pass


def check_input(interrupted):
    if interrupted is not None and interrupted():
        raise Cancelled


def apply_scope(family, scope, journal, interrupted):
    """Pin the validated membership through freeze, then check for races."""
    with ExitStack() as fds:
        verified = set()
        for proc in family.members:
            try:
                fds.callback(os.close, pin(proc))
                verified.add(proc.pid)
            except (FileNotFoundError, ProcessLookupError):
                if proc is family.root:
                    raise
        if not scope.valid(verified):
            raise UnsafeScope('scope changed before freeze')
        check_input(interrupted)
        key = journal.claim_scope(scope.path, family.root.scope, family.name,
                                  len(family.members), scope.inode)
        family.keys.add(key or f'scope:{scope.path}:{scope.inode}')
        if not key:
            return
        try:
            check_input(interrupted)
        except Cancelled:
            journal.discard(key)
            raise
        # Only retain a freeze once its membership is confirmed. Any error
        # (including an unreadable subtree) leaves it queued for release.
        journal.keep.discard(key)
        scope.freeze()
        check_input(interrupted)
        if not scope.valid(verified):
            raise UnsafeScope('scope changed during freeze')
        journal.keep.add(key)


def signal_batch(journal, batches, interrupted):
    """Stage only this batch. Journal every request before sending any SIGSTOP."""
    pending = {}
    with ExitStack() as fds:
        try:
            for family, members in batches:
                for proc in members:
                    try:
                        fd = pin(proc)
                        fds.callback(os.close, fd)
                        key = journal.prepare(proc, family.root.scope, family.name)
                    except (FileNotFoundError, ProcessLookupError, PermissionError):
                        if proc is family.root:
                            break
                        continue
                    family.keys.add(f'pid:{proc.pid}:{proc.started}')
                    if key is not None:
                        pending[key] = fd
            check_input(interrupted)
            journal.commit()
            for key, fd in list(pending.items()):
                check_input(interrupted)
                del pending[key]
                try:
                    signal.pidfd_send_signal(fd, signal.SIGSTOP)
                except ProcessLookupError:
                    journal.discard(key)
                except OSError:
                    journal.discard(key)
                    raise
        finally:
            for key in pending:
                journal.discard(key)


def descendants(children, root):
    seen = {root}
    stack = [root]
    while stack:
        for child in children.get(stack.pop(), ()):
            if child.pid not in seen:
                seen.add(child.pid)
                stack.append(child.pid)
                yield child


def catch_up(journal, plan, batches, decision, interrupted):
    """Recheck new children and any family affected by a window change."""
    for attempt in range(3):
        families = [family for family, _ in batches]
        check_input(interrupted)
        snapshot = process_snapshot()
        children = {}
        for proc in snapshot.values():
            children.setdefault(proc.ppid, []).append(proc)
        batches = []
        refreshed = set()
        for family in families:
            root = snapshot.get(family.root.pid)
            if (root is None or root.started != family.root.started
                    or (root.scope and root.scope != family.root.scope)):
                journal.keep.difference_update(family.keys)
                continue
            if not family.keys or family.reason:
                continue  # Could not pin the root.
            if not root.scope:
                root.socket_display = family.root.socket_display
            known = {(p.pid, p.started) for p in family.members}
            members = [root, *descendants(children, root.pid)]
            late = [p for p in members if (p.pid, p.started) not in known]
            if not late:
                continue
            view = decision.view_for(root.scope)
            if view is not None and view not in refreshed:
                decision.refresh(view, root.scope, plan, journal)
                refreshed.add(view)
                if family.reason:
                    continue
            family.members = members
            family.reason = decision.evaluate(root, members)
            if not family.reason and attempt == 2:
                family.reason = 'membership still changing'
            if family.reason:
                journal.keep.difference_update(family.keys)
                decision.kept(family)
            else:
                batches.append((family, late))
        if not batches:
            return
        signal_batch(journal, batches, interrupted)


def apply_plan(journal, families, decision, interrupted):
    batches = []
    for family in families:
        check_input(interrupted)
        if decision.policy.debug:
            print(f'Found {family.name} (PID {family.root.pid}) via {family.source}, '
                  f'{len(family.members)} processes', flush=True)
        if family.reason:
            decision.kept(family)
            continue
        try:
            scope = inspect_scope(family.root.pid, [p.pid for p in family.members])
            if scope is not None:
                apply_scope(family, scope, journal, interrupted)
            else:
                members = sorted(family.members, key=lambda p: p.pid != family.root.pid)
                batches.append((family, members))
        except (UnsafeScope, FileNotFoundError, ProcessLookupError, PermissionError) as error:
            family.reason = str(error) or 'exited or inaccessible'
            decision.kept(family)
    if batches:
        signal_batch(journal, batches, interrupted)
        catch_up(journal, families, batches, decision, interrupted)
    check_input(interrupted)


def app_signal(name, display=None, playing=None, policy=None, worker_watch=None, view=None,
               interrupted=None):
    """Resume from the journal alone, or plan and reconcile a pause."""
    with transition(display) as journal:
        if name == 'SIGCONT':
            journal.activity = 'active'
            return
        policy = policy if policy is not None else load_policy()
        journal.activity = 'gaming' if view and view.gaming else 'idle'
        journal.hide_not_responding = policy.hide_not_responding
        journal.restore_dialog_seconds = policy.restore_dialog_seconds
        decision = Decision(policy, playing, view, inhibitor_vetoes(policy), worker_watch)
        try:
            families, skipped = decision.plan(display)
            for proc in skipped:
                print(f'Kept {app_name(proc)} (PID {proc.pid}): unknown display', flush=True)
            apply_plan(journal, families, decision, interrupted)
        except Cancelled:
            journal.keep.clear()
            journal.activity = 'active'
            print('Activity changed; pause abandoned', flush=True)
        finally:
            if view is not None and view.gaming:
                view.forget_unseen()

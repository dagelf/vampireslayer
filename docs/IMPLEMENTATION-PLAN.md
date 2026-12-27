# Vampire Slayer suspension and recovery plan

Original plan for 1.5.0 against `9e13bf4`. See [validation](VALIDATION.md)
for results and limitations. The final release also adds a configurable
10-second grace period before restoring the Hyprland dialog.

The goal is to stop unnecessary browser and Electron work while the user is
away or gaming. Keep resume fast, respect explicit exceptions across the
whole family, and leave unrelated processes alone. Keep the idle path event
driven with no periodic scans, new daemon, dependencies or policy switches.

## Defaults and compatibility in 1.5.0

For the current Watching default, see [window protection](../README.md#window-protection).

| Situation | Proposed behavior |
| --- | --- |
| Watching | Keep `idle_minutes = 1` and `protect_visible = false`. Pause eligible visible and playing apps too. Input resumes that display. Skip window queries by default. |
| Gaming | Keep `gaming_seconds = 30` of continuous time off screen. A shown window anywhere in the family resets the timer and resumes it. Preserve zero delay and the immediate one-shot `gaming` command. |
| Exceptions | Keep `ignore`, `gaming_ignore` and `protect_media` empty. Keep worker exceptions and inhibitor handling off. Start no media helper for an empty list. Keep the shipped targets and Electron detection. |
| Missing information | Skip ambiguous families. If visibility is required and unknown, release owned pauses on the affected display. Keep default Watching independent of this check. Unknown playback protects only selected roots. |
| Recovery | Keep `hide_not_responding = true`. Restore the saved setting in its originating session. Preserve Suspended across login and never auto-start Gaming. |

Keep existing TOML syntax, CLI overrides, IPC fields, service commands and
recovery records readable. Preserve personal files and the current meaning of
omitted keys in partial TOML files. In particular, a custom policy must never
silently acquire the entire shipped target list.

## 1. Isolate tests and protect session state

Create a shared fixture for tests that can open the journal, start a watcher
or invoke the plugin. Give each test temporary runtime, config and state
directories. Pass them to child processes, including private bus wrappers.
Resolve paths inside the fixture lifetime. Replace the import-time environment
mutation in `tests/test_background_suspend.py` with scoped changes that restore
the caller's environment. Keep real systemd and browser checks opt-in.

In `suspension.py`, preserve the saved dialog record when the caller has no
Hyprland signature. A missing signature cannot establish that a session ended.
Keep the existing behavior for a confirmed replacement session and retry a
failed restore. Always allow process recovery independently of dialog recovery.

**Acceptance.** Seed a simulated outer runtime with `stops.json`, `anr.json`
and `activity.json`. Run representative tests and their subprocesses in a
nested runtime. Assert the outer files are byte-identical and no outer target
was signalled. Test recovery without a signature followed by restoration in
the original session.

## 2. Make visibility and Gaming decisions reliable

- Validate Hyprland monitor and client data in `desktop.py`. Require usable
  active workspace information for each monitor, valid nonempty names for
  assigned workspaces and valid owner PIDs for visible windows. Allow the
  normal empty special workspace, pinned windows, and hidden or unmapped rows.
  Distinguish a valid empty client list from missing monitors or an unplaceable
  mapped client. Return unknown for ambiguous data.
- Share the decision between `list`, Watching and Gaming. Gaming releases
  pauses and reports its existing visibility error. With `protect_visible`
  enabled, Watching keeps that display running, logs why and retries on the
  next decision. This changes the current opt-in behavior on unsupported
  desktops. Document it in the README and sample TOML.
- In `gaming_watch()`, treat window opens and closes as potential changes to
  family membership. Force one discovery per event batch even when visible
  PIDs are unchanged. Keep the cache for redundant workspace events and
  ignore focus noise. Track deadlines by root PID and start time, retain
  existing hidden timers, and remove vanished roots. Outside Hyprland keep
  the documented event limitations.

**Acceptance.** Cover missing workspace fields, no monitors, valid empty
workspaces, multiple monitors, pins and scratchpads. Exercise loss of visibility
while paused. Verify hidden launches in
`tests/test_gaming.py::test_hidden_open_forces_one_decision_per_batch`.
With a fake clock and no other pending deadlines, open a hidden app, verify
it runs at 29 seconds and pauses at 30, then show it and check immediate
resume. Repeat with close, PID reuse and a burst of duplicate events.

## 3. Separate decisions from freezing and signalling

Split the current `app_signal()` and `freeze_family()` paths into three steps.

1. **Discover and decide.** Build one owned-process snapshot and parent index.
   Produce a decision per family containing root and member identities,
   display, reason and proposed action. Share the eligibility logic with the
   read-only preview. Keep timers and helper subscriptions outside the policy
   evaluator. Planning must never write the journal or stop an app.
2. **Validate.** Recheck PID start times with pidfds, scope inode, membership
   and existing stop state. Remove the same-directory orphan heuristic, even
   for private install directories. For an ordinary scope, require every
   live member to belong to the validated family. If unrelated members share
   it, use pidfds only for proven family members. For dedicated launch scopes,
   include owned reparented helpers in policy checks and skip the whole scope
   if membership cannot be established. Never fall back to signals after an
   attempted freeze or for an ambiguous dedicated scope. Replace the ordinary
   scope test that currently treats a neighboring crash reporter as proof of
   ownership. Keep separate coverage for verified descendants.
3. **Apply and reconcile.** Check for pending Wayland activity after discovery,
   immediately before each freeze or signal batch and between late-child
   passes. Record targets atomically before acting. Track unsent, attempted
   and previously owned stops separately. On cancellation, discard unsent
   claims, stop further work and release owned pauses for that display.
   Reconcile in error paths too. Retain uncertain or failed releases for
   recovery. Never thaw a foreign freeze or resume a pre-stopped process.
   Input can race an in-flight system call. Check again on return and undo
   any completed stop promptly.

For late children, retain the three-pass bound. Rebuild the parent index once
per snapshot, use a set of `(pid, started)` identities to avoid duplicate
work, and re-evaluate the complete changed family before stopping new members.
Refresh required visibility data for changed families. If media or window
updates are queued, return to the event loop to consume them before applying
a stale decision. Check scope membership again after freezing and thaw on
an unexpected change. This limits the race between validation and the
kernel freeze, though it cannot eliminate a transient stop in that interval.

When a family gains an exemption, release its owned stops and register any
worker watches. If membership keeps changing beyond the bound, release the
affected family and log the reason. Close pidfds on every exit. Keep ordinary
resume independent of process discovery, TOML and desktop queries.

**Acceptance.** Extend `tests/test_freezer.py` and `tests/test_safety.py`.

| Fixture | Required result |
| --- | --- |
| Unrelated orphan beside the target in `/usr/bin` or `/opt/app` | No scope freeze. Only verified family PIDs may be stopped. |
| Dedicated scope with an ignored reparented helper | Entire family stays running. |
| Late ignored child, worker, protected player, visible child or conflicting display | No stop of the protected child. Release earlier family stops. An ordinary new child still pauses. |
| Input before the first action, between scopes or during a freeze | Zero actions before commitment if cancelled early. Otherwise no subsequent stops and prompt recovery of owned work. |
| Crash, reused PID, replaced scope, failed thaw or other display | Existing recovery guarantees hold. Status counts reflect remaining records. |
| Many roots and helpers | One parent index per snapshot, no repeated pinning of unchanged targets within a pass, no scan on resume. |

## 4. Make configuration changes predictable

Use `vs_policy.py` for path selection, validation and scalar defaults in both
the watcher and plugin. Keep shipped app lists in `background-suspend.toml`.
Have QML display service values once initialized. Test the bundled file,
plugin status and widget against the same defaults, including explicit zero.

Watch delete and move-away events as well as close-write and move-in. Drain
each batch and resolve the effective path again. For a missing personal file,
allow a proposed 250 ms one-shot grace period for editor replacements. Cancel
it on a completed save. If still absent, load validated bundled defaults and
log the change. This can remove personal exceptions. A missing explicit
`--config`, invalid replacement or unreadable fallback retains the last good
policy and warns. Preserve startup errors when no valid policy exists.
Use the selector's nearest deadline and a GLib one-shot source so neither
consumer sleeps through input. Reapply CLI overrides on every load.

**Acceptance.** Extend `tests/test_reload.py` for deletion, rename away,
replacement across event batches, invalid edits, recreation and explicit
paths. Verify watcher and widget converge, replacements within the grace
period never apply bundled defaults, and helper restarts occur only for
changed subscriptions.

## 5. Finish the refactor and verify delivery

- Keep `background-suspend` as the CLI. Extract discovery, family decisions,
  media handling and event loops in small commits. Keep desktop queries in
  `desktop.py`, scope operations in `app_freezer.py` and recovery in
  `suspension.py`. Update test patches at the new call sites and migrate
  live test imports before removing compatibility exports.
- Share subprocess termination, bounded wait, kill, reap and pipe cleanup
  across media consumers and desktop sessions. Exercise helper EOF, timeout
  and startup failures. Retire `mapped_clients()`, `scope_members()` and
  `Journal.stop()` after moving useful coverage and verifying callers.
- Triage Ruff findings separately from behavior changes. Preserve intentional
  callback error handling and check subprocess outcomes explicitly. Run
  ShellCheck and Qt 6 lint. Record any missing import metadata.
- Run the full Python suite after every step. Before release, check the Git
  archive contains all runtime imports, run the offscreen QML smoke test and
  Omarchy validation on a supported host, then exercise disposable PID and
  scope targets through idle, input, Gaming, reload, stop and forced exit.
  Record results and untested cases in `docs/VALIDATION.md`.

**Release gate.** Confirm no periodic wakeups without events or deadlines,
no unintended signals in the fixtures and no unrecovered owned stops after
successful cleanup. Update the README's scope, visibility, cancellation and
reload guarantees. For rollback, stop the watcher and run the current
`background-suspend resume` before restoring the previous version. Preserve
personal configuration and any unresolved recovery records.

# Vampire Slayer on Omarchy before 1.3.0

This is the pre-fix review. See the [1.3.0 test results](VALIDATION.md) for the changes and remaining limits.

**Recommendation — hold off on enabling it for a daily Chrome profile.** Both revisions missed packaged Chrome, Chromium and a minimal Electron app in a real Wayland session. A second problem deserves fixing first. After a crash, cleanup can leave an app stopped or resume one the user stopped independently. Expanding detection would expose more apps to that risk.

This review compares [7279e7c](https://github.com/dagelf/vampireslayer/tree/7279e7c) with local commit `4fa977d`, six commits later. Both manifests say 1.2.0. Code references below use the local revision. I used temporary profiles, a private D-Bus and isolated displays. I did not install or enable the plugin, signal a browser, or test on the original Omarchy desktop.

## What the real apps showed

I ran each revision's `background-suspend list --config ./background-suspend.toml` with its own defaults. The table shows the main process in a headless Mutter 51.2 Wayland session with XWayland disabled. The byte and connection counts come from one run and may vary.

| Launch | Main process environment | Listed by 7279e7c / 4fa977d | Connections to test Wayland socket |
| --- | --- | --- | ---: |
| Google Chrome 154.0.8037.57 via `google-chrome` | 665 bytes, all zero | No / No | 2 |
| Same launcher with `--no-startup-window --keep-alive-for-test` | 665 bytes, all zero | No / No | 2 |
| Chromium 158.0.8127.107 via `/usr/bin/chromium` | 597 bytes, all zero | No / No | 2 |
| Electron 44.11.2 with a blank BrowserWindow | 591 bytes, all zero | No / No | 2 |
| Firefox 161.0.1 | `WAYLAND_DISPLAY` present | Yes / Yes | 1 |

The launch path matters. On Xvfb, both revisions missed the packaged Google Chrome launcher twice and detected the same build started directly through `/opt/google/chrome/chrome` twice. They missed Chromium and detected Firefox. A test that launches only the Chrome executable could pass while desktop launches still fail. The no-window Chrome test needed the keep-alive flag because a clean profile exited without it. Actual background profiles and individual Electron products still need checking.

Linux exposes the [original environment memory](https://man7.org/linux/man-pages/man5/proc_pid_environ.5.html). [Chromium's Linux process-title code](https://github.com/chromium/chromium/blob/main/base/process/set_process_title_linux.cc) can relocate environment strings and overwrite that area. A zeroed file does not imply that the app has lost its display connection.

In [background-suspend](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/background-suspend#L154), `app_families()` rejects candidates without a display **before** checking names or Electron bundles. The newer code merges dedicated scopes only after finding a root. [app_freezer.py](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/app_freezer.py#L10) accepts specific launch scopes, excluding normal `app-com.google.Chrome-…scope` units. Neither an extra name in TOML nor the new launcher by itself resolves missing display evidence.

### A more precise fallback than app.slice

[systemd defines app.slice](https://systemd.io/DESKTOP_ENVIRONMENTS/) as a grouping for normal user apps. It carries no Wayland socket or X display identifier. Treating the whole slice as local risks pausing a different session. Window lists also miss clients without windows.

For a known, same-user candidate with missing display information, check for a live connection to the current compositor. The [read-only probe](../tests/wayland_probe.py) matches both ends of an established Unix socket by inode and checks the process's own file descriptors. It found every connection shown above. Changing the requested display to a nonexistent name yielded zero matches in all five cases. The probe reports the PID, counts and key names without exposing environment values.

Run these checks in the intended Wayland session with a known main PID in place of 12345. The second command uses the installed user policy if present.

```sh
python3 tests/wayland_probe.py 12345
./background-suspend list
```

A positive result is evidence of a connection. Zero means inconclusive. The diagnostic uses [ss](https://man7.org/linux/man-pages/man8/ss.8.html) and assumes a conventional named compositor socket and unnamed client. For production, take one [socket diagnostic snapshot](https://man7.org/linux/man-pages/man7/sock_diag.7.html) per transition, verify the compositor endpoint and process identity, and skip conflicting or ambiguous matches. Keep separate X11/VNC attribution. Show skipped candidates and reasons in the preview. Detection should never grant permission to freeze an arbitrary scope.

## First fix recovery

[The controller](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/plugin-service#L45) runs `resume` in ExecStopPost. [The backend](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/background-suspend#L755) parses the current TOML before recovery and [reselects families](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/background-suspend#L241) using the current rules. The watcher also sends a broad SIGCONT on startup. A pidfd protects against PID reuse. It cannot tell who stopped an app.

I exercised the actual signal path on a disposable Python child named `firefox`, restricting the snapshot to that child and stubbing out systemd scope operations. Both revisions behaved identically.

| Sequence | Result |
| --- | --- |
| Stop the child independently, then run the resume path | Exit 0, child resumed |
| Stop through the backend, add `firefox` to `ignore`, then resume | Exit 0, child still stopped |
| Try again with malformed TOML | Exit 2, child still stopped |
| Restore the original policy and resume | Exit 0, child resumed |

This simulates the cleanup path after loss of the original watcher. A graceful stop can still use the old in-memory policy. The test did not crash a real service. The local scope recovery also depends on successful config parsing and enumerates matching scope names regardless of which ones the watcher froze. The project's [validation notes](VALIDATION.md) already describe stopped helpers surviving a previous outage.

**Acceptance test.** Record which running processes or unfrozen scopes the watcher takes responsibility for, with restart-safe identity checks and a recovery path independent of TOML. Skip pre-stopped targets. Exercise forced exit, partial failure, policy edits, a vanished parent, PID reuse and externally stopped apps. Attempt remaining recoveries after one fails and surface unresolved entries. Signals cannot provide exclusive ownership if another tool stops the same process concurrently.

## Reconcile Omarchy policy

1. **Watching.** Use inhibitor-aware `get_idle_notification` on both Wayland versions. [The current helper](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/wayland_idle.py#L99) deliberately requests input-only events on v2. [The protocol](https://github.com/wayland-mirror/wayland-protocols/blob/main/staging/ext-idle-notify/ext-idle-notify-v1.xml) distinguishes the two requests. This addresses compositor inhibitors only. MPRIS Playing protects a matched family and cannot establish that a call or presentation is safe.
2. **Omarchy.** The reviewed [Quattro idle service](https://github.com/omacom/omarchy/blob/quattro/shell/plugins/services/idle/Service.qml) combines Stay Awake and ScreenSaver app inhibits in `idleEnabled`. Its status JSON exposes that as `enabled`. The [bar proxy](https://github.com/omacom/omarchy/blob/quattro/shell/shell.qml#L535) binds generic `enabled` to `target.enabled`, a different property. Request a reactive, read-only `idleEnabled` plus readiness signal for plugins. Until then, observe Stay Awake and recheck status before each freeze. A single query misses inhibitors arriving later. For continuous protection use a supported event feed or bounded checks while paused, resuming on inhibition or lost status. Verify fields against the installed shell version.
3. **Timing.** Make the 15-minute plugin threshold configurable and show its effective value in the tooltip. The standalone backend already accepts `run --minutes`. A lock deadline can pass even if locking fails. If lock-based operation is wanted, use confirmed lock and unlock events and define behavior when locking is disabled. Keep independent X11/VNC idle states.
4. **Gaming.** Use an explicit opt-in list. [Gaming](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/background-suspend#L704) currently acts across displays without checking focus or visibility. Exclude the default browser and [web-app host](https://github.com/omacom/omarchy/blob/quattro/bin/omarchy-launch-webapp) by default. A windowless browser can still receive a launch request. Protect families with mapped windows across workspaces and skip uncertain cases. Keep Hyprland's hang warnings enabled. Dialogs and blocked launches are plausible risks, unverified here.
5. **Password managers.** Remove `1password` and `bitwarden` from the shipped suspend list and explicitly ignore them. [Electron auto-detection](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/background-suspend#L149) can select a renamed bundle even after its list entry is removed. Existing personal TOML copies require a migration note. Check helper and agent names on actual installations.

## Bar and service reliability

- [Service.qml](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/Service.qml#L39) starts Watching on first observing inactive or failed. Persist the user's off choice separately from unit health. Keep Gaming session-only by default so a new login cannot immediately freeze apps.
- Media watcher EOF raises an error. [Idle helper EOF](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/background-suspend#L636) closes the session and leaves the watcher running. I reproduced a live watcher after the only synthetic XInput helper exited. The same handler covers Wayland. The bar can still say Watching with no working input source. Reconnect with backoff or exit on loss of the required session. Add bounded restart and distinguish failed, disconnected and intentionally suspended states. Restart-on-failure alone misses a live but disconnected watcher.
- A duplicate editor launch remains unproven. [The service](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/Service.qml#L29) checks `editor.running`, and the [existing QML test](https://github.com/dagelf/vampireslayer/blob/4fa977da039b7212b6dd2fe9c07da57213d6091d/tests/qml_smoke.py#L74) expects one edit. Retest with a fast-exiting editor and real bar routing before changing it.

## Verification limits

The current Python suite reported 49 tests, 4 skipped, no failures. Three skipped cases run through private-bus wrappers. The live systemd case was opt-in and stayed off. I did not rerun the QML smoke test, exercise Hyprland dialogs, verify the original user's bindings or measure power savings. Before release, test a real Omarchy launch, concurrent VNC, inhibition before and during suspension, and crash recovery with disposable apps.

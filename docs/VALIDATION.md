# Validation

## 1.7.0 — activity heatmap (2026-12-28)

- The Python suite ran 127 tests with 4 skips and no failures using
  `/usr/bin/python3`. New tests cover splitting intervals at local hours,
  away, Gaming and pause counts, away periods, recording only in the watcher,
  dropping malformed or year-old data, and validating `hover_view` and
  `click_view`.
- On Omarchy 4.6.1, the live bar opened the heatmap through
  `omarchy-shell dagelf.vampireslayer heatmap`, with history rebuilt from the
  service's journal: the hovered week showed active hours bright and away
  hours dark, and the summary line matched the journal's pauses. The restarted
  watcher wrote its start marker to `stats.json`. The card fit the screen
  with a margin and showed the weekly stats table, including the service's
  start, CPU time and memory.
- Not verified live: the hover card. `hyprctl dispatch movecursor` does not
  produce hover events on the bar, so it was not exercised.

## 1.6.1 — narrower worker exceptions

- The Python suite ran 128 tests with four skips and no failures. Private
  bus wrappers cover three skipped cases. The fourth requires live systemd.
- Disposable families verified that a Node.js child allows suspension unless
  explicitly added to the worker list. Cargo and rsync exits triggered fresh
  decisions in Watching and Gaming. A late ffmpeg child released the family.
- All eight combinations of the three commented worker groups loaded
  successfully with worker exceptions enabled. Ruff and `git diff --check` passed.

## 1.6.0 — focused by default (2026-12-27)

- The Python suite ran 127 tests with four skips and no failures. Private
  bus wrappers ran three skipped cases separately. The fourth requires live systemd.
- The release suite covers the commented default, both values and both key
  orders for `protect_visible`, live reload, widget status, README examples,
  multi-display previews, focus changes during a late fork, malformed window
  information and partial playback updates.
- A private Xvfb server exposed two windows with PIDs from disposable child
  processes. The CLI preview matched the observed process states for focus on
  either family, no focus, missing focus information and both boolean overrides.
  Missing focus information released existing stops.
- Firefox and Chromium previews passed on private Xvfb and headless Mutter.
  These discovery checks used `protect = "none"` because those fixtures
  cannot supply focus. Both Chromium previews used socket evidence.
- [PR #4](https://github.com/dagelf/vampireslayer/pull/4) reports a live
  Omarchy 4.6.1 and Hyprland 0.57.2 check. A focused terminal left Chrome
  and Firefox eligible with `"focused"`. Both were protected on the shown
  scratchpad with `"visible"`.
- Ruff, ShellCheck and QML syntax checks passed. Local Qt 6 lint lacked
  Quickshell and Omarchy imports. A live widget and Hyprland session were
  unavailable here. The optional systemd test could not connect to the user
  bus. No live user applications were paused.

## 1.5.0 — safer suspension and delayed dialog restoration (2026-12-27)

- The Python suite ran 119 tests with 4 skips and no failures using
  `/usr/bin/python3`. Private bus wrappers cover three of the skipped tests.
  The fourth is the opt-in systemd test.
- Disposable processes verified family exemptions after a late fork,
  worker exit, interrupted signal batches, hidden Gaming launches and
  recovery. Synthetic cgroups covered unrelated neighbors, PID reuse,
  unreadable membership, changed membership and failed freezes.
- Private Xvfb and headless Mutter previews identified Firefox and Chromium
  on both desktops. Chromium required socket evidence in both cases.
- With a fake `hyprctl` and the standalone timer fallback, the default
  restore ran 10.08 seconds after invoking resume. Simulated clocks covered
  a second pause, another display, a restarted watcher, an originally
  disabled dialog, zero delay and failed restoration.
- Ruff and ShellCheck passed. Qt 6 lint reported unavailable Quickshell and
  Omarchy imports. The full offscreen shell test and Omarchy validator
  require those tools, which were unavailable here.
- The live systemd check could not connect to the user bus (operation not
  permitted). Live scope freezing, the systemd timer and real Hyprland
  dialog timing remain unverified in this run. Earlier results below apply
  to previous releases.

## Local policy update (2026-12-27)

Run the Python suite with a private runtime directory and disposable fixtures.
Verify that Firefox and Chrome families both pause by default, even with
reported playback. Check selected roots, quoted wildcard playback, helper PIDs,
unknown status, pause totals, resumes and immediate changes on TOML saves.
The QML smoke test checks the idle and paused indicators. Earlier entries
below describe previous releases and their defaults.

## 1.4.0 — app on screen protected, Gaming redesigned (2026-12-26)

Live on Omarchy 4.6.1, Hyprland 0.57.2, with the Gaming loop
(`gaming-run`, `gaming_seconds = 5`) and a test policy matching only a
renamed copy of foot, so no other app could be touched. Two copies on a hidden
special workspace: one started by Hyprland (in Hyprland's own service cgroup,
so stopped process by process) and one through `uwsm app` (alone in
`app-Hyprland-vstestapp-*.scope`, so frozen as a scope).

| Time | Expected | Observed |
| --- | --- | --- |
| 2 s | Off screen under 5 s: running | Both running, dialog on |
| 7 s | Both paused | Process `T`, scope `cgroup.freeze` 1, dialog off |
| 8 s | Workspace shown: resumed | Both running, dialog on |
| +2 s hidden | Running | Both running |
| +6 s hidden | Paused again | Process `T`, scope frozen, dialog off |
| Stop | Everything resumed | Both running, dialog on |

`background-suspend list` against the real desktop reported Chrome and Firefox
as `keep: on screen`: both had windows on the shown scratchpad workspace.

The suite (86 tests, 4 opt-in skips) passes with `/usr/bin/python3`. New
tests cover visibility in Watching and Gaming, Gaming deadlines and its
event-only loop, `gaming_ignore`, an unknown screen pausing nothing, input
abandoning a pause before and after discovery, children forked after the scan,
Chromium helpers never becoming roots, ordinary app scopes freezing only when
the app is alone in them (orphaned helpers beside the binary included), the
dialog record surviving a refused restore and being dropped for another
Hyprland session, and the obsolete `gaming` key.

Not verified live: Watching's visibility check during a real idle period, and
abandoning a pause on real input. Both are covered by unit tests.

## 1.3.2 — hide Hyprland's "not responding" dialog while paused (2026-12-26)

Checked on Omarchy 4.6.1 with Hyprland 0.57.2 (Lua config), using a throwaway
foot window on a hidden special workspace, matched with `pgrep -x`:

- Control, dialog on: a stopped window got the dialog after 4.5 s (three missed
  pings), and the dialog closed by itself after SIGCONT.
- Dialog off during a 12 s stop, then on again immediately after SIGCONT,
  three runs: no dialog during the stop or in the 6 s after restoring.
- `hyprctl keyword` is gone on the Lua config; `hyprctl eval
  'hl.config({ misc = { enable_anr_dialog = false } })'` sets it at run time.
  Older configs fall back to `keyword`.

Unit tests (`NotRespondingTests`) cover hiding and restoring, a user who turned
the dialog off keeping it off, the setting off, no Hyprland, and restoring after
a run that died while apps were paused. The fixtures drop
`HYPRLAND_INSTANCE_SIGNATURE` so tests never change the live compositor.

Correction: `IsolatedBusTests` and `IsolatedMutterTests` failed only because
they were run with a separate Python 3.15 first on `PATH`, which lacks `dbus`.
With `/usr/bin/python3`, the interpreter the plugin uses, they pass.

## 1.3.1 — Omarchy 4.x IPC, overridable inhibitors, no polling (2026-12-26)

Checked on Omarchy 4.6.1 with Hyprland 0.57.2. The plugin was neither
installed nor enabled; nothing was signalled on the live desktop.

**Found in 1.3.0.** `omarchy-shell omarchy.idle status` returns "Target not
found" (exit 1) on Omarchy 4.6.1, whose idle service registers the IPC target
`idle`. Because the plugin always passed `--omarchy`, Watching would fail at
startup and stop after four restarts. The 1.3.0 test used a fake
`omarchy-shell` that accepted only `omarchy.idle`, so it could not catch this.

**Changes.**

- Status lookup tries `idle`, then `omarchy.idle`. The end-to-end test's fake
  shell now accepts only `idle status`.
- `respect_inhibitors` (default `false`). Off: ext-idle-notify v2 input-only
  idle, and Omarchy is never queried. On: inhibitor-aware idle, Stay Awake keeps
  every app running, and a ScreenSaver inhibit keeps only its holder's family
  running.
- No polling. Watching reads Omarchy's status once per freeze decision (idle
  start and media changes) instead of every two seconds. Gaming re-evaluates on
  Hyprland `openwindow`, `closewindow` and `minimized` events and on media
  changes, instead of running `hyprctl` and `omarchy-shell` every two seconds.
- Password managers are no longer hardcoded as exempt; the default `ignore` is
  empty and the TOML explains when to add them.
- Freezing writes the recovery record once per decision, before any signal,
  instead of once per process.

**Results.**

- Test suite: 69 tests, 4 skipped (the private-bus wrappers), no failures. Run
  in a separate user and PID namespace so no desktop process was visible.
  New tests cover the IPC fallback, per-app inhibitor matching, a single status
  read per idle event (counted by the fake shell), no queries when inhibitors
  are overridden, opcode 2 by default and opcode 1 when respected, and
  event-driven Gaming.
- Live preview (`list --omarchy`) on the desktop: Chrome found via its Wayland
  socket and kept while playing; Firefox eligible. Both settings report as
  expected ("overridden" or "respected").
- Live helper: Hyprland 0.57.2 accepted both the input-only and the
  inhibitor-aware request without a protocol error. Connecting to Hyprland's
  event socket succeeded.
- Observed on the desktop: a Chrome YouTube tab held a "Video Wake Lock"
  ScreenSaver inhibit and a Wayland idle inhibitor at the same time, and
  released both when playback stopped.

**Not tested.** The QML smoke test, an installed plugin on a live session, and
Gaming with a real windowless app.

## 1.3.0 — Omarchy safety and browser detection (2026-12-26)

The [original review](OMARCHY-REVIEW.md) covers the previous behavior at
`7279e7c` and `4fa977d`. The results below apply to the 1.3.0 changes.
The plugin was neither installed nor enabled for these tests.

### Real browser previews

All eight cases passed with temporary profiles, a private bus and either
headless Mutter 51.2 with XWayland disabled or Xvfb. Each test checked that
`list` identified the correct main PID on the correct display under the
shipped policy. No browser was suspended in these tests.

| Application | Wayland | X11 | Evidence used |
| --- | --- | --- | --- |
| Google Chrome 154.0.8037.57, packaged launcher | Pass | Pass | Connected socket, zeroed environment |
| Google Chrome without a startup window | Pass | — | Connected socket, zeroed environment |
| Chromium 158.0.8127.107, packaged launcher | Pass | Pass | Connected socket, zeroed environment |
| Electron 44.11.2 with a blank BrowserWindow | Pass | — | Connected socket, zeroed environment |
| Firefox 161.0.1 | Pass | Pass | Display variable |

The windowless launch used `--keep-alive-for-test` with a fresh Chrome
profile. The old revisions missed every socket-dependent case. Direct
execution of the Chrome binary bypassed the bug on X11, so the test uses
the packaged launcher. To reproduce with the same launcher locations, run

```sh
python3 tests/live_browser_preview.py /opt/google/chrome/google-chrome /usr/bin/chromium /usr/bin/electron44 /usr/bin/firefox
python3 tests/live_browser_preview.py --windowless /opt/google/chrome/google-chrome
python3 tests/live_browser_preview.py --x11 /opt/google/chrome/google-chrome /usr/bin/chromium /usr/bin/firefox
```

### Recovery and policy

- Python 3.14.10 reported 64 tests, 4 skipped, no failures. The private-bus wrappers execute three skipped cases separately. The fourth, the live systemd test, passed in a separate invocation with a uniquely named disposable user service. Its cleanup marker appeared after both normal stop and forced termination.
- A disposable watcher exited without cleanup after stopping a synthetic app. A new process recovered it with changed and malformed TOML. The suite also checks pre-existing stops, orphan recovery, display separation, partial recovery failures, stale process and scope identities, and refusal to thaw an unowned scope.
- A private Wayland peer received the inhibitor-aware request and the configured seven-minute interval. Injected events drove the real backend with a fake Omarchy status command. The app stopped at idle, resumed on an app inhibitor, stopped again when cleared, and resumed on compositor loss. The backend exited with an error so systemd could restart it.
- Tests cover Stay Awake, unavailable status, Hyprland window-list parsing, Gaming opt-in, protected browsers and password managers, and persistence of the off preference.
- Qt 6 lint completed without syntax errors. Quickshell and Omarchy import metadata were unavailable, so there were unresolved type warnings.

### Limits and upgrade precautions

The real Omarchy bar, live Hyprland window transitions, application hang
dialogs, password manager integrations, VNC concurrency and battery savings
were not tested in this run. The systemd test verified the cleanup hook,
not restart timing. The backend checks Omarchy IPC every two seconds during
idle and configured Gaming. A newly arriving inhibitor can take a check
interval plus IPC latency to be observed. Calls without a desktop inhibitor
or MPRIS playback still need an ignore rule.

Stop the previous watcher and resume its targets before replacing the old
checkout. Version 1.3.0 only releases recorded stops. Existing user TOML
files retain their settings. Gaming needs explicit selections in `gaming`,
and `idle_minutes` defaults to 15. The plugin requires Omarchy status with
`appInhibitors`. An unsupported API causes a visible failure.

## Failed scope creation (2026-11-05)

The host user manager refused new scopes with permission errors, including a
scope containing only `/usr/bin/true`. `~/ff` consequently exited without opening
Firefox. The launcher now records whether execution reached the app: failure
before that point reports a direct-launch fallback; an app's own exit status is
preserved without retrying it. Three launcher tests cover scope failure, app
failure, successful execution, literal arguments and temporary-file cleanup.

The watcher and its cleanup had also failed during a broader permission outage.
Thirty-six stopped helpers remained after two old browser parents had exited.
Sending SIGCONT to those verified orphan helpers let all of them exit naturally.

## Dedicated browser scopes (2026-10-30)

`tests/live_firefox_freeze.py` launches a disposable Firefox profile on Xvfb through
`vampireslayer-launch`. Eleven cycles through `background-suspend` and eleven
through the updated host `firefox-idle` passed: the page's JavaScript heartbeat
stopped while frozen, resumed after thaw, and the browser answered a window-manager
ping after every cycle. Each run includes a ten-second freeze and verifies that a
Playing PID exempts the browser. The earlier direct-systemctl baseline also passed
eleven cycles. The tests use software rendering and do not establish the cause of
the original personal-profile hang.

Integration tests exposed Firefox's reparented `crashhelper` and races with newly
forked and exited startup helpers. Family detection now includes owned members of
dedicated scopes; the freezer checks new members' ancestry and tolerates exited
snapshot members. Unit tests cover shared-session refusal, unrelated scope members,
split families, nested cgroups, ignored reparented helpers, failed-freeze recovery,
and no SIGSTOP fallback for managed scopes.

Run the live test explicitly with `/usr/bin/python3 tests/live_firefox_freeze.py`.
To test the host compatibility watcher, append
`--legacy-script ~/utils/scripts/firefox-idle`. Personal browser profiles are not used.

Tested 2026-10-27 against the running Omarchy/Hyprland desktop exposed by WayVNC on localhost:5900, plus isolated automated fixtures.

## Live Omarchy session

- Installed the service + bar-widget plugin through Omarchy's registry and enabled it.
- Confirmed the native Wayland idle connection in the systemd journal: `Watching display wayland:/run/user/1000/wayland-1`.
- Gaming immediately stopped a disposable Firefox-named process while a Chromium-named fixture exporting MPRIS `PlaybackStatus=Playing` continued running. This tests the exemption behavior; it is not a physical audio playback benchmark.
- Suspended resumed the stopped process and stopped the watcher. Watching restarted with a fresh idle interval.
- Clicked the actual bar icon to change modes. Double-click opened the personal TOML in Neovim without cycling or toggling bar transparency.
- Tested the documented Super+Alt+F12 mode shortcut and Super+Alt+V editor shortcut in Hyprland. Restored the original bindings file afterward.
- Tested optional color glyphs, then restored monochrome. The personal TOML was created without altering its defaults.
- Left the plugin enabled in Watching mode with systemd reporting active and the plugin status reporting no error. The host's separate idle service was not modified.

Live testing found and corrected two integration differences that an isolated component test missed: older Omarchy needs `IpcHandler` (also supported through the newer IPC fallback), and the bar forwards double-clicks as composed mouse events. The editor launcher now replaces its helper process so its lifetime and error reporting remain attached to the QML process.

## Automated checks

Run these commands from the repository root.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
VAMPIRESLAYER_TEST_SYSTEMD=1 python3 -m unittest discover -s tests -p 'test_plugin.py'
python3 tests/qml_smoke.py  # On Omarchy; fake backend, private D-Bus, offscreen window
omarchy plugin validate .
```

The full Python suite passed (35 tests, three wrapper-managed private-bus cases skipped in the outer process and run inside their private sessions). The opt-in systemd test verified normal-stop and forced-exit cleanup using a harmless waiting Python service. The QML smoke test passed mode cycling, single-click Gaming, and double-click editor dispatch without changing modes. After the final editor change, the 13 plugin/gaming tests and QML smoke test were rerun successfully; the live systemd check remains opt-in.

The editor test verifies exclusive first creation, file permissions, preserving an existing TOML, and use of Omarchy's default-editor launcher. Gaming fixtures test immediate suspension, Playing/Paused/unknown media transitions, ignore-list precedence, and resumption after monitor or signal failure. Existing tests cover process families, worker exits, PID reuse, X11/VNC separation, Wayland protocol events, and the Mutter fallback.

Qt 6 static lint found no syntax errors in the plugin. The available host linter reports metadata warnings when reading the guest's newer Quickshell type descriptions; real QML loading and interaction were therefore verified using the guest's Quickshell runtime and the live Omarchy shell.

Battery savings are workload-dependent and were not benchmarked. Optional foreground-only suspension is a roadmap item, not part of these checks.

## Icon selection and archive packaging (2026-10-28)

The banner’s monitor, gamepad and crescent moon are the monochrome defaults. TOML icon selection was checked for existing configs without the key, all seven supported styles, invalid or partially written values, and recovery after a valid save. The QML smoke test verifies the default sprite data, the service-to-widget setting, and changes on a subsequent mode transition. The 18 alternative poses match the chosen gallery pixels exactly; the three banner symbols adapt the promotional art to the tray grid; the real QML renderer was also visually checked at 16 and 64 pixels.

`.gitattributes` excludes tests, development Markdown, the review gallery and repository housekeeping files from Git archives. Runtime scripts, QML, `icons.json`, defaults, README, license and README images remain available. README links to development material point to GitHub so they also work from an exported package. Normal Git clones retain the full source tree.

To inspect a release package after committing changes:

```sh
git archive --format=tar --output=/tmp/vampireslayer-package.tar HEAD
tar -tf /tmp/vampireslayer-package.tar
package_dir=$(mktemp -d)
tar -xf /tmp/vampireslayer-package.tar -C "$package_dir"
omarchy plugin validate "$package_dir"
```

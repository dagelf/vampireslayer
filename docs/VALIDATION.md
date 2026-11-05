# Validation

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

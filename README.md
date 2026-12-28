<p align="center">
  <img src="preview.png" alt="Vampire Slayer — pixel-art vampire castle, hunter sneaking up on a vampire secretly working at a computer" width="960">
</p>

# Vampire Slayer: background browser and app idle suspend

**Brought to you by [dagelf](https://github.com/dagelf).**

[Install](#install-on-omarchy) · [Modes](#one-vampire-three-modes) · [Hotkeys](#hyprland-hotkeys) · [Configuration](#your-policy-preserved-across-plugin-updates)

**Chrome or Firefox eating CPU while you're out for lunch, even when they have nothing to do? Vampire Slayer to the rescue.**

Put background browsers and apps on pause when you walk away. Vampire Slayer
suspends idle Chrome, Chromium, Firefox, Opera, Brave, and Electron app families,
then resumes them when you return to the keyboard or mouse. Your tabs and windows
stay open; unnecessary background CPU work stops while the apps are suspended.

**New in 1.7.0** — Hover the vampire for this week's activity by hour;
right-click for a 12-month heatmap and weekly stats. `hover_view` and
`click_view` choose which views appear where.

**New in 1.6.1** — [Worker exceptions](#worker-exceptions) remain off by
default. The bundled list now covers builds, media conversion and transfers.
Broader patterns are commented out.

After one minute without input, Watching keeps the
focused app running and pauses other eligible browser and Electron families.
Input resumes them immediately. Background calls, downloads, music and builds
can pause. Add essential apps to `ignore`.

**Upgrading** — Existing `protect_visible` values take precedence over
`protect`. Comment out the old key to use the new focused default.
On desktops without focus information, set `protect = "none"` to allow
idle suspension. See [window protection](#window-protection).

Replace any old `suspend_media` key before starting the watcher. Use
`protect_media = []` for no playback exemption or `protect_media = ["*"]`
to keep every playing family running. The old list specified apps to pause,
so copying it would reverse the intent.

Before upgrading from a version older than 1.3.0, stop the old watcher and
resume its apps. Recovery can only release recorded stops. See the
[verification report](https://github.com/dagelf/vampireslayer/blob/master/docs/VALIDATION.md).

## One vampire, three modes

Click the vampire in your bar to cycle **Watching → Gaming → Suspended → Watching**.
The default monochrome symbols match the banner: **monitor**, **gamepad**, and **crescent moon**. They follow your bar’s theme.
Hover for the current state, what it does, and the next action.

| Mode | What happens |
| --- | --- |
| **Slayer watching** | By default, pause eligible apps except the focused family after 1 minute without input. Input resumes them. |
| **Gaming mode** | Pause eligible apps after 30 seconds off screen. Showing the app resumes it. Both ignore lists start empty. |
| **Slayer suspended** | Resume the apps and turn automatic suspension off. The vampire stays in the bar, ready to wake up. |

### Window protection

Watching checks windows when deciding which apps to pause. It does not track
focus continuously. A window belonging to any member protects the whole family.

| `protect` | Watching behavior |
| --- | --- |
| `"focused"` (default) | Keep the app that owns the focused window running. Other visible apps can pause. |
| `"visible"` | Keep apps with windows on any shown workspace running, including covered and pinned windows. |
| `"none"` | Skip window checks. Other exceptions such as `ignore` still apply. |

The bundled file leaves `# protect = "focused"` commented out. Uncomment it
to change the value. **An explicit `protect_visible` always wins**, even
if both keys appear in either order. `true` selects `"visible"` and `false`
selects `"none"`. Remove or comment out that boolean to use `protect`.

Hyprland uses `hyprctl` and includes shown special workspaces in visibility.
X11 uses `xprop` and the window manager's active window and client PIDs.
For visibility it conservatively counts all managed windows, including
minimized windows and those on other workspaces. A confirmed absence of
focus protects no app. If the requested information is unavailable, Watching
keeps that display running. **On other Wayland compositors or X11 without
window-manager support, use `protect = "none"`** for input-based suspension.

### Gaming

Gaming always checks visibility independently of both Watching keys.
It applies the same eligibility, `ignore`, media and keep-awake rules as
Watching, plus `gaming_ignore`. A paused browser opens links only once it
resumes. Add voice chat, password agents or launchers you need while playing
to `gaming_ignore`. If Gaming cannot determine visibility, it releases its
pauses and reports an error.

Gaming rechecks when Hyprland reports a window opening, closing or
moving, a workspace or monitor change, a special workspace toggling or a pin,
when media playback changes, an exempt worker exits or settings change, and
when a hidden app reaches its deadline. Nothing is polled. X11 lacks that
window event feed. It rechecks on entry, media changes, worker exits,
settings changes and deadlines.

Leaving Gaming resumes apps before entering the next mode. Returning to Watching
starts a fresh idle interval. Suspended survives a new login.
The preference is stored in `$XDG_STATE_HOME/vampireslayer/mode` (normally
`~/.local/state/vampireslayer/mode`). Gaming never starts automatically at login.
An exclamation mark indicates failed or unavailable service status. Hover for details.
The normal mode icon means no recorded pauses. **Ⅱ** indicates paused apps.
**○** means Watching reached the idle threshold with nothing paused.
Hover for the names, process count and active exceptions. The journal shows
why apps were kept running. These counts come from the latest pause decision.

**Hover the vampire for this week's activity; right-click for the year.**
There are three views:

| View | Shows |
|---|---|
| `year` | The last 12 months, one cell per day. Hover a day to show its week; move off to return to the current week. |
| `week` | The shown week, one cell per hour. |
| `stats` | The shown week's totals: time running, active and away, away periods (count, longest, typical), how often apps were paused, Gaming time, the apps paused longest, and the service's start, CPU time and memory. |

Brighter cells mean more time active (you were using the computer while
Vampire Slayer ran), dark cells mean away, and empty cells mean it was not
running. The tint shows the mode, the theme colour for Watching and its yellow
for Gaming, and grows stronger the more apps were paused. Hover a cell for its
numbers in place of the legend. The tooltip text adds today's and yesterday's
totals and the apps paused longest.

`hover_view` (default `["week"]`) picks what appears under the tooltip text on
hover; `[]` keeps the plain tooltip. `click_view` (default
`["year", "week", "stats"]`) picks what the right-click card shows.
`omarchy-shell dagelf.vampireslayer heatmap` opens the right-click card from a
hotkey.

The running service saves its totals to
`~/.local/state/vampireslayer/stats.json` whenever an app is paused or resumed
and when it stops: active, away and Gaming seconds and pause counts per hour
and the length of each away period, for 53 weeks, plus paused time per app for
the last 7 days. The file stays under about 100 KB. The bar reads it only when the tooltip or heatmap opens.
Time asleep is not counted. Delete the file to reset the history.

**Double-click the vampire to edit your TOML.** A double-click opens
the editor without switching modes. Single-click waits for the desktop's
double-click interval; a hotkey mode change is immediate. Omarchy's selected editor
opens, defaulting to Neovim in a terminal. The first edit creates a personal copy;
existing settings are never overwritten.

Choose a sprite in `~/.config/vampireslayer/background-suspend.toml`:

```toml
icon_style = "banner"
```

| Gallery option | `icon_style` | Design |
| --- | --- | --- |
| Banner (default) | `banner` | Monitor / gamepad / crescent moon |
| 02 | `nosferatu` | Nosferatu |
| 03 | `widows-peak` | Widow’s Peak |
| 08 | `crescent-bat` | Crescent Bat |
| 18 | `sleeping-screen` | Sleeping Screen |
| 19 | `night-candle` | Night Candle |
| 20 | `fanged-skull` | Fanged Skull |

Save to apply the icon setting immediately. Existing configs without this
key use the banner symbols: monitor for Watching, gamepad for Gaming, and crescent
moon for Suspended. All seven designs have Watching, Gaming and Suspended poses.
The [icon review gallery](https://github.com/dagelf/vampireslayer/blob/master/docs/icon-review.html) shows the numbered designs.

Color sprites are optional, using Omarchy's standard widget setting:

```sh
omarchy bar set dagelf.vampireslayer colorIcons true --json
# Return to theme-colored monochrome glyphs:
omarchy bar set dagelf.vampireslayer colorIcons false --json
```

<details>
<summary>Earlier 1.4.0 screenshot, before the new tooltip and indicators</summary>

![Monochrome Vampire Slayer icon and Watching tooltip in the live Omarchy desktop](docs/omarchy-watching.png)

</details>

## Hyprland hotkeys

Following [Omarchy's plugin IPC convention](https://github.com/omacom/omarchy/blob/quattro/docs/omarchy-shell.md#ipc),
mouse actions and shortcuts call the same service. Add these bindings to `~/.config/hypr/bindings.lua`:

```lua
o.bind("SUPER + ALT + V", "Vampire Slayer: edit TOML", "omarchy-shell dagelf.vampireslayer edit")
o.bind("SUPER + ALT + F12", "Vampire Slayer: cycle mode", "omarchy-shell dagelf.vampireslayer cycle")
```

**Super+Alt+V** opens your TOML; **Super+Alt+F12** cycles modes. These leave
Omarchy’s Super+V paste and Super+Ctrl+V clipboard shortcuts in place. List your
bindings with `omarchy menu keybindings --print`.

For Hyprland installations still using `.conf` bindings:

```ini
bind = SUPER ALT, V, exec, omarchy-shell dagelf.vampireslayer edit
bind = SUPER ALT, F12, exec, omarchy-shell dagelf.vampireslayer cycle
```

Direct actions can be bound to any keys you prefer:

```sh
omarchy-shell dagelf.vampireslayer gaming
omarchy-shell dagelf.vampireslayer watching
omarchy-shell dagelf.vampireslayer suspended
omarchy-shell dagelf.vampireslayer status
omarchy-shell dagelf.vampireslayer edit
```

Mode requests return `requested …`, `busy`, or an error; `status` reports the
observed state. Commands require the plugin to be enabled in the running shell.
The widget shares one service across monitors in Omarchy’s built-in bar.

Vampire Slayer is the plugin name; `background-suspend` remains the standalone CLI.

## Install on Omarchy

Requires Omarchy Quattro's plugin system, systemd user services, Python 3.11+,
`python-dbus`, and `python-gobject` on Arch. Hyprland already provides the Wayland
client library. With `respect_inhibitors = true`, the plugin reads
`omarchy-shell idle status` (falling back to the `omarchy.idle` target), which
must report `stayAwake` and `appInhibitors`. Install `iproute2` for the
`ss` socket lookup used by Chrome and Electron. X11/VNC watching additionally uses `xorg-xinput`, `xorg-xprop` and `coreutils`.
Install the dependencies with your package manager.

```sh
omarchy plugin add https://github.com/dagelf/vampireslayer
omarchy plugin enable dagelf.vampireslayer
```

Omarchy loads the bar widget and `Service.qml` inside its existing shell. It starts the backend with
`systemd-run --user` as **vampireslayer.service**, including an `ExecStopPost` resume
command. Systemd handles shutdown, resumes apps, and collects the unit when stopped.
The plugin forwards selected desktop variables, including the shell command path. A small
D-Bus observer reports unit changes to the icon without polling or a status timer.

The existing standalone `background-suspend.service` remains available for people
who prefer a permanently installed systemd user service. Choose the plugin or the
standalone service. For an existing Firefox-only install, follow
[Upgrading from firefox-idle](#upgrading-from-firefox-idle) first.

```sh
systemctl --user status vampireslayer.service
journalctl --user -u vampireslayer.service
omarchy plugin disable dagelf.vampireslayer
systemctl --user stop vampireslayer.service
# Wait for the dialog grace period to finish before deleting files.
omarchy plugin remove dagelf.vampireslayer
```

Disabling stops the unit and resumes apps. Run the commands above in order to
finish cleanup before removing the checkout. The systemd-managed watcher keeps
reacting to activity independently of the shell. `ExecStopPost` resumes apps when
the backend exits. Systemd retries failures after five seconds, limited
to four starts per minute. If recovery fails, check the journal and retry
`./background-suspend resume` after correcting the cause.

The service entry is kept across ordinary QML hot reloads. After updating QML code,
run `omarchy-restart-shell` so cached components are replaced. Policy edits take effect on save.

## Your policy, preserved across plugin updates

Double-click the vampire or use the editor hotkey above. Defaults ship in
`background-suspend.toml`. You can also create a user copy manually; an existing file is never overwritten by this command:

```sh
mkdir -p ~/.config/vampireslayer
cp -n ~/.config/omarchy/plugins/dagelf.vampireslayer/background-suspend.toml ~/.config/vampireslayer/
```

Edit the existing entries in that copy. **The user file replaces the bundled
policy.** A file containing just the example lines below would lose the
bundled `suspend` and `background_workers` lists. Save to apply immediately.
Watching and Gaming use inotify for both ordinary saves and atomic replacement.
An invalid edit leaves the previous policy in effect. Removing the personal
file or moving it away restores the bundled defaults after a 250 ms grace
period for editor replacements. **This removes personal exceptions.** A
missing explicit `--config` keeps the last valid policy until you replace it.
Check
`journalctl --user -u vampireslayer.service -f` for reloads and errors.
Changing the idle interval, inhibitor subscription or media monitoring
rebuilds the affected watchers and releases existing pauses first.
Other edits re-evaluate paused apps without resetting the idle timer.
A suspended plugin stays suspended. An explicit `--config` watches only that file.
`XDG_CONFIG_HOME` is respected. Both plugin and CLI prefer this user copy when it
exists; an explicit `--config` selects a different file. Uninstalling the plugin
preserves your policy.

For example, to change the timeout and keep Discord and Signal running in
Gaming, edit these top-level settings in the existing file.

```toml
idle_minutes = 20
gaming_ignore = ["discord*", "vesktop", "signal-desktop"]
```

## Related Linux desktop tools

- [Graphic equalizer / PipeWire web EQ](https://github.com/dagelf/eq): a ten-band
  stereo graphic equalizer, preamp, presets, per-output settings, application
  mixer, and MPRIS media controls. Native C processing/control with a browser UI.
- [Audio pause/cycle hotkeys](https://github.com/dagelf/media-hotkeys): pause all
  audio players, cycle one MPRIS source at a time, and return to silence. Includes
  Hyprland/Omarchy and IceWM keyboard shortcut examples.
- [Linux CLI utilities](https://github.com/dagelf/utils): the original home of the
  media-cycle hotkey and other small desktop tools.

Search terms: Vampire Slayer, vampireslayer, background browser and app idle
suspend, Chrome CPU, Chromium CPU, Firefox CPU, Electron CPU, out for lunch,
Omarchy plugin, Hyprland, Wayland, X11, VNC, power management, Gaming mode, Hyprland hotkeys, pixel art, graphic equalizer,
PipeWire, audio pause, audio cycle, media hotkeys.

## Suspension behavior

Watching defaults to one minute of inactivity. Activity resumes that session's apps.
The Omarchy plugin monitors its own Wayland session and the corresponding XWayland
display. Standalone Watching can also monitor independent X11/VNC displays.
Each desktop has its own idle state; all apps on an active desktop stay awake. XTEST-generated input is ignored on
X11; on Wayland, the compositor decides which activity resets its idle counter.

A paused app cannot answer Hyprland's pings. By default Vampire Slayer
hides the desktop-wide "not responding" dialog during a pause and for
**10 seconds after the last app resumes**. This gives apps time to handle
queued pings. Input resumes the apps immediately. Another pause cancels
the pending restore and the next resume starts a fresh interval.

Set `restore_dialog_seconds = 0` for immediate restoration or
`hide_not_responding = false` to leave the setting alone. A dialog that
was already disabled stays disabled. The saved preference and deadline
survive watcher restarts. Restoration checks the Hyprland session and the
recovery journal again. A one-shot systemd user timer can finish the restore
after the watcher exits. If the user manager is unavailable, a local timer
runs instead and the command can stay alive until cleanup finishes.
Wait for restoration before removing the plugin files. Reloading Hyprland's
configuration can independently change the dialog setting.

An ordinary systemd app scope freezes as a unit only when the watcher
can account for its live members. Sharing an executable directory does
not establish ownership. For a shared scope, the watcher stops verified
family members individually and rechecks for new children up to three
times. A new exception releases the family. A dedicated launch scope
with uncertain membership stays running.

The watcher checks for returning Wayland input before freezing a scope
or signalling a process. If input arrives while a stop is in flight,
the watcher releases its stops on that display as soon as it can.
Resuming requires no process scan.

Follow decisions with `journalctl --user -u vampireslayer.service -f`.
The normal log includes the idle threshold, paused names and process counts,
totals, resumes and reasons for keeping apps running, even if nothing paused.
Set `debug = true` for discovery details and changes in playing PIDs.
The bar observes `activity.json` in the private runtime directory.
The status IPC exposes `activity`, `pausedApps`, `pausedProcesses`, `protectMedia`
and the effective `protect` mode. The compatibility field `protectVisible`
is true only for `"visible"`.

## Desktop detection

No backend setting is needed. If `WAYLAND_DISPLAY` is set, connect to that socket
and detect the available API:

- **Hyprland, Sway, KDE, and other supporting compositors:** use
  [`ext-idle-notify`](https://gitlab.freedesktop.org/wayland/wayland-protocols/-/blob/main/staging/ext-idle-notify/ext-idle-notify-v1.xml)
  through the system `libwayland-client.so.0`. No additional daemon, package,
  build step, raw input access, or polling is needed.
- **GNOME/Mutter:** when the protocol is absent, use its
  [IdleMonitor D-Bus API](https://github.com/GNOME/mutter/blob/main/data/dbus-interfaces/org.gnome.Mutter.IdleMonitor.xml).
  Verify that the service belongs to the connected compositor before using it.
- **X11/VNC:** retain XInput watching on each independent X server. The current
  Wayland session's XWayland display is excluded from XInput watching, so native
  and XWayland apps share one authoritative idle state.

Native Wayland apps no longer need `DISPLAY`. Other VNC displays remain independent.
The exported `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR`, and `DISPLAY` identify the current
Wayland session and its XWayland server. Launch independent X11/VNC sessions with
`WAYLAND_DISPLAY` unset so they do not inherit the host session's identity.

### Keep-awake requests (`respect_inhibitors`)

Browsers ask the desktop to stay awake while a video plays (a "Video Wake
Lock"), and Omarchy has its own Stay Awake toggle. By default
(`respect_inhibitors = false`) Vampire Slayer overrides both: it asks the
compositor for input-only idle events (ext-idle-notify v2
`get_input_idle_notification`), so only the keyboard and mouse decide. Playback
protection is independent and off by default.

With `respect_inhibitors = true`:

- Compositor idle inhibitors (typically visible or fullscreen video) hold the
  idle countdown, using the inhibitor-aware `get_idle_notification` request.
- Under Omarchy, Stay Awake keeps every app running, and an app holding an
  `org.freedesktop.ScreenSaver` inhibit keeps its own family running while
  others pause. Inhibitor names are matched to app families by executable name,
  app id (`org.mozilla.firefox`) or launcher directory (Chrome reports
  `/opt/google/chrome/google-chrome`).
- Omarchy's state is read **once per decision**: when idle begins and when
  media playback changes. Omarchy publishes no change event, and a paused app
  cannot take a new inhibit, so nothing is re-checked on a timer. An inhibitor
  released mid-idle is noticed at the next media change or idle period.
- If the status cannot be read, apps stay running. The watcher also refuses to
  start if Omarchy's status is unavailable at startup.

Calls are not reliably protected by either setting. Omarchy deliberately
leaves `org.freedesktop.PowerManagement` unowned, so audio, downloads and
audio-only WebRTC calls create no keep-awake request there, and browsers
usually do not expose a live call as an MPRIS player. Whether a video call
holds a video wake lock is untested. Protect call apps with `ignore`.

The threshold is independent of the screen lock. Standalone `run` uses the
compositor alone unless you pass `--omarchy`.

Chrome, Chromium and Electron sometimes erase their original display variables.
For a matching app without them, the backend checks live Unix socket pairs
using `ss -xHn` and the process's file descriptors. Unknown or conflicting
displays are skipped. Membership in a shared systemd slice alone never qualifies
an app. Use `./background-suspend list` to check for `via socket` or
`keep: unknown display`. This preview evaluates app eligibility independently
of the current idle state. Look for `keep: focused`, `keep: on screen` or
`keep: window list unknown`. Running the preview from a terminal may give
that terminal focus.

## Defaults and exceptions

Use [`background-suspend.toml`](background-suspend.toml) as the policy reference. Save to reload your policy. Patterns are case-insensitive shell globs, not regular expressions.

| Setting | Default and meaning |
| --- | --- |
| `idle_minutes` | 1 by default. Accepts whole minutes from 1 to 71582. |
| `respect_inhibitors` | `false`: only input decides idle; app keep-awake requests and Stay Awake are overridden. `true`: see [Keep-awake requests](#keep-awake-requests-respect_inhibitors). |
| `hide_not_responding` | `true`: Hyprland's "not responding" dialog is off while apps are paused, then restored. `false`: leave it alone. |
| `restore_dialog_seconds` | 10 seconds after the last resume. Accepts 0 to 3600 whole seconds. |
| `protect` | `"focused"` by default. See [window protection](#window-protection) for `"visible"` and `"none"`. |
| `protect_visible` | Unset. If present, overrides `protect` with `"visible"` for true or `"none"` for false. |
| `gaming_seconds` | 30 by default (0 to 86400). Gaming pauses an app once none of its windows has been on screen this long. |
| `gaming_ignore` | `[]`. Apps Gaming always leaves running, in addition to `ignore`. |
| `debug` | `false`. Enable for extra discovery and media details. |
| `suspend` | Firefox, Chromium, Chrome, Opera, Brave, other browser variants, common Electron apps and editors, Electron and NW.js runtimes. Matches executable basenames. |
| `detect_electron` | `true`: also recognize renamed executables with adjacent `resources/app.asar` or `resources/electron.asar`. |
| `ignore` | `[]`. A match anywhere protects the family. Add `"1password*"` or `"bitwarden*"` if background jobs use their SSH agent or CLI while you are away. |
| `protect_media` | `[]`. No media monitor. Set root executable patterns or `["*"]` to protect playback. |
| `worker_exceptions` | `false`: opt in to preserving apps with matching background workers. |
| `background_workers` | Build tools, `ffmpeg` and `rsync`. Used only when worker exceptions are enabled. |

Owned descendants follow their app root, including helpers without display variables.
Families spanning known displays stay running. To include standalone
Node/Bun/Deno servers, add their executable names to `suspend`. The controller's own ancestor family is always protected.

### Playback protection

Use exactly one active line in the existing TOML. The wildcard needs quotes.

```toml
protect_media = []
# protect_media = ["*"]
# protect_media = ["firefox*", "chrome*"]
```

An empty list disables playback protection and its monitor. Saving a nonempty
list starts an event-driven MPRIS monitor. It reads initial playback status and
listens for player and property changes on the session bus. It queries new players
and invalidated properties without polling. It does not sample audio.

With `["*"]`, any eligible family with an MPRIS player reporting `Playing`
stays awake. A single playing tab can keep its entire browser family running.
With `["firefox*"]`, Chrome remains eligible even while playing. Patterns
match the root executable. Player PIDs may belong to any family member.
Once the last player pauses, stops or exits, an already idle family is
rechecked immediately. Gaming still requires time off screen.

While status is unresolved, matching families are kept awake. A monitor failure
ends the watcher and releases its pauses. Use `ignore` for calls or other
apps that must keep running even without an MPRIS player.

### Worker exceptions

Set `worker_exceptions = true` to keep an eligible app family running while
a process name or argument matches `background_workers`. For example, a
`cargo` build launched inside VS Code keeps the editor running. The watcher
rechecks the family when the worker exits. A standalone `cargo` process
doesn't become a suspension target by appearing in this list.

Matching depends on process lifetime. An idle language server can keep an
editor awake indefinitely. The bundled TOML leaves runtimes, package managers,
language servers, worker scripts and headless flags commented out. Uncomment
only the patterns you need. **Existing personal lists are preserved.** To
adopt the narrower list, copy the `background_workers` block from
[`background-suspend.toml`](background-suspend.toml) into your personal file.

## Commands

Requires Linux pidfds and Python 3.11+. X11 watching uses `xinput`, `xprop` and `stdbuf`.
Wayland watching uses the compositor's existing `libwayland-client`. Media
monitoring and the Mutter fallback use `python3-dbus` and `python3-gi`.
Only the needed backend is started. No browser extension or remote-debugging port is required.

```sh
./background-suspend list                         # Read-only app/decision preview
./background-suspend run                          # Default policy, 1-minute idle time
./background-suspend run --ignore code             # Extra ignore rule for this run
./background-suspend run --protect-media '*'        # Keep all playing families awake
./background-suspend run --protect-media 'chrome*'  # Protect playing Chrome families
./background-suspend run --worker-exceptions       # Opt in to worker exceptions
./background-suspend run --config ./custom.toml    # Alternative policy
./background-suspend resume                       # Release recorded stops, even with broken TOML
```

`list` previews the policy decisions for each app family. The ignore list always wins, including in Gaming.

The service controls are `start`, `stop`, `status`, and `gaming`. `gaming` stops
automatic watching and immediately suspends every eligible app off screen,
without waiting `gaming_seconds`, respecting `gaming_ignore`, media and worker
exceptions. Use `gaming --protect-media '*'` to protect playback, and `start` to
return to automatic mode. The standalone `gaming` command takes a one-time media/worker snapshot.
The Omarchy plugin’s Gaming mode follows media events when enabled. Put persistent
policy in the TOML file for systemd service runs.

## Standalone Arch installation

The same tooling runs directly on Arch with X11/VNC or Wayland. Install the
runtime dependencies and clone the repository. On Wayland outside Hyprland,
copy the bundled policy to your user config and set `protect = "none"`
before enabling the service.

```sh
sudo pacman -S --needed python python-dbus python-gobject iproute2
git clone https://github.com/dagelf/vampireslayer ~/vampireslayer
cd ~/vampireslayer
# For X11/VNC sessions:
sudo pacman -S --needed xorg-xinput xorg-xprop coreutils

mkdir -p ~/.config/systemd/user
install -m 644 background-suspend.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now background-suspend.service
```

The supplied unit uses `~/vampireslayer/background-suspend`. For a checkout
elsewhere, update `ExecStart` and `ExecStopPost` in your installed unit.

```sh
./background-suspend status    # Inspect the standalone user service
./background-suspend gaming    # Pause eligible apps immediately
./background-suspend start     # Resume apps and return to idle watching
./background-suspend stop      # Resume apps and disable automatic watching
```

On Wayland, launch from your compositor’s session environment. If your session
manager needs its variables imported into systemd, run:

```sh
systemctl --user import-environment WAYLAND_DISPLAY DISPLAY XDG_RUNTIME_DIR
systemctl --user restart background-suspend.service
```

For a foreground watcher, run `./background-suspend run` from your desktop terminal.

### Launch browsers in dedicated freeze scopes

Prefix a browser shortcut with `vampireslayer-launch` to keep the new instance
and its helpers in a dedicated systemd user scope:

```sh
~/vampireslayer/vampireslayer-launch firefox -P
~/vampireslayer/vampireslayer-launch chromium
```

On Omarchy the launcher is at
`~/.config/omarchy/plugins/dagelf.vampireslayer/vampireslayer-launch`.
Use its absolute path in desktop-file `Exec=` lines, keeping the existing browser
arguments and `%u`/`%U` placeholders. Hyprland bindings can use the same prefix.
Each launch gets a unique scope name, so separate profiles can run concurrently.
If the user manager cannot create a scope, the launcher reports the problem and
opens the app directly. That instance uses the existing signal backend. An app
that started inside a scope and then failed is never launched a second time.

The watcher uses the cgroup freezer for these scopes, including helpers that
have reparented away from the browser. Media, ignore and worker exemptions still
apply. Shared desktop session scopes are
never frozen, and a failed scope freeze never falls back to per-process SIGSTOP.
The earlier `firefox-browser.scope` launch recipe is also recognized.

Close and reopen an existing browser to move it into the new launch setup.
Opening another window in an already-running instance retains its original scope.
Managed scopes require systemd's user manager with cgroup v2.

### Recovery

The watcher records each stop in a private runtime directory under
`$XDG_RUNTIME_DIR/vampireslayer-$UID` before requesting it. The journal uses the
boot ID, process start times and scope inodes. It skips processes already
stopped and scopes already frozen. Recovery can reach surviving helpers after
a parent exits. It ignores the current policy and retries unresolved records.
Run `./background-suspend resume` as the same user with the same runtime directory.
Stop the watcher first to prevent reapplying idle policy.

Signals cannot track multiple independent owners of one stop. Avoid combining
this watcher with another tool that stops the same applications concurrently.

### Upgrading from firefox-idle

This repository grew out of the Firefox-only X11/VNC watcher in
[dagelf/utils](https://github.com/dagelf/utils). The current script is
**`background-suspend`**, and its standalone unit is **`background-suspend.service`**.
The `firefox-idle` file here is a compatibility launcher for
`~/utils/scripts/firefox-idle`, retained for existing installations.

From your checkout, retire the old watcher and resume its Firefox processes:

```sh
cd ~/vampireslayer
systemctl --user disable --now firefox-idle.service
./firefox-idle resume
```

Then choose the [Omarchy plugin](#install-on-omarchy) or enable the new
[standalone service](#standalone-arch-installation). Update shortcuts that invoke
`firefox-idle` to call `background-suspend` for standalone use, or use the
[plugin IPC actions](#hyprland-hotkeys) inside Omarchy.

To retain a Firefox-only policy with the new watcher, create your personal TOML:

```sh
mkdir -p ~/.config/vampireslayer
cp -n background-suspend.toml ~/.config/vampireslayer/
```

Edit these entries in `~/.config/vampireslayer/background-suspend.toml`, keeping
the other settings:

```toml
suspend = ["firefox", "firefox-esr"]
detect_electron = false
```

Save the file to apply it. Both setups keep the media exemptions,
ignore list, and optional worker exceptions available.

## Roadmap

- **Optional foreground-only execution:** suspend all eligible apps unless they are
  foreground; resume on focus and suspend again when they move to the background.
  Keep media and allowed-app exceptions configurable, with compositor focus
  tracking for multi-window apps and multiple monitors.

## Verification

```sh
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tests -v
```

Tests use disposable app-named Python processes, synthetic input connections, and
a private D-Bus session. They cover family selection, media state changes, stale
replies, ignore precedence, opt-in playback protection, worker exits, PID reuse, and cleanup
after monitoring failure. Wayland tests exercise the real client library with a
private protocol peer, compositor-authoritative state, and a private Mutter API
service.


For an optional live systemd check, run
`VAMPIRESLAYER_TEST_SYSTEMD=1 python3 -m unittest discover -s tests -p 'test_plugin.py'`. It creates a
disposable waiting Python service and verifies cleanup after stop and forced exit.

The Omarchy manifest follows the [official development guide](https://plugins.omarchy.org/develop.html)
and [publishing guide](https://plugins.omarchy.org/publish.html). Validate with
`omarchy plugin validate .` and `qmllint Service.qml Widget.qml PixelVampire.qml` on an Omarchy installation.
The repository is licensed under [MIT](LICENSE).

On an Omarchy installation, `python3 tests/qml_smoke.py` exercises mode cycling
and editor gestures in a private offscreen shell with a fake backend.
Live VNC validation is recorded in [validation notes](https://github.com/dagelf/vampireslayer/blob/master/docs/VALIDATION.md).

See [artwork notes](https://github.com/dagelf/vampireslayer/blob/master/docs/ARTWORK.md) for the banner’s generation prompt and marketplace references.

PS This Plugin just packaged my normal arch tooling, check [utils](https://github.com/dagelf/utils), in tribute to DHH's Lex Fridman podcast.

PS Omarchy is a trap, if you're new to Linux, just use Mint or Arch with Xfce4! (Everything else is bloated!)

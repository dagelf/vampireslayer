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

**After one minute without input, Watching pauses every eligible app, including
visible browsers and apps playing music or video.** Keyboard or mouse input
resumes them. This can interrupt calls, downloads and builds. Set explicit
exceptions for anything that must stay running.

**New in 1.6.0** — `protect` replaces `protect_visible`. Set it to
`"focused"` to keep only the app you were using running in Watching, or
`"visible"` to keep every app on screen running. `protect_visible` still
works, with a notice.

**New in 1.5.0** — Hyprland's “not responding” dialog stays hidden for
10 seconds after the last app resumes. Gaming discovers apps launched on
hidden workspaces. Scope membership and newly discovered children get
additional checks before suspension.

Vampire Slayer keeps the configured browser and Electron targets.
Session processes, the controller and families that cannot safely be assigned
to one display are excluded. Gaming still pauses only off-screen apps.
All optional exemptions start empty or disabled. Save your TOML to reload it.

**Migrating an existing policy** — Replace the old `suspend_media` key before
starting the updated watcher. Use `protect_media = []` for the new default or
`protect_media = ["*"]` to preserve the old blanket playback exemption.
For selective protection, name the apps to keep playing. The old list named
the apps to pause, so copying it would reverse the intent. The old key causes
a validation error. Check existing values of `idle_minutes`, `protect`
and `gaming_ignore` too. 1.6.0 replaces `protect_visible = true` with
`protect = "visible"` and reads the old key with a notice. Explicit values override the new defaults.

**What changed in 1.3.2:** Hyprland's "not responding" dialog no longer pops
up for paused apps (`hide_not_responding`), and the tooltip is shorter.

**What changed in 1.3.1:** works with Omarchy 4.x's `idle` IPC target, app
keep-awake requests are overridden by default (`respect_inhibitors`), no
two-second rechecks in Watching or Gaming, and password managers are no longer
exempt unless you list them in `ignore`.

**Upgrading to 1.3.0 or later?** Stop the old watcher and resume its apps **before**
replacing its files. Older versions did not record stops. The new recovery
command can only release stops recorded by this version. Existing personal
TOML files are preserved.
See the [review](https://github.com/dagelf/vampireslayer/blob/master/docs/OMARCHY-REVIEW.md)
and [verification report](https://github.com/dagelf/vampireslayer/blob/master/docs/VALIDATION.md).

## One vampire, three modes

Click the vampire in your bar to cycle **Watching → Gaming → Suspended → Watching**.
The default monochrome symbols match the banner: **monitor**, **gamepad**, and **crescent moon**. They follow your bar’s theme.
Hover for the current state, what it does, and the next action.

| Mode | What happens |
| --- | --- |
| **Slayer watching** | Pause eligible apps after 1 minute without keyboard or mouse input. Input resumes them. |
| **Gaming mode** | Pause eligible apps after 30 seconds off screen. Showing the app resumes it. Both ignore lists start empty. |
| **Slayer suspended** | Resume the apps and turn automatic suspension off. The vampire stays in the bar, ready to wake up. |

"On screen" means a window on a workspace that some monitor is showing,
including a shown special workspace, or a pinned window. A window anywhere in
an app's process family protects it in Gaming or with `protect = "visible"`. Windows behind a fullscreen
game on the same workspace still count as on screen.

`protect` chooses what Watching keeps running while you are away:

| `protect` | Watching keeps running |
|---|---|
| `"none"` (default) | Nothing: every eligible app pauses. |
| `"focused"` | The app owning the focused window, for example the video you left playing. |
| `"visible"` | Every app with a window on screen, on any monitor. |

If the window list cannot be read, `focused` and `visible` keep the whole
display running.

Gaming applies the same eligibility, `ignore`, media and keep-awake rules as
Watching, plus `gaming_ignore`. Browsers are not special: a paused browser
opens a link from another app only once you switch to it. Add any app you need
in the background while playing (voice chat, a password agent, a launcher) to
`gaming_ignore`. On Hyprland this requires `hyprctl` and the session's instance
signature; standalone X11 Gaming requires `xprop` and a window manager exposing
client PIDs. If Gaming cannot tell what is on screen, it pauses nothing and
reports an error. Other Wayland compositors can still use Watching, with
`protect = "none"`.

Gaming rechecks when Hyprland reports a window opening, closing or
moving, a workspace or monitor change, a special workspace toggling or a pin,
when media playback changes, an exempt worker exits or settings change, and
when the next hidden app's
`gaming_seconds` run out. Nothing is polled. Outside Hyprland it decides on
entry, on media changes, worker exits, settings changes and at those deadlines.

Leaving Gaming resumes apps before entering the next mode. Returning to Watching
starts a fresh idle interval. Suspended survives a new login.
The preference is stored in `$XDG_STATE_HOME/vampireslayer/mode` (normally
`~/.local/state/vampireslayer/mode`). Gaming never starts automatically at login.
An exclamation mark indicates failed or unavailable service status. Hover for details.
The normal mode icon means no recorded pauses. **Ⅱ** indicates paused apps.
**○** means Watching reached the idle threshold with nothing paused.
Hover for the names, process count and active exceptions. The journal shows
why apps were kept running. These counts come from the latest pause decision.

**Double-click or right-click the vampire to edit your TOML.** A double-click opens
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
`ss` socket lookup used by Chrome and Electron. X11/VNC watching additionally uses `xorg-xinput` and `coreutils`.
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

Save `~/.config/vampireslayer/background-suspend.toml` to apply changes immediately.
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
The status IPC exposes `activity`, `pausedApps`, `pausedProcesses` and `protectMedia`.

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
of the current idle state. With `protect` set it marks those apps as `keep: on screen` or `keep: focused`.

## Defaults and exceptions

Use [`background-suspend.toml`](background-suspend.toml) as the policy reference. Save to reload your policy. Patterns are case-insensitive shell globs, not regular expressions.

| Setting | Default and meaning |
| --- | --- |
| `idle_minutes` | 1 by default. Accepts whole minutes from 1 to 71582. |
| `respect_inhibitors` | `false`: only input decides idle; app keep-awake requests and Stay Awake are overridden. `true`: see [Keep-awake requests](#keep-awake-requests-respect_inhibitors). |
| `hide_not_responding` | `true`: Hyprland's "not responding" dialog is off while apps are paused, then restored. `false`: leave it alone. |
| `restore_dialog_seconds` | 10 seconds after the last resume. Accepts 0 to 3600 whole seconds. |
| `protect` | `"none"`. `"focused"` keeps the focused app running in Watching; `"visible"` keeps every app on screen running. Requires Hyprland or X11. If the window list is unknown, the whole display stays running. |
| `gaming_seconds` | 30 by default (0 to 86400). Gaming pauses an app once none of its windows has been on screen this long. |
| `gaming_ignore` | `[]`. Apps Gaming always leaves running, in addition to `ignore`. |
| `debug` | `false`. Enable for extra discovery and media details. |
| `suspend` | Firefox, Chromium, Chrome, Opera, Brave, other browser variants, common Electron apps and editors, Electron and NW.js runtimes. Matches executable basenames. |
| `detect_electron` | `true`: also recognize renamed executables with adjacent `resources/app.asar` or `resources/electron.asar`. |
| `ignore` | `[]`. A match anywhere protects the family. Add `"1password*"` or `"bitwarden*"` if background jobs use their SSH agent or CLI while you are away. |
| `protect_media` | `[]`. No media monitor. Set root executable patterns or `["*"]` to protect playback. |
| `worker_exceptions` | `false`: opt in to preserving apps with matching background workers. |
| `background_workers` | Configurable process/argument-token patterns for Node, builds, language servers, explicit worker scripts, transfers, and headless jobs. Used only when worker exceptions are enabled. |

Owned descendants follow their app root, including helpers without display variables.
Families spanning known displays stay running. To include standalone
Node/Bun/Deno servers, add their executable names to `suspend`. The controller's own ancestor family is always protected.

### Playback protection

Use exactly one active line in the existing TOML. The wildcard needs quotes.

```toml
protect_media = []
# protect_media = ["*"]
# protect_media = ["firefox*", "spotify"]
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

Worker exceptions keep an **entire app family** awake while a matching worker
exists. Worker exits trigger an immediate recheck using pidfds. Use app ignore
rules for browser service workers and worker threads inside renderers.

## Commands

Requires Linux pidfds and Python 3.11+. X11 watching uses `xinput` and `stdbuf`;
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
runtime dependencies, clone this repository, and enable the user service:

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

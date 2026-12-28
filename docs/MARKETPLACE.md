# Omarchy marketplace submission

Repository URL: https://github.com/dagelf/vampireslayer

Category: System

Tags: Power management, Hyprland, System

Preview: `preview.png` (original pixel-art promotional banner)

## Listing copy

**Vampire Slayer: background browser and app idle suspend**

Chrome or Firefox eating CPU while you're out for lunch, even when they have
nothing to do? Vampire Slayer to the rescue.

After one idle minute, Watching keeps the focused app running and pauses
other eligible browsers and Electron apps. Input resumes them. Gaming pauses
eligible apps after 30 seconds off screen. Background playback can pause.

Click to cycle Watching, Gaming and Suspended. Hover to see paused apps and
counts and this week's activity. Right-click for a 12-month heatmap and stats. Double-click to edit the TOML. Save to reload immediately. Set
`protect_media = ["*"]` to keep all MPRIS playback running, or list selected
root executable patterns. The default `[]` runs no media monitor.
Use `ignore` for apps you always need, including voice chat.
Watching defaults to `"focused"`. Choose `protect = "visible"` to
keep every app on screen running or `"none"` to skip window checks.
An explicit `protect_visible` wins. Comment it out to use the focused default.
Worker exceptions remain off by default. The 1.6.1 list covers builds,
media conversion and transfers. Broader patterns are commented out.
Vampire Slayer waits 10 seconds after the last app resumes before restoring
Hyprland's unresponsive-app dialog. Set `restore_dialog_seconds` to tune it.

Also see the graphic equalizer and audio pause/cycle hotkeys linked in the README.

## Maintainer notes

- Bar widget plus singleton service; no second Quickshell process.
- Widget uses Omarchy click/drag routing and capability-scoped own-service lookup.
- Namespaced IPC exposes cycle, gaming, watching, suspended, edit and status.
- Editor uses omarchy-launch-editor; user config is created exclusively, never overwritten.
- Starts a transient systemd user unit; disables cleanly and uses ExecStopPost to resume apps.
- Requires systemd, Python 3.11+, python-dbus, python-gobject, iproute2 and Omarchy idle status with app inhibitors. Standalone X11/VNC uses xorg-xinput, coreutils and xorg-xprop for window checks.
- Uses the compositor's libwayland-client on Wayland; no privileged input-device access.
- MIT license; original generated preview.png and hand-authored monochrome pixel glyphs.
- Does not overwrite user configuration, install packages, or run sudo.
- See [validation notes](VALIDATION.md) for release checks and earlier live Omarchy testing.

[Verified 1.5.0 submission](https://github.com/omacom/omarchy-plugin-marketplace/issues/19770)

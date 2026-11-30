# keepalive

A small tray icon and CLI for KDE Plasma 6 (Wayland) that keeps your PC from sleeping or dimming the screen.

KDE already has a "Manually block sleep and screen locking" toggle inside the Power and Battery popup. The snag is that it starts off after every reboot, and you have to open the popup to flip it. I wanted something that turns on by default at login and sits next to the clock as a single coffee cup you can click.

It talks to Plasma's own `org.freedesktop.PowerManagement.Inhibit` and `org.freedesktop.ScreenSaver` D-Bus APIs, so you can block sleep and screen dimming together or separately. No third-party Python packages are needed - it uses the `dbus` and `gi` (`GLib` / `GdkPixbuf`) bindings already on openSUSE Tumbleweed. It should work on other Linux distros running Plasma 6 too, though I have only tested it on Tumbleweed.

## Install

```bash
./install.sh
```

This symlinks `~/.local/bin/keepalive`, installs the icons, and enables a `systemd --user` service (`keepalive.service`) so it starts on login. Run `./uninstall.sh` to remove it (your config in `~/.config/keepalive/config.json` stays put).

## Tray controls

- **Left-click** - toggle on or off (remembers whichever combination you last had active).
- **Middle-click** - cycle through Sleep + Screen, Sleep only, and Off.
- **Right-click** - separate checkboxes for sleep and screen dimming, **Turn Off Monitor (Keep PC Awake)**, start-on-login, notifications, and quit.

The cup icon changes with the mode: solid cup with blue steam for both, half cup with amber steam for sleep only, outline with a blue dot for screen only, and a muted slashed cup when off.

**Turn Off Monitor (Keep PC Awake)** makes sure sleep stays blocked, waits a second so your mouse release does not wake the display right back up, and calls `kscreen-doctor --dpms off`. Move the mouse or tap a key to wake it again.

If KDE tucks the icon behind the `^` tray arrow, right-click `^`, open **Configure System Tray** > **Entries**, and set **KeepAlive** to **Always shown**.

## CLI and shortcut

If you prefer a keyboard shortcut (like Omarchy's `Super + Ctrl + I`), bind `keepalive toggle` under **System Settings** > **Keyboard** > **Shortcuts**.

```bash
keepalive toggle            # toggle on/off
keepalive toggle sleep      # flip sleep blocking only
keepalive toggle screen     # flip screen dimming/lock only
keepalive screen-off        # turn off monitor after 1s, keep PC awake (--lock optional)
keepalive status --json     # machine-readable state
```

Run `keepalive --help` for the rest of the flags (`on`, `off`, `screen-on`, `quit`, `daemon`). Logs live in `journalctl --user -u keepalive.service`.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT. See [LICENSE](LICENSE).

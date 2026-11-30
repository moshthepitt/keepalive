"""Command-line interface for KeepAlive (tray daemon + Omarchy-style quick toggles)."""

from __future__ import annotations

import argparse
import json
import sys

import dbus

from . import __version__
from .daemon import DAEMON_BUS, DAEMON_IFACE, DAEMON_PATH, run_daemon
from .display import set_dpms


def _get_daemon_iface() -> dbus.Interface:
    bus = dbus.SessionBus()
    proxy = bus.get_object(DAEMON_BUS, DAEMON_PATH)
    return dbus.Interface(proxy, DAEMON_IFACE)


def _print_status(raw_json: str, as_json: bool) -> None:
    if as_json:
        print(raw_json)
        return
    data = json.loads(raw_json)
    state_str = data["label"]
    sleep_str = "ON" if data["sleep"] else "OFF"
    screen_str = "ON" if data["screen"] else "OFF"
    print(f"KeepAlive: {state_str}")
    print(f"  Prevent Sleep:                 {sleep_str}")
    print(f"  Prevent Screen Dimming & Lock: {screen_str}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="keepalive",
        description="KDE Plasma 6 tray & CLI tool to prevent system sleep and screen dimming.",
    )
    parser.add_argument("--version", action="version", version=f"keepalive {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_daemon = sub.add_parser("daemon", help="Run the tray daemon (default if no subcommand)")
    p_daemon.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")

    p_toggle = sub.add_parser("toggle", help="Toggle keepalive on/off (or sleep/screen/cycle)")
    p_toggle.add_argument(
        "target",
        nargs="?",
        default="all",
        choices=["all", "sleep", "screen", "cycle"],
        help="What to toggle (default: all)",
    )
    p_toggle.add_argument("--json", action="store_true", help="Output status as JSON")

    p_on = sub.add_parser("on", help="Turn keepalive on")
    mode_group = p_on.add_mutually_exclusive_group()
    mode_group.add_argument("--sleep-only", action="store_true", help="Prevent sleep only")
    mode_group.add_argument("--screen-only", action="store_true", help="Prevent screen dimming only")
    p_on.add_argument("--json", action="store_true", help="Output status as JSON")

    p_off = sub.add_parser("off", help="Turn keepalive off (restore normal sleep/dimming)")
    p_off.add_argument("--json", action="store_true", help="Output status as JSON")

    p_status = sub.add_parser("status", help="Show current status")
    p_status.add_argument("--json", action="store_true", help="Output status as JSON")

    p_screen_off = sub.add_parser(
        "screen-off",
        help="Turn off monitor via DPMS while keeping the PC awake",
    )
    p_screen_off.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Seconds to wait before turning off monitor (default: 1.0)",
    )
    p_screen_off.add_argument(
        "--lock",
        action="store_true",
        help="Also lock the session before turning off the monitor",
    )
    p_screen_off.add_argument("--json", action="store_true", help="Output status as JSON")

    p_screen_on = sub.add_parser("screen-on", help="Wake monitor via DPMS")
    p_screen_on.add_argument("--json", action="store_true", help="Output status as JSON")

    sub.add_parser("quit", help="Stop the running tray daemon")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None or args.command == "daemon":
        return run_daemon(verbose=getattr(args, "verbose", False))

    if args.command == "screen-on":
        try:
            iface = _get_daemon_iface()
            raw = str(iface.ScreenOn())
            _print_status(raw, args.json)
            return 0
        except dbus.DBusException:
            if set_dpms("on"):
                if not args.json:
                    print("Monitor wake requested.")
                return 0
            print("Failed to wake monitor.", file=sys.stderr)
            return 1

    try:
        iface = _get_daemon_iface()
    except dbus.DBusException:
        print(
            "KeepAlive daemon is not running. Start it with: keepalive daemon",
            file=sys.stderr,
        )
        return 1

    try:
        if args.command == "toggle":
            raw = str(iface.Toggle(args.target))
            _print_status(raw, args.json)
        elif args.command == "on":
            if args.sleep_only:
                raw = str(iface.SetState(True, False))
            elif args.screen_only:
                raw = str(iface.SetState(False, True))
            else:
                raw = str(iface.SetState(True, True))
            _print_status(raw, args.json)
        elif args.command == "off":
            raw = str(iface.SetState(False, False))
            _print_status(raw, args.json)
        elif args.command == "status":
            raw = str(iface.GetStatus())
            _print_status(raw, args.json)
        elif args.command == "screen-off":
            delay_ms = max(0, int(round(args.delay * 1000)))
            raw = str(iface.ScreenOff(delay_ms, bool(args.lock)))
            _print_status(raw, args.json)
        elif args.command == "quit":
            iface.Quit()
            print("KeepAlive stopped.")
    except dbus.DBusException as exc:
        print(f"D-Bus error: {exc}", file=sys.stderr)
        return 1

    return 0

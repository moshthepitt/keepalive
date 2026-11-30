"""Transient, replaceable desktop notifications over org.freedesktop.Notifications."""

from __future__ import annotations

import logging
from pathlib import Path

import dbus

log = logging.getLogger("keepalive.notifications")

NOTIFY_BUS = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
NOTIFY_IFACE = "org.freedesktop.Notifications"


class Notifier:
    def __init__(self, bus: dbus.SessionBus, icons_dir: Path) -> None:
        self._bus = bus
        self._icons_dir = icons_dir
        self._last_id = 0

    def send(self, summary: str, body: str, icon_name: str, timeout_ms: int = 2200) -> None:
        icon_file = self._icons_dir / f"{icon_name}.svg"
        icon_arg = str(icon_file) if icon_file.exists() else icon_name
        try:
            proxy = self._bus.get_object(NOTIFY_BUS, NOTIFY_PATH)
            iface = dbus.Interface(proxy, NOTIFY_IFACE)
            hints = dbus.Dictionary(
                {
                    "transient": dbus.Boolean(True),
                    "urgency": dbus.Byte(0),
                    "category": dbus.String("device"),
                },
                signature="sv",
            )
            self._last_id = int(
                iface.Notify(
                    dbus.String("KeepAlive"),
                    dbus.UInt32(self._last_id),
                    dbus.String(icon_arg),
                    dbus.String(summary),
                    dbus.String(body),
                    dbus.Array([], signature="s"),
                    hints,
                    dbus.Int32(timeout_ms),
                )
            )
        except dbus.DBusException as exc:
            log.debug("Notification skipped: %s", exc)

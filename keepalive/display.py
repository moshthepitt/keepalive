"""Display DPMS control (turn monitor off/on via kscreen-doctor) for KDE Plasma 6 Wayland."""

from __future__ import annotations

import logging
import shutil
import subprocess

import dbus
from gi.repository import GLib

from .inhibitor import SCREENSAVER_BUS, SCREENSAVER_IFACE, SCREENSAVER_PATH

log = logging.getLogger("keepalive.display")


def set_dpms(state: str) -> bool:
    """Turn connected displays 'off' or 'on' via kscreen-doctor without blocking."""
    if state not in ("off", "on"):
        raise ValueError(f"Unsupported DPMS state: {state}")
    binary = shutil.which("kscreen-doctor")
    if not binary:
        log.error("kscreen-doctor not found; cannot set DPMS %s", state)
        return False
    try:
        subprocess.Popen(
            [binary, "--dpms", state],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        log.info("Triggered kscreen-doctor --dpms %s", state)
        return True
    except OSError as exc:
        log.error("Failed to launch kscreen-doctor --dpms %s: %s", state, exc)
        return False


def lock_session(bus: dbus.SessionBus) -> bool:
    """Lock the active KDE Plasma session via org.freedesktop.ScreenSaver."""
    try:
        proxy = bus.get_object(SCREENSAVER_BUS, SCREENSAVER_PATH)
        iface = dbus.Interface(proxy, SCREENSAVER_IFACE)
        iface.Lock()
        log.info("Locked session via %s", SCREENSAVER_BUS)
        return True
    except dbus.DBusException as exc:
        log.warning("Failed to lock session: %s", exc)
        return False


class DisplayController:
    """Schedules delayed monitor shutoff so click/key release does not wake DPMS."""

    def __init__(self, bus: dbus.SessionBus) -> None:
        self._bus = bus
        self._pending_source_id: int | None = None

    def cancel_pending(self) -> None:
        if self._pending_source_id is not None:
            GLib.source_remove(self._pending_source_id)
            self._pending_source_id = None

    def schedule_screen_off(self, *, delay_ms: int = 1000, lock: bool = False) -> None:
        self.cancel_pending()
        delay = max(0, int(delay_ms))
        if delay == 0:
            self._execute_screen_off(lock=lock)
            return
        self._pending_source_id = GLib.timeout_add(delay, self._on_timeout, bool(lock))

    def turn_on(self) -> bool:
        self.cancel_pending()
        return set_dpms("on")

    def _on_timeout(self, lock: bool) -> bool:
        self._pending_source_id = None
        self._execute_screen_off(lock=lock)
        return False

    def _execute_screen_off(self, *, lock: bool) -> None:
        if lock:
            lock_session(self._bus)
        set_dpms("off")

"""D-Bus PowerManagement & ScreenSaver inhibition backend for KDE Plasma 6."""

from __future__ import annotations

import logging
from typing import Callable

import dbus
from gi.repository import GLib

log = logging.getLogger("keepalive.inhibitor")

APP_NAME = "KeepAlive"

POWER_BUS = "org.freedesktop.PowerManagement.Inhibit"
POWER_PATH = "/org/freedesktop/PowerManagement/Inhibit"
POWER_IFACE = "org.freedesktop.PowerManagement.Inhibit"

SCREENSAVER_BUS = "org.freedesktop.ScreenSaver"
SCREENSAVER_PATH = "/org/freedesktop/ScreenSaver"
SCREENSAVER_IFACE = "org.freedesktop.ScreenSaver"


class InhibitorManager:
    """Manages independent D-Bus inhibition cookies for sleep and screen dimming/locking."""

    def __init__(self, bus: dbus.SessionBus, on_error: Callable[[str], None] | None = None) -> None:
        self._bus = bus
        self._on_error = on_error
        self._sleep_cookie: int | None = None
        self._screen_cookie: int | None = None
        self._want_sleep = False
        self._want_screen = False
        self._retry_source_id: int | None = None

        self._bus.add_signal_receiver(
            self._on_name_owner_changed,
            signal_name="NameOwnerChanged",
            dbus_interface="org.freedesktop.DBus",
            bus_name="org.freedesktop.DBus",
        )

    @property
    def sleep_inhibited(self) -> bool:
        return self._sleep_cookie is not None

    @property
    def screen_inhibited(self) -> bool:
        return self._screen_cookie is not None

    def apply(self, *, sleep: bool, screen: bool) -> tuple[bool, bool]:
        """Synchronize D-Bus inhibitions with the desired sleep/screen flags."""
        self._want_sleep = sleep
        self._want_screen = screen

        sleep_ok = self._sync_sleep(sleep)
        screen_ok = self._sync_screen(screen)

        if not (sleep_ok and screen_ok):
            self._schedule_retry()
        else:
            self._cancel_retry()

        return sleep_ok, screen_ok

    def release_all(self) -> None:
        self._cancel_retry()
        self._want_sleep = False
        self._want_screen = False
        self._sync_sleep(False)
        self._sync_screen(False)

    def _sync_sleep(self, enable: bool) -> bool:
        if enable and self._sleep_cookie is None:
            try:
                proxy = self._bus.get_object(POWER_BUS, POWER_PATH)
                iface = dbus.Interface(proxy, POWER_IFACE)
                cookie = int(iface.Inhibit(APP_NAME, "Preventing system sleep"))
                self._sleep_cookie = cookie
                log.info("Acquired sleep inhibition cookie=%s", cookie)
                return True
            except dbus.DBusException as exc:
                log.warning("Failed to inhibit sleep (%s): %s", POWER_BUS, exc)
                return False
        if not enable and self._sleep_cookie is not None:
            cookie = self._sleep_cookie
            self._sleep_cookie = None
            try:
                proxy = self._bus.get_object(POWER_BUS, POWER_PATH)
                iface = dbus.Interface(proxy, POWER_IFACE)
                iface.UnInhibit(dbus.UInt32(cookie))
                log.info("Released sleep inhibition cookie=%s", cookie)
            except dbus.DBusException as exc:
                log.debug("UnInhibit sleep cookie=%s ignored error: %s", cookie, exc)
        return True

    def _sync_screen(self, enable: bool) -> bool:
        if enable and self._screen_cookie is None:
            try:
                proxy = self._bus.get_object(SCREENSAVER_BUS, SCREENSAVER_PATH)
                iface = dbus.Interface(proxy, SCREENSAVER_IFACE)
                cookie = int(iface.Inhibit(APP_NAME, "Preventing screen dimming and locking"))
                self._screen_cookie = cookie
                log.info("Acquired screen inhibition cookie=%s", cookie)
                return True
            except dbus.DBusException as exc:
                log.warning("Failed to inhibit screen (%s): %s", SCREENSAVER_BUS, exc)
                return False
        if not enable and self._screen_cookie is not None:
            cookie = self._screen_cookie
            self._screen_cookie = None
            try:
                proxy = self._bus.get_object(SCREENSAVER_BUS, SCREENSAVER_PATH)
                iface = dbus.Interface(proxy, SCREENSAVER_IFACE)
                iface.UnInhibit(dbus.UInt32(cookie))
                log.info("Released screen inhibition cookie=%s", cookie)
            except dbus.DBusException as exc:
                log.debug("UnInhibit screen cookie=%s ignored error: %s", cookie, exc)
        return True

    def _on_name_owner_changed(self, name: str, old_owner: str, new_owner: str) -> None:
        if name == POWER_BUS:
            self._sleep_cookie = None
            if new_owner and self._want_sleep:
                log.info("%s restarted; re-applying sleep inhibition", POWER_BUS)
                self._sync_sleep(True)
        elif name == SCREENSAVER_BUS:
            self._screen_cookie = None
            if new_owner and self._want_screen:
                log.info("%s restarted; re-applying screen inhibition", SCREENSAVER_BUS)
                self._sync_screen(True)

    def _schedule_retry(self) -> None:
        if self._retry_source_id is not None:
            return
        self._retry_source_id = GLib.timeout_add_seconds(3, self._retry_cb)

    def _cancel_retry(self) -> None:
        if self._retry_source_id is not None:
            GLib.source_remove(self._retry_source_id)
            self._retry_source_id = None

    def _retry_cb(self) -> bool:
        self._retry_source_id = None
        ok_sleep = self._sync_sleep(self._want_sleep)
        ok_screen = self._sync_screen(self._want_screen)
        if not (ok_sleep and ok_screen):
            self._schedule_retry()
        return False

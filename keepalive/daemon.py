"""KeepAlive background daemon with D-Bus control API (io.keepalive.Daemon)."""

from __future__ import annotations

import json
import logging
import signal
from pathlib import Path

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

from .config import Config
from .dbusmenu import DBusMenuObject, MenuItem
from .display import DisplayController
from .inhibitor import InhibitorManager
from .notifications import Notifier
from .state import KeepAliveState
from .tray import StatusNotifierItem

log = logging.getLogger("keepalive.daemon")

DAEMON_BUS = "io.keepalive.Daemon"
DAEMON_PATH = "/io/keepalive/Daemon"
DAEMON_IFACE = "io.keepalive.Daemon"


def resolve_icons_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "icons"


class KeepAliveDaemon(dbus.service.Object):
    """Coordinates state, PowerDevil inhibitions, tray icon, right-click menu, and CLI RPC."""

    def __init__(self, bus: dbus.SessionBus, loop: GLib.MainLoop) -> None:
        self._bus = bus
        self._loop = loop
        self._icons_dir = resolve_icons_dir()
        self._config = Config.load()

        if self._config.start_active:
            self._state = KeepAliveState(
                sleep=self._config.default_sleep,
                screen=self._config.default_screen,
                last_sleep=self._config.default_sleep,
                last_screen=self._config.default_screen,
            )
        else:
            self._state = KeepAliveState(
                sleep=False,
                screen=False,
                last_sleep=self._config.default_sleep,
                last_screen=self._config.default_screen,
            )

        self._bus_name = dbus.service.BusName(DAEMON_BUS, bus, do_not_queue=True)
        super().__init__(bus, DAEMON_PATH)

        self._inhibitor = InhibitorManager(bus)
        self._display = DisplayController(bus)
        self._notifier = Notifier(bus, self._icons_dir)
        self._menu = DBusMenuObject(bus, self._build_menu_items, str(self._icons_dir))
        self._tray = StatusNotifierItem(
            bus=bus,
            state=self._state,
            icons_dir=str(self._icons_dir),
            on_activate=self._handle_toggle_master,
            on_secondary_activate=self._handle_cycle_mode,
        )

        self._inhibitor.apply(sleep=self._state.sleep, screen=self._state.screen)
        self._menu.notify_updated()
        self._tray.notify_state_changed()
        log.info("KeepAlive started: %s", self._state.short_label)

    def _apply_and_refresh(self, *, notify: bool = True) -> None:
        self._inhibitor.apply(sleep=self._state.sleep, screen=self._state.screen)
        if self._state.active:
            self._config.default_sleep = self._state.sleep
            self._config.default_screen = self._state.screen
            self._config.save()
        self._menu.notify_updated()
        self._tray.notify_state_changed()
        if notify and self._config.notifications:
            self._notifier.send(
                summary=self._state.tooltip_title,
                body=self._state.notification_body,
                icon_name=self._state.icon_name,
            )

    # --- Actions ---

    def _handle_toggle_master(self) -> None:
        if self._state.toggle_master():
            self._apply_and_refresh(notify=True)

    def _handle_cycle_mode(self) -> None:
        if self._state.cycle_mode():
            self._apply_and_refresh(notify=True)

    def _handle_toggle_sleep(self) -> None:
        if self._state.toggle_sleep():
            self._apply_and_refresh(notify=True)

    def _handle_toggle_screen(self) -> None:
        if self._state.toggle_screen():
            self._apply_and_refresh(notify=True)

    def _handle_set_all_on(self) -> None:
        if self._state.set_flags(sleep=True, screen=True):
            self._apply_and_refresh(notify=True)

    def _handle_set_all_off(self) -> None:
        if self._state.set_flags(sleep=False, screen=False):
            self._apply_and_refresh(notify=True)

    def _handle_screen_off(self, *, delay_ms: int = 1000, lock: bool = False) -> None:
        if not self._state.sleep:
            self._state.set_flags(sleep=True)
            self._apply_and_refresh(notify=False)
        self._display.schedule_screen_off(delay_ms=delay_ms, lock=lock)

    def _handle_toggle_start_active(self) -> None:
        self._config.start_active = not self._config.start_active
        self._config.save()
        self._menu.notify_updated()

    def _handle_toggle_notifications(self) -> None:
        self._config.notifications = not self._config.notifications
        self._config.save()
        self._menu.notify_updated()

    def shutdown(self) -> None:
        log.info("Shutting down KeepAlive")
        self._display.cancel_pending()
        self._inhibitor.release_all()
        if self._loop.is_running():
            self._loop.quit()

    def _build_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                item_id=1,
                label=self._state.tooltip_title,
                enabled=False,
            ),
            MenuItem(item_id=2, item_type="separator"),
            MenuItem(
                item_id=10,
                label="Prevent Sleep (Suspend)",
                toggle_type="checkmark",
                toggle_state=1 if self._state.sleep else 0,
                on_click=self._handle_toggle_sleep,
            ),
            MenuItem(
                item_id=11,
                label="Prevent Screen Dimming & Lock",
                toggle_type="checkmark",
                toggle_state=1 if self._state.screen else 0,
                on_click=self._handle_toggle_screen,
            ),
            MenuItem(item_id=12, item_type="separator"),
            MenuItem(
                item_id=20,
                label="Keep Alive (Sleep + Screen)",
                enabled=not (self._state.sleep and self._state.screen),
                on_click=self._handle_set_all_on,
            ),
            MenuItem(
                item_id=21,
                label="Turn Off Monitor (Keep PC Awake)",
                on_click=self._handle_screen_off,
            ),
            MenuItem(
                item_id=22,
                label="Allow Sleep & Dimming (Off)",
                enabled=self._state.active,
                on_click=self._handle_set_all_off,
            ),
            MenuItem(item_id=23, item_type="separator"),
            MenuItem(
                item_id=30,
                label="Start Active on Login",
                toggle_type="checkmark",
                toggle_state=1 if self._config.start_active else 0,
                on_click=self._handle_toggle_start_active,
            ),
            MenuItem(
                item_id=31,
                label="Show Notifications",
                toggle_type="checkmark",
                toggle_state=1 if self._config.notifications else 0,
                on_click=self._handle_toggle_notifications,
            ),
            MenuItem(item_id=32, item_type="separator"),
            MenuItem(
                item_id=99,
                label="Quit KeepAlive",
                on_click=self.shutdown,
            ),
        ]

    # --- D-Bus CLI Control API (io.keepalive.Daemon) ---

    def _status_json(self) -> str:
        payload = self._state.to_dict()
        payload["sleep_inhibited"] = self._inhibitor.sleep_inhibited
        payload["screen_inhibited"] = self._inhibitor.screen_inhibited
        payload["start_active"] = self._config.start_active
        payload["notifications"] = self._config.notifications
        return json.dumps(payload)

    @dbus.service.method(DAEMON_IFACE, in_signature="", out_signature="s")
    def GetStatus(self) -> str:
        return self._status_json()

    @dbus.service.method(DAEMON_IFACE, in_signature="s", out_signature="s")
    def Toggle(self, target: str) -> str:
        t = str(target).strip().lower()
        if t in ("", "all", "master"):
            self._handle_toggle_master()
        elif t == "sleep":
            self._handle_toggle_sleep()
        elif t == "screen":
            self._handle_toggle_screen()
        elif t == "cycle":
            self._handle_cycle_mode()
        else:
            raise dbus.exceptions.DBusException(f"Unknown toggle target: {target}")
        return self._status_json()

    @dbus.service.method(DAEMON_IFACE, in_signature="bb", out_signature="s")
    def SetState(self, sleep: bool, screen: bool) -> str:
        if self._state.set_flags(sleep=bool(sleep), screen=bool(screen)):
            self._apply_and_refresh(notify=True)
        return self._status_json()

    @dbus.service.method(DAEMON_IFACE, in_signature="ib", out_signature="s")
    def ScreenOff(self, delay_ms: int, lock: bool) -> str:
        self._handle_screen_off(delay_ms=int(delay_ms), lock=bool(lock))
        return self._status_json()

    @dbus.service.method(DAEMON_IFACE, in_signature="", out_signature="s")
    def ScreenOn(self) -> str:
        self._display.turn_on()
        return self._status_json()

    @dbus.service.method(DAEMON_IFACE, in_signature="", out_signature="")
    def Quit(self) -> None:
        GLib.idle_add(self._idle_shutdown)

    def _idle_shutdown(self) -> bool:
        self.shutdown()
        return False


def run_daemon(verbose: bool = False) -> int:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    loop = GLib.MainLoop()

    try:
        daemon = KeepAliveDaemon(bus, loop)
    except dbus.exceptions.NameExistsException:
        log.info("KeepAlive daemon is already running.")
        return 0

    def _on_signal(*_args: object) -> bool:
        daemon.shutdown()
        return False

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, _on_signal)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, _on_signal)

    try:
        loop.run()
    finally:
        daemon.shutdown()
    return 0

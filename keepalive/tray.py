"""org.kde.StatusNotifierItem implementation for KDE Plasma 6 system tray."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable

import dbus
import dbus.service
from gi.repository import GLib

from .dbusmenu import DBUSMENU_PATH
from .icons import IconCache
from .state import KeepAliveState

log = logging.getLogger("keepalive.tray")

SNI_IFACE = "org.kde.StatusNotifierItem"
SNI_PATH = "/StatusNotifierItem"
SNW_BUS = "org.kde.StatusNotifierWatcher"
SNW_PATH = "/StatusNotifierWatcher"
SNW_IFACE = "org.kde.StatusNotifierWatcher"


class StatusNotifierItem(dbus.service.Object):
    """Native KDE Plasma 6 system tray icon over D-Bus (StatusNotifierItem)."""

    def __init__(
        self,
        bus: dbus.SessionBus,
        state: KeepAliveState,
        icons_dir: str,
        on_activate: Callable[[], None],
        on_secondary_activate: Callable[[], None],
    ) -> None:
        self._bus = bus
        self._state = state
        self._icons_dir = icons_dir
        self._icon_cache = IconCache(Path(icons_dir))
        self._on_activate = on_activate
        self._on_secondary_activate = on_secondary_activate
        self._sni_bus_name_str = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._sni_bus_name = dbus.service.BusName(self._sni_bus_name_str, bus)
        self._retry_source_id: int | None = None

        super().__init__(bus, SNI_PATH)

        self._bus.add_signal_receiver(
            self._on_name_owner_changed,
            signal_name="NameOwnerChanged",
            dbus_interface="org.freedesktop.DBus",
            bus_name="org.freedesktop.DBus",
        )
        self.register_with_watcher()

    def register_with_watcher(self) -> bool:
        try:
            proxy = self._bus.get_object(SNW_BUS, SNW_PATH)
            iface = dbus.Interface(proxy, SNW_IFACE)
            iface.RegisterStatusNotifierItem(self._sni_bus_name_str)
            log.info("Registered %s with %s", self._sni_bus_name_str, SNW_BUS)
            self._cancel_retry()
            return True
        except dbus.DBusException as exc:
            log.warning("Could not register with %s yet: %s", SNW_BUS, exc)
            self._schedule_retry()
            return False

    def notify_state_changed(self) -> None:
        self.NewIcon()
        self.NewTitle()
        self.NewToolTip()
        self.NewStatus(dbus.String("Active"))

    def _on_name_owner_changed(self, name: str, old_owner: str, new_owner: str) -> None:
        if name == SNW_BUS and new_owner:
            log.info("%s appeared/restarted; re-registering tray icon", SNW_BUS)
            self.register_with_watcher()

    def _schedule_retry(self) -> None:
        if self._retry_source_id is not None:
            return
        self._retry_source_id = GLib.timeout_add_seconds(2, self._retry_cb)

    def _cancel_retry(self) -> None:
        if self._retry_source_id is not None:
            GLib.source_remove(self._retry_source_id)
            self._retry_source_id = None

    def _retry_cb(self) -> bool:
        self._retry_source_id = None
        self.register_with_watcher()
        return False

    # --- Properties ---

    def _all_properties(self) -> dict[str, object]:
        empty_pixmap = dbus.Array([], signature="(iiay)")
        icon_pixmap = self._icon_cache.get_pixmap(self._state.icon_name)
        tooltip = dbus.Struct(
            (
                dbus.String(""),
                icon_pixmap,
                dbus.String(self._state.tooltip_title),
                dbus.String(self._state.tooltip_description),
            ),
            signature="sa(iiay)ss",
        )
        return {
            "Category": dbus.String("SystemServices"),
            "Id": dbus.String("keepalive"),
            "Title": dbus.String(self._state.tooltip_title),
            "Status": dbus.String("Active"),
            "WindowId": dbus.UInt32(0),
            "IconName": dbus.String(""),
            "IconPixmap": icon_pixmap,
            "IconThemePath": dbus.String(""),
            "OverlayIconName": dbus.String(""),
            "OverlayIconPixmap": empty_pixmap,
            "AttentionIconName": dbus.String(""),
            "AttentionIconPixmap": empty_pixmap,
            "AttentionMovieName": dbus.String(""),
            "ToolTip": tooltip,
            "ItemIsMenu": dbus.Boolean(False),
            "Menu": dbus.ObjectPath(DBUSMENU_PATH),
        }

    @dbus.service.method(dbus.PROPERTIES_IFACE, in_signature="ss", out_signature="v")
    def Get(self, interface_name: str, property_name: str) -> object:
        if interface_name != SNI_IFACE:
            raise dbus.exceptions.DBusException(f"Unknown interface {interface_name}")
        props = self._all_properties()
        if property_name not in props:
            raise dbus.exceptions.DBusException(f"Unknown property {property_name}")
        return props[property_name]

    @dbus.service.method(dbus.PROPERTIES_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface_name: str) -> dbus.Dictionary:
        if interface_name != SNI_IFACE:
            return dbus.Dictionary({}, signature="sv")
        return dbus.Dictionary(self._all_properties(), signature="sv")

    @dbus.service.method(dbus.PROPERTIES_IFACE, in_signature="ssv", out_signature="")
    def Set(self, interface_name: str, property_name: str, value: object) -> None:
        raise dbus.exceptions.DBusException("Properties are read-only")

    # --- StatusNotifierItem methods ---

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def Activate(self, x: int, y: int) -> None:
        self._on_activate()

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def SecondaryActivate(self, x: int, y: int) -> None:
        self._on_secondary_activate()

    @dbus.service.method(SNI_IFACE, in_signature="ii", out_signature="")
    def ContextMenu(self, x: int, y: int) -> None:
        pass

    @dbus.service.method(SNI_IFACE, in_signature="is", out_signature="")
    def Scroll(self, delta: int, orientation: str) -> None:
        pass

    # --- StatusNotifierItem signals ---

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewTitle(self) -> None:
        pass

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewIcon(self) -> None:
        pass

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewAttentionIcon(self) -> None:
        pass

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewOverlayIcon(self) -> None:
        pass

    @dbus.service.signal(SNI_IFACE, signature="")
    def NewToolTip(self) -> None:
        pass

    @dbus.service.signal(SNI_IFACE, signature="s")
    def NewStatus(self, status: str) -> None:
        pass

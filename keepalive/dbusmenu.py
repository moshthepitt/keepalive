"""com.canonical.dbusmenu implementation for native KDE Plasma 6 tray context menus."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

import dbus
import dbus.service

log = logging.getLogger("keepalive.dbusmenu")

DBUSMENU_IFACE = "com.canonical.dbusmenu"
DBUSMENU_PATH = "/MenuBar"


@dataclass
class MenuItem:
    item_id: int
    label: str = ""
    item_type: str = "standard"  # "standard" or "separator"
    enabled: bool = True
    visible: bool = True
    toggle_type: str = ""  # "" or "checkmark" or "radio"
    toggle_state: int = -1  # 0=off, 1=on, -1=indeterminate
    on_click: Callable[[], None] | None = field(default=None, repr=False)

    def to_dbus_props(self, requested: list[str] | None = None) -> dbus.Dictionary:
        props: dict[str, object] = {}
        if self.item_type == "separator":
            props["type"] = dbus.String("separator")
            props["visible"] = dbus.Boolean(self.visible)
        else:
            props["label"] = dbus.String(self.label)
            props["enabled"] = dbus.Boolean(self.enabled)
            props["visible"] = dbus.Boolean(self.visible)
            if self.toggle_type:
                props["toggle-type"] = dbus.String(self.toggle_type)
                props["toggle-state"] = dbus.Int32(self.toggle_state)
        if requested:
            req_set = set(requested)
            props = {k: v for k, v in props.items() if k in req_set}
        return dbus.Dictionary(props, signature="sv")


class DBusMenuObject(dbus.service.Object):
    """Exports /MenuBar implementing com.canonical.dbusmenu + org.freedesktop.DBus.Properties."""

    def __init__(
        self,
        bus: dbus.SessionBus,
        build_items: Callable[[], list[MenuItem]],
        icons_dir: str,
    ) -> None:
        super().__init__(bus, DBUSMENU_PATH)
        self._build_items = build_items
        self._icons_dir = icons_dir
        self._revision = 1
        self._items: list[MenuItem] = []
        self._by_id: dict[int, MenuItem] = {}
        self._refresh_cache()

    def _refresh_cache(self) -> None:
        self._items = self._build_items()
        self._by_id = {item.item_id: item for item in self._items}

    def notify_updated(self) -> None:
        self._refresh_cache()
        self._revision += 1
        self.LayoutUpdated(dbus.UInt32(self._revision), dbus.Int32(0))

    # --- org.freedesktop.DBus.Properties ---

    def _all_properties(self) -> dict[str, object]:
        return {
            "Version": dbus.UInt32(3),
            "TextDirection": dbus.String("ltr"),
            "Status": dbus.String("normal"),
            "IconThemePath": dbus.Array([dbus.String(self._icons_dir)], signature="s"),
        }

    @dbus.service.method(dbus.PROPERTIES_IFACE, in_signature="ss", out_signature="v")
    def Get(self, interface_name: str, property_name: str) -> object:
        if interface_name != DBUSMENU_IFACE:
            raise dbus.exceptions.DBusException(f"Unknown interface {interface_name}")
        props = self._all_properties()
        if property_name not in props:
            raise dbus.exceptions.DBusException(f"Unknown property {property_name}")
        return props[property_name]

    @dbus.service.method(dbus.PROPERTIES_IFACE, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface_name: str) -> dbus.Dictionary:
        if interface_name != DBUSMENU_IFACE:
            return dbus.Dictionary({}, signature="sv")
        return dbus.Dictionary(self._all_properties(), signature="sv")

    @dbus.service.method(dbus.PROPERTIES_IFACE, in_signature="ssv", out_signature="")
    def Set(self, interface_name: str, property_name: str, value: object) -> None:
        raise dbus.exceptions.DBusException("Properties are read-only")

    # --- com.canonical.dbusmenu ---

    @dbus.service.method(DBUSMENU_IFACE, in_signature="iias", out_signature="u(ia{sv}av)")
    def GetLayout(
        self, parent_id: int, recursion_depth: int, property_names: list[str]
    ) -> tuple[dbus.UInt32, dbus.Struct]:
        req = [str(p) for p in property_names] if property_names else None
        if int(parent_id) == 0:
            children = []
            if int(recursion_depth) != 0:
                for item in self._items:
                    node = dbus.Struct(
                        (
                            dbus.Int32(item.item_id),
                            item.to_dbus_props(req),
                            dbus.Array([], signature="v"),
                        ),
                        signature="ia{sv}av",
                        variant_level=1,
                    )
                    children.append(node)
            root_props = dbus.Dictionary(
                {"children-display": dbus.String("submenu")}, signature="sv"
            )
            root = dbus.Struct(
                (dbus.Int32(0), root_props, dbus.Array(children, signature="v")),
                signature="ia{sv}av",
            )
            return dbus.UInt32(self._revision), root

        item = self._by_id.get(int(parent_id))
        if item is None:
            empty = dbus.Struct(
                (
                    dbus.Int32(int(parent_id)),
                    dbus.Dictionary({}, signature="sv"),
                    dbus.Array([], signature="v"),
                ),
                signature="ia{sv}av",
            )
            return dbus.UInt32(self._revision), empty

        node = dbus.Struct(
            (
                dbus.Int32(item.item_id),
                item.to_dbus_props(req),
                dbus.Array([], signature="v"),
            ),
            signature="ia{sv}av",
        )
        return dbus.UInt32(self._revision), node

    @dbus.service.method(DBUSMENU_IFACE, in_signature="aias", out_signature="a(ia{sv})")
    def GetGroupProperties(
        self, ids: list[int], property_names: list[str]
    ) -> dbus.Array:
        req = [str(p) for p in property_names] if property_names else None
        target_ids = [int(i) for i in ids] if ids else [item.item_id for item in self._items]
        result = []
        for item_id in target_ids:
            item = self._by_id.get(item_id)
            if item is not None:
                result.append(
                    dbus.Struct((dbus.Int32(item_id), item.to_dbus_props(req)), signature="ia{sv}")
                )
        return dbus.Array(result, signature="(ia{sv})")

    @dbus.service.method(DBUSMENU_IFACE, in_signature="is", out_signature="v")
    def GetProperty(self, item_id: int, name: str) -> object:
        item = self._by_id.get(int(item_id))
        if item is None:
            return dbus.String("")
        props = item.to_dbus_props([str(name)])
        return props.get(str(name), dbus.String(""))

    @dbus.service.method(DBUSMENU_IFACE, in_signature="isvu", out_signature="")
    def Event(self, item_id: int, event_id: str, data: object, timestamp: int) -> None:
        if str(event_id) == "clicked":
            item = self._by_id.get(int(item_id))
            if item and item.on_click:
                try:
                    item.on_click()
                except Exception:
                    log.exception("Menu action failed for item_id=%s", item_id)

    @dbus.service.method(DBUSMENU_IFACE, in_signature="a(isvu)", out_signature="ai")
    def EventGroup(self, events: list[tuple[int, str, object, int]]) -> dbus.Array:
        not_found = []
        for item_id, event_id, data, timestamp in events:
            if int(item_id) not in self._by_id:
                not_found.append(dbus.Int32(int(item_id)))
            else:
                self.Event(item_id, event_id, data, timestamp)
        return dbus.Array(not_found, signature="i")

    @dbus.service.method(DBUSMENU_IFACE, in_signature="i", out_signature="b")
    def AboutToShow(self, item_id: int) -> dbus.Boolean:
        return dbus.Boolean(False)

    @dbus.service.method(DBUSMENU_IFACE, in_signature="ai", out_signature="(aiai)")
    def AboutToShowGroup(self, ids: list[int]) -> tuple[dbus.Array, dbus.Array]:
        return dbus.Array([], signature="i"), dbus.Array([], signature="i")

    @dbus.service.signal(DBUSMENU_IFACE, signature="ui")
    def LayoutUpdated(self, revision: int, parent: int) -> None:
        pass

    @dbus.service.signal(DBUSMENU_IFACE, signature="a(ia{sv})a(ias)")
    def ItemsPropertiesUpdated(self, updated_props: list, removed_props: list) -> None:
        pass

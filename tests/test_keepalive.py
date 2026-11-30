"""Unit tests for KeepAlive state, config, inhibitor, menu, CLI, and SVG icons."""

from __future__ import annotations

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import dbus

from keepalive.cli import build_parser
from keepalive.config import Config
from keepalive.dbusmenu import MenuItem
from keepalive.display import DisplayController, lock_session, set_dpms
from keepalive.icons import IconCache, rgba_to_argb_bytes
from keepalive.inhibitor import (
    POWER_BUS,
    POWER_PATH,
    SCREENSAVER_BUS,
    SCREENSAVER_PATH,
    InhibitorManager,
)
from keepalive.state import KeepAliveState


class TestKeepAliveState(unittest.TestCase):
    def test_defaults_full_active(self) -> None:
        s = KeepAliveState()
        self.assertTrue(s.active)
        self.assertEqual(s.mode, "full")
        self.assertEqual(s.icon_name, "keepalive-full")

    def test_toggle_master_remembers_last_mode(self) -> None:
        s = KeepAliveState(sleep=True, screen=False)
        self.assertEqual(s.mode, "sleep")

        changed = s.toggle_master()
        self.assertTrue(changed)
        self.assertFalse(s.active)
        self.assertEqual(s.mode, "off")

        changed = s.toggle_master()
        self.assertTrue(changed)
        self.assertEqual(s.mode, "sleep")
        self.assertTrue(s.sleep)
        self.assertFalse(s.screen)

    def test_independent_toggles(self) -> None:
        s = KeepAliveState(sleep=True, screen=True)
        s.toggle_screen()
        self.assertEqual(s.mode, "sleep")
        s.toggle_sleep()
        self.assertEqual(s.mode, "off")
        s.toggle_screen()
        self.assertEqual(s.mode, "screen")
        self.assertEqual(s.icon_name, "keepalive-screen")

    def test_cycle_mode(self) -> None:
        s = KeepAliveState(sleep=True, screen=True)
        s.cycle_mode()
        self.assertEqual(s.mode, "sleep")
        s.cycle_mode()
        self.assertEqual(s.mode, "off")
        s.cycle_mode()
        self.assertEqual(s.mode, "full")


class TestConfig(unittest.TestCase):
    def test_roundtrip_and_corrupt_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            self.assertEqual(Config.load(path), Config())

            cfg = Config(start_active=False, default_sleep=True, default_screen=False, notifications=False)
            cfg.save(path)
            self.assertEqual(Config.load(path), cfg)

            path.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(Config.load(path), Config())


class TestInhibitorManager(unittest.TestCase):
    def test_independent_inhibit_and_restart_recovery(self) -> None:
        fake_bus = mock.MagicMock()
        power_iface = mock.MagicMock()
        screen_iface = mock.MagicMock()
        power_iface.Inhibit.side_effect = [101, 102]
        screen_iface.Inhibit.side_effect = [201, 202]

        def fake_get_object(bus_name: str, path: str) -> str:
            return f"{bus_name}:{path}"

        fake_bus.get_object.side_effect = fake_get_object

        def fake_interface(proxy: str, iface_name: str) -> mock.MagicMock:
            if proxy == f"{POWER_BUS}:{POWER_PATH}":
                return power_iface
            if proxy == f"{SCREENSAVER_BUS}:{SCREENSAVER_PATH}":
                return screen_iface
            raise AssertionError(f"Unexpected proxy {proxy}")

        with mock.patch("dbus.Interface", side_effect=fake_interface):
            mgr = InhibitorManager(fake_bus)
            self.assertEqual(mgr.apply(sleep=True, screen=True), (True, True))
            self.assertTrue(mgr.sleep_inhibited)
            self.assertTrue(mgr.screen_inhibited)
            power_iface.Inhibit.assert_called_once()
            screen_iface.Inhibit.assert_called_once()

            # Disable screen only -> uninhibits screen, keeps sleep
            self.assertEqual(mgr.apply(sleep=True, screen=False), (True, True))
            self.assertTrue(mgr.sleep_inhibited)
            self.assertFalse(mgr.screen_inhibited)
            screen_iface.UnInhibit.assert_called_once_with(dbus.UInt32(201))

            # Simulate PowerDevil restart -> re-acquires sleep cookie
            mgr._on_name_owner_changed(POWER_BUS, ":1.10", ":1.99")
            self.assertEqual(power_iface.Inhibit.call_count, 2)
            self.assertTrue(mgr.sleep_inhibited)

            # Release all -> uninhibits new cookie 102
            mgr.release_all()
            power_iface.UnInhibit.assert_called_once_with(dbus.UInt32(102))
            self.assertFalse(mgr.sleep_inhibited)
            self.assertFalse(mgr.screen_inhibited)


class TestMenuAndCLI(unittest.TestCase):
    def test_menu_item_props(self) -> None:
        item = MenuItem(item_id=10, label="Prevent Sleep", toggle_type="checkmark", toggle_state=1)
        props = item.to_dbus_props()
        self.assertEqual(str(props["label"]), "Prevent Sleep")
        self.assertEqual(str(props["toggle-type"]), "checkmark")
        self.assertEqual(int(props["toggle-state"]), 1)

        sep = MenuItem(item_id=2, item_type="separator")
        self.assertEqual(str(sep.to_dbus_props()["type"]), "separator")

    def test_cli_parser(self) -> None:
        parser = build_parser()
        self.assertIsNone(parser.parse_args([]).command)
        self.assertEqual(parser.parse_args(["toggle"]).target, "all")
        self.assertEqual(parser.parse_args(["toggle", "screen"]).target, "screen")
        self.assertTrue(parser.parse_args(["on", "--sleep-only"]).sleep_only)
        self.assertEqual(parser.parse_args(["status", "--json"]).command, "status")

        screen_off = parser.parse_args(["screen-off", "--delay", "0.5", "--lock"])
        self.assertEqual(screen_off.command, "screen-off")
        self.assertAlmostEqual(screen_off.delay, 0.5)
        self.assertTrue(screen_off.lock)
        self.assertEqual(parser.parse_args(["screen-on"]).command, "screen-on")


class TestDisplay(unittest.TestCase):
    def test_set_dpms_invokes_kscreen_doctor(self) -> None:
        with (
            mock.patch("keepalive.display.shutil.which", return_value="/usr/bin/kscreen-doctor"),
            mock.patch("keepalive.display.subprocess.Popen") as popen,
        ):
            self.assertTrue(set_dpms("off"))
            popen.assert_called_once()
            self.assertEqual(popen.call_args.args[0], ["/usr/bin/kscreen-doctor", "--dpms", "off"])

    def test_set_dpms_rejects_invalid_state(self) -> None:
        with self.assertRaises(ValueError):
            set_dpms("standby")

    def test_display_controller_immediate_with_lock(self) -> None:
        fake_bus = mock.MagicMock()
        ss_iface = mock.MagicMock()
        with (
            mock.patch("dbus.Interface", return_value=ss_iface),
            mock.patch("keepalive.display.set_dpms", return_value=True) as dpms_mock,
        ):
            ctrl = DisplayController(fake_bus)
            ctrl.schedule_screen_off(delay_ms=0, lock=True)
            ss_iface.Lock.assert_called_once()
            dpms_mock.assert_called_once_with("off")

    def test_display_controller_schedules_and_cancels(self) -> None:
        fake_bus = mock.MagicMock()
        with (
            mock.patch("keepalive.display.GLib.timeout_add", side_effect=[42, 43]) as timeout_mock,
            mock.patch("keepalive.display.GLib.source_remove") as remove_mock,
            mock.patch("keepalive.display.set_dpms", return_value=True) as dpms_mock,
        ):
            ctrl = DisplayController(fake_bus)
            ctrl.schedule_screen_off(delay_ms=1000, lock=False)
            timeout_mock.assert_called_once()
            # Scheduling again cancels previous timer
            ctrl.schedule_screen_off(delay_ms=500, lock=False)
            remove_mock.assert_called_once_with(42)
            # Waking cancels pending off timer and turns DPMS on
            ctrl.turn_on()
            remove_mock.assert_any_call(43)
            dpms_mock.assert_called_once_with("on")

    def test_lock_session_handles_dbus_error(self) -> None:
        fake_bus = mock.MagicMock()
        fake_bus.get_object.side_effect = dbus.DBusException("no screensaver")
        self.assertFalse(lock_session(fake_bus))


class TestIcons(unittest.TestCase):
    def test_all_svg_icons_valid(self) -> None:
        icons_dir = Path(__file__).resolve().parent.parent / "icons"
        for name in ("keepalive-full.svg", "keepalive-sleep.svg", "keepalive-screen.svg", "keepalive-off.svg"):
            p = icons_dir / name
            self.assertTrue(p.exists(), f"Missing icon: {p}")
            root = ET.parse(p).getroot()
            self.assertTrue(root.tag.endswith("svg"))

    def test_rgba_to_argb_conversion(self) -> None:
        # 2x1 image with 2 bytes row padding: pixel0=(10,20,30,255), pixel1=(40,50,60,128)
        raw = bytes([10, 20, 30, 255, 40, 50, 60, 128, 99, 99])
        argb = rgba_to_argb_bytes(raw, width=2, height=1, rowstride=10, channels=4)
        self.assertEqual(argb, bytes([255, 10, 20, 30, 128, 40, 50, 60]))

    def test_icon_cache_rasterizes_all_modes(self) -> None:
        icons_dir = Path(__file__).resolve().parent.parent / "icons"
        cache = IconCache(icons_dir, sizes=(22, 32))
        for name in ("keepalive-full", "keepalive-sleep", "keepalive-screen", "keepalive-off"):
            arr = cache.get_pixmap(name)
            self.assertEqual(len(arr), 2)
            w, h, data = arr[0]
            self.assertEqual((int(w), int(h)), (22, 22))
            self.assertEqual(len(data), 22 * 22 * 4)
            # Ensure icon isn't completely transparent
            self.assertGreater(sum(data[::4]), 0)


if __name__ == "__main__":
    unittest.main()

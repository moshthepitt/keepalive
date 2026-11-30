"""SVG-to-StatusNotifierItem ARGB32 IconPixmap loader with in-memory caching."""

from __future__ import annotations

import logging
from pathlib import Path

import dbus
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

log = logging.getLogger("keepalive.icons")

ICON_SIZES = (22, 32, 48)


def rgba_to_argb_bytes(pixels: bytes, width: int, height: int, rowstride: int, channels: int) -> bytes:
    """Convert tightly or padded GdkPixbuf RGB(A) bytes to tightly packed ARGB32 (network byte order)."""
    out = bytearray(width * height * 4)
    dst = 0
    for y in range(height):
        row_start = y * rowstride
        for x in range(width):
            src = row_start + x * channels
            r = pixels[src]
            g = pixels[src + 1]
            b = pixels[src + 2]
            a = pixels[src + 3] if channels == 4 else 255
            out[dst] = a
            out[dst + 1] = r
            out[dst + 2] = g
            out[dst + 3] = b
            dst += 4
    return bytes(out)


def load_svg_as_sni_pixmap(svg_path: Path, sizes: tuple[int, ...] = ICON_SIZES) -> dbus.Array:
    """Rasterize an SVG icon into a StatusNotifierItem IconPixmap array a(iiay)."""
    entries = []
    for size in sizes:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(svg_path), size, size, True)
        w = pixbuf.get_width()
        h = pixbuf.get_height()
        rowstride = pixbuf.get_rowstride()
        channels = pixbuf.get_n_channels()
        argb = rgba_to_argb_bytes(pixbuf.get_pixels(), w, h, rowstride, channels)
        entries.append(
            dbus.Struct(
                (dbus.Int32(w), dbus.Int32(h), dbus.ByteArray(argb)),
                signature="iiay",
            )
        )
    return dbus.Array(entries, signature="(iiay)")


class IconCache:
    """Caches rasterized SNI pixmaps for KeepAlive tray states."""

    def __init__(self, icons_dir: Path, sizes: tuple[int, ...] = ICON_SIZES) -> None:
        self._icons_dir = icons_dir
        self._sizes = sizes
        self._cache: dict[str, dbus.Array] = {}

    def get_pixmap(self, icon_name: str) -> dbus.Array:
        if icon_name not in self._cache:
            svg_path = self._icons_dir / f"{icon_name}.svg"
            if svg_path.exists():
                try:
                    self._cache[icon_name] = load_svg_as_sni_pixmap(svg_path, self._sizes)
                except Exception as exc:
                    log.warning("Failed to rasterize %s: %s", svg_path, exc)
                    self._cache[icon_name] = dbus.Array([], signature="(iiay)")
            else:
                log.warning("Icon file not found: %s", svg_path)
                self._cache[icon_name] = dbus.Array([], signature="(iiay)")
        return self._cache[icon_name]

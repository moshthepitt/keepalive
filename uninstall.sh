#!/usr/bin/env bash
set -euo pipefail

BIN_DIR="${HOME}/.local/bin"
SYSTEMD_USER_DIR="${HOME}/.config/systemd/user"
AUTOSTART_DIR="${HOME}/.config/autostart"
APPS_DIR="${HOME}/.local/share/applications"
ICON_STATUS_DIR="${HOME}/.local/share/icons/hicolor/scalable/status"
ICON_APPS_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

systemctl --user disable --now keepalive.service >/dev/null 2>&1 || true

if command -v keepalive >/dev/null 2>&1; then
    keepalive quit >/dev/null 2>&1 || true
fi

rm -f \
    "${BIN_DIR}/keepalive" \
    "${SYSTEMD_USER_DIR}/keepalive.service" \
    "${AUTOSTART_DIR}/keepalive.desktop" \
    "${APPS_DIR}/keepalive.desktop" \
    "${ICON_APPS_DIR}/keepalive.svg" \
    "${ICON_STATUS_DIR}"/keepalive-*.svg

systemctl --user daemon-reload >/dev/null 2>&1 || true

echo "Uninstalled KeepAlive (config in ~/.config/keepalive/config.json was kept)."

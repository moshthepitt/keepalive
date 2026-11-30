#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SYSTEMD_USER_DIR="${HOME}/.config/systemd/user"
AUTOSTART_DIR="${HOME}/.config/autostart"
APPS_DIR="${HOME}/.local/share/applications"
ICON_STATUS_DIR="${HOME}/.local/share/icons/hicolor/scalable/status"
ICON_APPS_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"

chmod +x "${ROOT_DIR}/keepalive-cli" "${ROOT_DIR}/install.sh" "${ROOT_DIR}/uninstall.sh"

mkdir -p "${BIN_DIR}" "${SYSTEMD_USER_DIR}" "${APPS_DIR}" "${ICON_STATUS_DIR}" "${ICON_APPS_DIR}"

# Remove legacy XDG autostart file if present (systemd --user manages autostart)
rm -f "${AUTOSTART_DIR}/keepalive.desktop"

ln -sfn "${ROOT_DIR}/keepalive-cli" "${BIN_DIR}/keepalive"

for svg in "${ROOT_DIR}"/icons/keepalive-*.svg; do
    ln -sfn "${svg}" "${ICON_STATUS_DIR}/$(basename "${svg}")"
done
ln -sfn "${ROOT_DIR}/icons/keepalive-full.svg" "${ICON_APPS_DIR}/keepalive.svg"

cat > "${APPS_DIR}/keepalive.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=KeepAlive
GenericName=Sleep & Screen Dimming Inhibitor
Comment=Keep your PC awake and toggle sleep or screen dimming from the system tray
Exec=${BIN_DIR}/keepalive daemon
Icon=keepalive
Terminal=false
Categories=Utility;System;
Keywords=sleep;caffeine;awake;idle;screen;dim;lock;
StartupNotify=false
EOF

cat > "${SYSTEMD_USER_DIR}/keepalive.service" <<EOF
[Unit]
Description=KeepAlive — KDE Plasma tray & sleep/screen-dimming inhibitor
PartOf=graphical-session.target
After=graphical-session.target plasma-powerdevil.service

[Service]
Type=simple
ExecStart=${BIN_DIR}/keepalive daemon
Restart=on-failure
RestartSec=2

[Install]
WantedBy=graphical-session.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now keepalive.service
systemctl --user restart keepalive.service

sleep 0.8

echo "Installed KeepAlive:"
echo "  CLI:      ${BIN_DIR}/keepalive"
echo "  Service:  ${SYSTEMD_USER_DIR}/keepalive.service (enabled & running)"
echo "  Launcher: ${APPS_DIR}/keepalive.desktop"
echo ""
"${BIN_DIR}/keepalive" status

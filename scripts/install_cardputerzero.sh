#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
echo "[CardputerZero Amiibo] Installing dependencies in ${APP_DIR}..."

sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-pil fonts-noto-cjk

mkdir -p "${APP_DIR}/amiibo" "${APP_DIR}/data"

# Optional systemd service helper (not enabled automatically)
cat <<EOF > "${APP_DIR}/scripts/cardputerzero-amiibo.service"
[Unit]
Description=CardputerZero Amiibo Emulator
After=multi-user.target

[Service]
Type=simple
WorkingDirectory=${APP_DIR}
ExecStart=/usr/bin/python3 ${APP_DIR}/main.py --driver fb0
StandardInput=tty
TTYPath=/dev/tty1
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF

echo "Done! Put your own .bin/.nfc backups into ${APP_DIR}/amiibo/"
echo "Run with: python3 ${APP_DIR}/main.py --driver fb0"

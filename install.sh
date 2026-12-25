#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Installing GAMDIAS ATLAS M1 Linux controller..."
chmod +x "$REPO_DIR/bin/atlas-m1" "$REPO_DIR/bin/atlas-m1-daemon"

mkdir -p "$HOME/.local/bin" "$HOME/.config/systemd/user"
ln -sf "$REPO_DIR/bin/atlas-m1" "$HOME/.local/bin/atlas-m1"
ln -sf "$REPO_DIR/bin/atlas-m1-daemon" "$HOME/.local/bin/atlas-m1-temp.py"
cp "$REPO_DIR/systemd/atlas-m1-temp.service" "$HOME/.config/systemd/user/atlas-m1-temp.service"

if [[ ! -f /etc/udev/rules.d/70-gamdias-atlas-m1.rules ]]; then
  echo "Installing udev rule (requires sudo)..."
  sudo install -m 644 "$REPO_DIR/udev/70-gamdias-atlas-m1.rules" /etc/udev/rules.d/70-gamdias-atlas-m1.rules
  sudo udevadm control --reload-rules
  sudo udevadm trigger --subsystem-match=hidraw
fi

systemctl --user daemon-reload
systemctl --user enable --now atlas-m1-temp.service
echo "Done! Try: atlas-m1 status"

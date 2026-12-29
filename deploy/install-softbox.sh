#!/usr/bin/env bash
# Optional, adds the softbox control. Run after install.sh: sudo ./deploy/install-softbox.sh
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "Please run with sudo" >&2; exit 1; }

src=$(cd "$(dirname "$0")" && pwd)
dir=/opt/homeserver-metrics
[[ -f $dir/compose.yaml ]] || { echo "Please run install.sh first" >&2; exit 1; }

command -v ddcutil >/dev/null || { apt-get update && apt-get install --yes ddcutil; }

# Gives ddcutil access to the monitor, now and after every boot
echo i2c-dev >/etc/modules-load.d/i2c-dev.conf
modprobe i2c-dev

install -d -m 755 "$dir/softbox"
install -m 644 "$src/softbox.py" "$dir/softbox.py"
install -m 644 "$src"/homeserver-softbox.{service,socket} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now homeserver-softbox.socket
systemctl restart homeserver-softbox.service

echo "State: $(curl --fail --silent --show-error --max-time 40 --unix-socket "$dir/softbox/softbox.sock" http://softbox/)"
echo "If brightness is null while the softbox is on, the monitor did not answer: journalctl -u homeserver-softbox -n 20"

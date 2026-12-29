#!/usr/bin/env bash
# Einmalig am Server ausführen: sudo ./deploy/install.sh ghcr.io/<github-name>/homeserver-metrics
# Nochmals ausführen, wenn sich compose.yaml oder deploy/ geändert haben.
set -euo pipefail

image=${1:?Image fehlt, z. B. ghcr.io/name/homeserver-metrics}
[[ $image =~ ^ghcr\.io/[a-z0-9-]+/[a-z0-9._-]+$ ]] || { echo "Ungültiges Image (nur Kleinbuchstaben): $image" >&2; exit 1; }
[[ $EUID -eq 0 ]] || { echo "Bitte mit sudo ausführen" >&2; exit 1; }

src=$(cd "$(dirname "$0")/.." && pwd)
dir=/opt/homeserver-metrics

# Gehört root, weil der Timer das Skript als root ausführt.
install -d -m 755 "$dir"
install -m 644 "$src/compose.yaml" "$dir/compose.yaml"
install -m 755 "$src/deploy/update.sh" "$dir/update.sh"
echo "IMAGE=$image" >"$dir/deploy.conf"

if [[ ! -f $dir/.env ]]; then
  (umask 077 && printf 'POSTGRES_PASSWORD=%s\nINGEST_TOKEN=%s\n' \
    "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" >"$dir/.env")
  echo "Neue Zugangsdaten in $dir/.env erzeugt"
fi

install -m 644 "$src"/deploy/homeserver-metrics-update.{service,timer} /etc/systemd/system/
systemctl daemon-reload

# Geänderte compose.yaml auch ohne neues Image übernehmen
if [[ -f $dir/.current ]]; then
  (cd "$dir" && docker compose up --detach --wait --wait-timeout 120)
fi

systemctl start homeserver-metrics-update.service
systemctl enable --now homeserver-metrics-update.timer
echo "Fertig: http://$(hostname):8000"

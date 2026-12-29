#!/usr/bin/env bash
# Run once on the server: sudo ./deploy/install.sh ghcr.io/<github-user>/homeserver-metrics
# Run again whenever compose.yaml or deploy/ changed.
set -euo pipefail

image=${1:?image missing, e.g. ghcr.io/user/homeserver-metrics}
[[ $image =~ ^ghcr\.io/[a-z0-9-]+/[a-z0-9._-]+$ ]] || { echo "Invalid image (lowercase only): $image" >&2; exit 1; }
[[ $EUID -eq 0 ]] || { echo "Please run with sudo" >&2; exit 1; }

src=$(cd "$(dirname "$0")/.." && pwd)
dir=/opt/homeserver-metrics

# Owned by root because the timer runs the script as root.
install -d -m 755 "$dir"
install -m 644 "$src/compose.yaml" "$dir/compose.yaml"
install -m 755 "$src/deploy/update.sh" "$dir/update.sh"
echo "IMAGE=$image" >"$dir/deploy.conf"

if [[ ! -f $dir/.env ]]; then
  (umask 077 && printf 'POSTGRES_PASSWORD=%s\nINGEST_TOKEN=%s\n' \
    "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" >"$dir/.env")
  echo "Generated new credentials in $dir/.env"
fi

install -m 644 "$src"/deploy/homeserver-metrics-update.{service,timer} /etc/systemd/system/
systemctl daemon-reload

# Apply a changed compose.yaml even without a new image
if [[ -f $dir/.current ]]; then
  (cd "$dir" && docker compose up --detach --wait --wait-timeout 120)
fi

systemctl start homeserver-metrics-update.service
systemctl enable --now homeserver-metrics-update.timer
echo "Done: http://$(hostname):8000"

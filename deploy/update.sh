#!/usr/bin/env bash
# Holt das neueste Image und startet es. Scheitert der Health-Check, läuft
# danach wieder die vorige Version. Wird jede Minute vom systemd-Timer aufgerufen.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

exec 9>.lock
flock -n 9 || exit 0

# shellcheck source=/dev/null
source ./deploy.conf # setzt IMAGE

current=$(cat .current 2>/dev/null || true)
failed=$(cat .failed 2>/dev/null || true)

docker pull --quiet "$IMAGE:latest" >/dev/null
new=$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$IMAGE:latest" |
  grep -F "$IMAGE@" | head -n 1)

[[ $new != "$current" && $new != "$failed" ]] || exit 0

start() {
  export APP_IMAGE=$1
  docker compose up --detach --wait --wait-timeout 120
}

deploy() {
  export APP_IMAGE=$1
  docker compose run --rm migrate && start "$1"
}

echo "Neue Version: $new"
if deploy "$new"; then
  echo "$new" >.current
  # Für "docker compose" von Hand, damit dort dieselbe Version läuft
  sed -i '/^APP_IMAGE=/d' .env
  echo "APP_IMAGE=$new" >>.env
  rm -f .failed
  echo "Version läuft"
  if [[ -n $current ]]; then
    # Die vorige Version bleibt für den Notfall da, noch ältere werden gelöscht.
    docker images --digests --format '{{.Repository}}@{{.Digest}}' "$IMAGE" |
      grep -vxF -e "$new" -e "$current" | grep -v '<none>' |
      xargs -r docker image rm >/dev/null || true
  fi
else
  echo "$new" >.failed
  echo "Version startet nicht richtig" >&2
  if [[ -n $current ]]; then
    start "$current"
    echo "Vorige Version läuft wieder: $current" >&2
  fi
  exit 1
fi

# Homeserver Metrics

[![CI](https://github.com/robynumberone/homeserver-metrics/actions/workflows/ci.yml/badge.svg)](https://github.com/robynumberone/homeserver-metrics/actions/workflows/ci.yml)

Measures CPU, memory, temperature and disk usage of my home server (an old laptop), stores the samples in PostgreSQL and shows them in the browser. Every push to `main` is tested, built as a Docker image and then fetched by the server itself.

**Stack:** Python 3.14, FastAPI, SQLAlchemy, Alembic, PostgreSQL 18, Docker Compose, GitHub Actions, systemd. The frontend uses no framework and needs no build step.

## Architecture

```mermaid
flowchart LR
  subgraph GitHub
    push[Push to main] --> test[Tests and linting] --> image[Build and smoke test image] --> ghcr[(GHCR)]
  end
  subgraph server [Home server]
    timer[systemd timer] -->|starts new version| api
    collector[Collector] -->|every 30 s| api[FastAPI] --> db[(PostgreSQL)]
  end
  ghcr -->|checked every minute| timer
  browser[Browser] --> api
```

| Directory | Contents |
|---|---|
| `app/` | API, database access and web interface |
| `collector/` | takes measurements on the server and sends them to the API |
| `migrations/` | database schema changes (Alembic) |
| `deploy/` | installation and automatic updates on the server |
| `tests/` | tests against a real PostgreSQL |

## Design decisions

- **The server pulls, GitHub does not push.** GitHub needs no access to my home network and the router has no open ports. The downside is that the result of a deployment shows up in the server's log, not in GitHub Actions.
- **Rollback.** If a new version does not become healthy, the update script starts the previous one again and does not retry the broken one. The database schema is not rolled back, so every migration has to work with the previous version too.
- **No lost samples.** If the API is unreachable, the collector buffers up to 24 hours in memory and delivers the samples later. Samples sent twice are ignored.
- **Visible outages.** Periods without samples appear as gaps in the charts and are not interpolated.
- **Few privileges.** The app containers run without root, without capabilities and on a read-only file system. Writing through the API requires a token. Reading requires no login, as the app is only meant for a private network.

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/samples` | store 1 to 500 samples (bearer token) |
| `GET` | `/api/latest` | latest sample |
| `GET` | `/api/history?range=24h` | history, also `7d` and `30d` |
| `GET` | `/healthz` | health and version |

The full description is available at `/docs`.

## Run locally

Requires Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env   # then fill in your own values
export COMPOSE_FILE=compose.yaml:compose.dev.yaml
docker compose build
docker compose run --rm migrate
docker compose up -d
```

The page is then available at http://localhost:8000. To run the tests:

```bash
docker compose up -d --wait test-db
uv run pytest
uv run ruff check .
```

## Install on the server

Needed once, after GitHub Actions has published the first image:

```bash
git clone https://github.com/robynumberone/homeserver-metrics.git
cd homeserver-metrics
sudo ./deploy/install.sh ghcr.io/robynumberone/homeserver-metrics
```

The script creates `/opt/homeserver-metrics`, generates credentials in a `.env` file there and starts the update timer. Only the image is updated automatically. After changes to `compose.yaml` or `deploy/`, run `install.sh` again.

```bash
journalctl -u homeserver-metrics-update -n 30     # recent updates
sudo rm /opt/homeserver-metrics/.failed           # retry a version that failed
```

Back up the database:

```bash
cd /opt/homeserver-metrics
sudo docker compose exec -T db pg_dump -U metrics metrics | gzip > ~/metrics.sql.gz
```

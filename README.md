# Homeserver Metrics

Misst CPU, Arbeitsspeicher, Temperatur und Speicherplatz meines Homeservers (ein alter Laptop), speichert die Werte in PostgreSQL und zeigt sie im Browser an. Jeder Push auf `main` wird getestet, als Docker-Image gebaut und vom Server selbst geholt.

**Technik:** Python 3.14, FastAPI, SQLAlchemy, Alembic, PostgreSQL 18, Docker Compose, GitHub Actions, systemd. Das Frontend kommt ohne Framework und ohne Build-Schritt aus.

## Aufbau

```mermaid
flowchart LR
  subgraph GitHub
    push[Push auf main] --> test[Tests und Linting] --> image[Image bauen und prüfen] --> ghcr[(GHCR)]
  end
  subgraph Homeserver
    timer[systemd-Timer] -->|startet neue Version| api
    collector[Collector] -->|alle 30 s| api[FastAPI] --> db[(PostgreSQL)]
  end
  ghcr -->|jede Minute prüfen| timer
  browser[Browser] --> api
```

| Ordner | Inhalt |
|---|---|
| `app/` | API, Datenbankzugriff und Weboberfläche |
| `collector/` | misst am Server und schickt die Werte an die API |
| `migrations/` | Änderungen am Datenbankschema (Alembic) |
| `deploy/` | Installation und automatisches Update am Server |
| `tests/` | Tests gegen eine echte PostgreSQL |

## Entscheidungen

- **Der Server holt, GitHub schiebt nicht.** So braucht GitHub keinen Zugang zum Heimnetz, und im Router ist kein Port offen. Der Nachteil: Ob ein Deployment geklappt hat, steht im Log des Servers und nicht in GitHub Actions.
- **Rollback.** Wird die neue Version nicht gesund, startet das Update-Skript wieder die vorige und versucht die fehlerhafte nicht noch einmal. Das Datenbankschema wird dabei nicht zurückgesetzt. Migrationen müssen deshalb auch mit der vorigen Version funktionieren.
- **Keine Werte verlieren.** Ist die API nicht erreichbar, puffert der Collector bis zu 24 Stunden im Speicher und reicht nach. Doppelt gesendete Werte werden ignoriert.
- **Ausfälle sichtbar machen.** Zeiten ohne Messwerte erscheinen als Lücke und werden nicht überbrückt.
- **Wenig Rechte.** Die App-Container laufen ohne root, ohne Capabilities und mit schreibgeschütztem Dateisystem. Schreiben über die API geht nur mit Token. Lesen geht ohne Login, die App ist nur für das eigene Netz gedacht.

## API

| Methode | Pfad | Zweck |
|---|---|---|
| `POST` | `/api/samples` | 1 bis 500 Messwerte speichern (Bearer-Token) |
| `GET` | `/api/latest` | letzter Messwert |
| `GET` | `/api/history?range=24h` | Verlauf, auch `7d` und `30d` |
| `GET` | `/healthz` | Zustand und Version |

Die vollständige Beschreibung liegt unter `/docs`.

## Lokal starten

Voraussetzung sind Docker und [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env   # danach eigene Werte eintragen
export COMPOSE_FILE=compose.yaml:compose.dev.yaml
docker compose build
docker compose run --rm migrate
docker compose up -d
```

Die Seite läuft dann unter http://localhost:8000. Tests:

```bash
docker compose up -d --wait test-db
uv run pytest
uv run ruff check .
```

## Am Server installieren

Einmalig, nachdem GitHub Actions das erste Image veröffentlicht hat und das Paket auf öffentlich steht:

```bash
git clone https://github.com/robynumberone/homeserver-metrics.git
cd homeserver-metrics
sudo ./deploy/install.sh ghcr.io/robynumberone/homeserver-metrics
```

Das Skript legt `/opt/homeserver-metrics` an, erzeugt dort Zugangsdaten in einer `.env` und startet den Update-Timer. Automatisch aktualisiert wird nur das Image. Nach Änderungen an `compose.yaml` oder `deploy/` muss `install.sh` noch einmal laufen.

```bash
journalctl -u homeserver-metrics-update -n 30     # letzte Updates
sudo rm /opt/homeserver-metrics/.failed           # fehlgeschlagene Version noch einmal versuchen
```

Datenbank sichern:

```bash
cd /opt/homeserver-metrics
sudo docker compose exec -T db pg_dump -U metrics metrics | gzip > ~/metrics.sql.gz
```

"""Misst alle paar Sekunden und schickt die Werte an die API.

Ist die API nicht erreichbar, bleiben die Werte im Speicher und werden nachgereicht.
"""

import logging
import signal
import threading
from collections import deque
from datetime import UTC, datetime

import httpx
import psutil
from pydantic import Field
from pydantic_settings import BaseSettings

log = logging.getLogger("collector")

BUFFER_SIZE = 2880  # 24 Stunden bei einer Messung alle 30 Sekunden
BATCH_SIZE = 500  # Obergrenze der API
CPU_SENSORS = ("k10temp", "coretemp", "cpu_thermal", "acpitz")


class Settings(BaseSettings):
    api_url: str = "http://api:8000"
    ingest_token: str
    interval_seconds: float = Field(default=30, ge=1)


def cpu_temperature() -> float | None:
    read = getattr(psutil, "sensors_temperatures", None)  # gibt es nur unter Linux
    sensors = read() if read else {}
    for name in CPU_SENSORS:
        if sensors.get(name):
            return sensors[name][0].current
    return None


def measure() -> dict:
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    return {
        "ts": datetime.now(UTC).isoformat(),
        # Durchschnitt seit dem letzten Aufruf
        "cpu_percent": psutil.cpu_percent(),
        "mem_used": memory.total - memory.available,
        "mem_total": memory.total,
        "disk_used": disk.used,
        "disk_total": disk.total,
        "temp_c": cpu_temperature(),
        "boot_time": datetime.fromtimestamp(psutil.boot_time(), UTC).isoformat(),
    }


def flush(client: httpx.Client, buffer: deque[dict]) -> None:
    """Schickt den Puffer in Blöcken. Entfernt wird nur, was die API angenommen hat."""
    while buffer:
        batch = [buffer[i] for i in range(min(BATCH_SIZE, len(buffer)))]
        client.post("/api/samples", json=batch).raise_for_status()
        for _ in batch:
            buffer.popleft()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())

    buffer: deque[dict] = deque(maxlen=BUFFER_SIZE)
    headers = {"Authorization": f"Bearer {settings.ingest_token}"}
    psutil.cpu_percent()  # der erste Aufruf liefert immer 0
    log.info("Messe alle %g Sekunden", settings.interval_seconds)

    with httpx.Client(base_url=settings.api_url, headers=headers, timeout=10) as client:
        while not stop.wait(settings.interval_seconds):
            buffer.append(measure())
            try:
                flush(client, buffer)
            except httpx.HTTPError as exc:
                log.warning("Senden fehlgeschlagen, %d Werte im Puffer: %s", len(buffer), exc)


if __name__ == "__main__":
    main()

from datetime import UTC, datetime


def sample(ts: datetime | None = None, **changes) -> dict:
    ts = ts or datetime.now(UTC)
    return {
        "ts": ts.isoformat(),
        "cpu_percent": 20.0,
        "mem_used": 4 * 2**30,
        "mem_total": 16 * 2**30,
        "disk_used": 50 * 2**30,
        "disk_total": 500 * 2**30,
        "temp_c": 50.0,
        "boot_time": "2026-01-01T00:00:00+00:00",
        **changes,
    }

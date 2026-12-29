from collections import deque
from types import SimpleNamespace

import httpx
import psutil
import pytest

from app.schemas import SampleIn
from collector import main as collector


def client(handler):
    return httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler))


def test_measurement_fits_api():
    SampleIn(**collector.measure())


def test_flush_sends_in_batches():
    sizes = []

    def handler(request):
        sizes.append(request.content.count(b'"n"'))
        return httpx.Response(201)

    buffer = deque({"n": i} for i in range(1100))
    collector.flush(client(handler), buffer)
    assert sizes == [500, 500, 100]
    assert not buffer


def test_flush_keeps_values_when_api_is_down():
    buffer = deque([{"n": 1}, {"n": 2}])
    with pytest.raises(httpx.HTTPError):
        collector.flush(client(lambda _: httpx.Response(503)), buffer)
    assert len(buffer) == 2


@pytest.mark.parametrize(
    ("sensors", "expected"),
    [
        ({"acpitz": [43.0], "k10temp": [56.5]}, 56.5),
        ({"acpitz": [43.0]}, 43.0),
        ({"nvme": [36.0]}, None),
        ({}, None),
    ],
)
def test_cpu_sensor_choice(monkeypatch, sensors, expected):
    readings = {k: [SimpleNamespace(current=t) for t in v] for k, v in sensors.items()}
    monkeypatch.setattr(psutil, "sensors_temperatures", lambda: readings, raising=False)
    assert collector.cpu_temperature() == expected

import socket
import tempfile
import threading

import pytest

from app.config import get_settings
from deploy.softbox import Server, Softbox

# Stands in for the real command and keeps the values in files. This monitor counts to 50.
FAKE_DDCUTIL = """#!/bin/sh
[ -e "$DIR/broken" ] && { echo "Display not found" >&2; exit 1; }
case "$1 $2" in
  "getvcp 10") echo "VCP 10 C $(cat "$DIR/level") 50" ;;
  "setvcp 10") echo "$3" >"$DIR/level" ;;
  "getvcp D6") echo "VCP D6 SNC x0$(cat "$DIR/power")" ;;
  "setvcp D6") echo "$3" >"$DIR/power" ;;
esac
"""


@pytest.fixture
def monitor(tmp_path, monkeypatch):
    command = tmp_path / "ddcutil"
    command.write_text(FAKE_DDCUTIL)
    command.chmod(0o755)
    (tmp_path / "level").write_text("25")
    (tmp_path / "power").write_text("1")
    monkeypatch.setenv("DIR", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    return tmp_path


@pytest.fixture
def service(monitor, monkeypatch):
    # tmp_path is too long for a Unix socket on macOS
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as folder,
        socket.socket(socket.AF_UNIX) as listener,
    ):
        path = f"{folder}/softbox.sock"
        listener.bind(path)
        listener.listen()
        server = Server(listener, Softbox(wake_seconds=0))
        threading.Thread(target=server.serve_forever, args=(0.01,)).start()
        monkeypatch.setattr(get_settings(), "softbox_socket", path)
        yield monitor
        server.shutdown()


def test_reports_state(client, service):
    assert client.get("/api/softbox").json() == {"on": True, "brightness": 50}


def test_dims_in_percent_of_the_maximum(client, service):
    response = client.put("/api/softbox", json={"brightness": 20})
    assert response.json() == {"on": True, "brightness": 20}
    assert (service / "level").read_text().strip() == "10"


def test_lowest_brightness_is_not_zero(client, service):
    client.put("/api/softbox", json={"brightness": 1})
    assert (service / "level").read_text().strip() == "1"


def test_switches_the_power_mode(client, service):
    client.get("/api/softbox")
    assert client.put("/api/softbox", json={"on": False}).json() == {"on": False, "brightness": 50}
    assert (service / "power").read_text().strip() == "4"
    assert client.put("/api/softbox", json={"on": True}).json() == {"on": True, "brightness": 50}
    assert (service / "power").read_text().strip() == "1"


def test_start_keeps_the_softbox_off(client, service):
    (service / "power").write_text("4")
    assert client.get("/api/softbox").json() == {"on": False, "brightness": None}
    assert (service / "power").read_text() == "4"
    assert client.put("/api/softbox", json={"on": True}).json() == {"on": True, "brightness": 50}


def test_switches_on_and_dims_at_once(client, service):
    (service / "power").write_text("4")
    response = client.put("/api/softbox", json={"on": True, "brightness": 20})
    assert response.json() == {"on": True, "brightness": 20}
    assert (service / "level").read_text().strip() == "10"


def test_switches_even_if_the_state_seems_right(client, service):
    client.get("/api/softbox")
    (service / "power").write_text("4")  # the monitor's own button
    client.put("/api/softbox", json={"on": True})
    assert (service / "power").read_text().strip() == "1"


def test_cannot_dim_while_off(client, service):
    client.put("/api/softbox", json={"on": False})
    assert client.put("/api/softbox", json={"brightness": 20}).status_code == 502
    assert (service / "level").read_text() == "25"


def test_monitor_does_not_answer(client, service):
    (service / "broken").touch()
    assert client.get("/api/softbox").json() == {"on": False, "brightness": None}
    assert client.put("/api/softbox", json={"on": True}).status_code == 502
    (service / "broken").unlink()
    assert client.put("/api/softbox", json={"on": True}).json() == {"on": True, "brightness": 50}


@pytest.mark.parametrize("body", [{}, {"brightness": 101}, {"brightness": 0}, {"on": "maybe"}])
def test_rejects_bad_values(client, body):
    assert client.put("/api/softbox", json=body).status_code == 422


def test_not_installed(client):
    assert client.get("/api/softbox").status_code == 503
    assert client.put("/api/softbox", json={"on": True}).status_code == 503
    assert client.get("/healthz").is_success

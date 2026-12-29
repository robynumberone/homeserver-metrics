"""Switches and dims the softbox, an old monitor connected to the server via HDMI.

Runs directly on the server, not in a container, because it needs access to the graphics
hardware. The API talks to it through a Unix socket that systemd opens. Only the standard
library and the `ddcutil` command are used, so nothing has to be installed with pip.

Everything goes through DDC/CI, the control channel of the HDMI cable. On and off use the
monitor's power mode. Blanking the console instead does not work here, because the video output
stays on. Brightness is the same setting as in the monitor's own menu.
"""

import json
import logging
import os
import socket
import socketserver
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler

log = logging.getLogger("softbox")

# DDC/CI feature codes and values
BRIGHTNESS = "10"
POWER = "D6"
POWER_ON, POWER_OFF = "1", "4"
RETRY_SECONDS = 60
WAKE_SECONDS = 3  # the monitor may ignore commands right after waking up


class SoftboxError(Exception):
    pass


def ddcutil(*args: str) -> str:
    try:
        result = subprocess.run(["ddcutil", *args], capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SoftboxError(f"ddcutil failed: {exc}") from exc
    if result.returncode:
        reason = (result.stderr or result.stdout).strip()
        raise SoftboxError(f"ddcutil failed: {reason or result.returncode}")
    return result.stdout


class Softbox:
    def __init__(self, wake_seconds: float = WAKE_SECONDS) -> None:
        self._wake_seconds = wake_seconds
        self._lock = threading.Lock()
        self._on: bool | None = None  # None if unknown
        self._brightness: int | None = None  # percent, None if unknown
        self._maximum = 100
        self._retry_at = 0.0

    def state(self) -> dict:
        with self._lock:
            return self._state()

    def change(self, on: bool | None, brightness: int | None) -> dict:
        with self._lock:
            if on is not None:
                self._switch(on)
            if brightness is not None:
                if self._on is None:
                    self._read_power()
                if not self._on:
                    raise SoftboxError("The softbox is off")
                if self._brightness is None:
                    self._read_brightness()  # also learns the maximum
                ddcutil("setvcp", BRIGHTNESS, str(max(1, round(brightness * self._maximum / 100))))
                self._brightness = brightness
            return self._state()

    def _state(self) -> dict:
        # The monitor answers slowly, so only ask for what is not known yet.
        unknown = self._on is None or (self._on and self._brightness is None)
        if unknown and time.monotonic() >= self._retry_at:
            try:
                if self._on is None:
                    self._read_power()
                if self._on and self._brightness is None:
                    self._read_brightness()
            except SoftboxError as exc:
                log.warning("State unknown: %s", exc)
                self._retry_at = time.monotonic() + RETRY_SECONDS
        # A monitor that does not answer counts as off, so the page still offers to switch it on.
        return {"on": bool(self._on), "brightness": self._brightness}

    def _switch(self, on: bool) -> None:
        # Always sent, because the monitor's own button may have changed the state. Not
        # verified, because a monitor that just went to standby may not answer.
        ddcutil("setvcp", POWER, POWER_ON if on else POWER_OFF, "--noverify")
        if on and not self._on:
            time.sleep(self._wake_seconds)
            self._retry_at = 0.0
        self._on = on

    def _read_power(self) -> None:
        # Example: "VCP D6 SNC x01"
        output = ddcutil("getvcp", POWER, "--terse")
        for line in output.splitlines():
            match line.split():
                case ["VCP", "D6", "SNC", value]:
                    self._on = int(value.removeprefix("x"), 16) == int(POWER_ON)
                    return
        raise SoftboxError(f"unexpected output: {output.strip()}")

    def _read_brightness(self) -> None:
        # Example: "VCP 10 C 50 100" (current value and maximum)
        output = ddcutil("getvcp", BRIGHTNESS, "--terse")
        for line in output.splitlines():
            match line.split():
                case ["VCP", "10", "C", current, maximum] if int(maximum) > 0:
                    self._maximum = int(maximum)
                    self._brightness = round(100 * int(current) / self._maximum)
                    return
        raise SoftboxError(f"unexpected output: {output.strip()}")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._answer(self.server.softbox.state)

    def do_PUT(self) -> None:
        # The API has already validated the values.
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self._answer(
            lambda: self.server.softbox.change(body.get("on"), body.get("brightness")),
        )

    def _answer(self, action) -> None:
        try:
            status, content = 200, action()
        except SoftboxError as exc:
            log.warning("%s", exc)
            status, content = 502, {"detail": str(exc)}
        data = json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def address_string(self) -> str:
        return "socket"  # Unix sockets have no client address

    def log_request(self, *_) -> None:
        pass


class Server(socketserver.ThreadingMixIn, socketserver.BaseServer):
    """Serves an already listening Unix socket."""

    daemon_threads = True

    def __init__(self, listener: socket.socket, softbox: Softbox) -> None:
        super().__init__(listener.getsockname(), Handler)
        self.socket = listener
        self.softbox = softbox

    def fileno(self) -> int:
        return self.socket.fileno()

    def get_request(self):
        return self.socket.accept()

    def shutdown_request(self, request) -> None:
        request.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if os.environ.get("LISTEN_FDS") != "1":
        raise SystemExit("Start this through homeserver-softbox.socket")
    listener = socket.socket(fileno=3)  # the first socket passed by systemd
    Server(listener, Softbox()).serve_forever()


if __name__ == "__main__":
    main()

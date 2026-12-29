"""Client for the softbox service on the server, see deploy/softbox.py."""

import httpx

from app.schemas import SoftboxChange, SoftboxState


class NotAvailable(Exception):
    """The service is not installed or not running."""


class Failed(Exception):
    """The service is running, but the monitor did not react."""


def _request(socket: str, method: str, body: dict | None = None) -> SoftboxState:
    transport = httpx.HTTPTransport(uds=socket)
    try:
        # The monitor answers slowly, a change can take a few seconds.
        with httpx.Client(transport=transport, base_url="http://softbox", timeout=40) as client:
            response = client.request(method, "/", json=body)
    except httpx.TransportError as exc:
        raise NotAvailable from exc
    if not response.is_success:
        raise Failed
    return SoftboxState.model_validate_json(response.content)


def state(socket: str) -> SoftboxState:
    return _request(socket, "GET")


def change(socket: str, wanted: SoftboxChange) -> SoftboxState:
    return _request(socket, "PUT", wanted.model_dump(exclude_none=True))

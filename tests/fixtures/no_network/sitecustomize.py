"""Loaded through PYTHONPATH by the CLI subprocess in tests: every network access fails at once."""

import socket


def _refuse(*args: object, **kwargs: object) -> None:
    raise OSError("network access is blocked in tests")


socket.socket.connect = _refuse  # type: ignore[method-assign]
socket.socket.connect_ex = _refuse  # type: ignore[method-assign]
socket.create_connection = _refuse  # type: ignore[assignment]
socket.getaddrinfo = _refuse  # type: ignore[assignment]

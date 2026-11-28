"""The app's own check whether its port is free (guppi/web/main.py).

Lived in (E64): after stopping the app, a restart said "Port 8799 is taken by
another program" for about a minute although nothing listened — the old
connections sat in TIME_WAIT, and the probe bound without SO_REUSEADDR, which
uvicorn itself sets. The check was stricter than the server it guards.
"""

from __future__ import annotations

import socket

from guppi.web.main import _port_free


def _port_in_time_wait() -> int:
    """A port nobody listens on any more, with a connection the server closed first."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    client = socket.create_connection(("127.0.0.1", port))
    served, _ = listener.accept()
    served.close()  # the server side closes first: its end goes to TIME_WAIT
    listener.close()
    client.close()
    return port


def test_a_port_left_in_time_wait_is_free_for_a_new_server():
    assert _port_free(_port_in_time_wait())


def test_a_port_someone_listens_on_is_taken():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    try:
        assert not _port_free(listener.getsockname()[1])
    finally:
        listener.close()

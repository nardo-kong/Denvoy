from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from .conftest import login, make_tenant


def test_realtime_requires_session(app):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    with pytest.raises((WebSocketDisconnect, Exception)):
        with c.websocket_connect("/api/v1/realtime?tenant_id=00000000-0000-0000-0000-000000000000"):
            pass


def test_realtime_ready_and_ping(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-ws", "admin@hotel-ws.test", "Hotel WS")
    with admin.websocket_connect(f"/api/v1/realtime?tenant_id={tenant_id}") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["data"]["principal_id"]
        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"


def test_realtime_rejects_foreign_tenant(app):
    admin, tenant_id, _ = make_tenant(app, "hotel-ws2", "admin@hotel-ws2.test", "Hotel WS2")
    with pytest.raises(Exception):
        with admin.websocket_connect("/api/v1/realtime?tenant_id=does-not-exist"):
            pass

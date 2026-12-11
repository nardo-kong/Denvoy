"""End-to-end smoke test against a running API. Usage: python -m scripts.smoke http://127.0.0.1:8000"""
from __future__ import annotations

import os
import sys
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PASSWORD = os.environ.get("SEED_PASSWORD", "")
if not PASSWORD:
    raise SystemExit("SEED_PASSWORD must be set (demo account password)")


def client_for(email: str, password: str) -> httpx.Client:
    c = httpx.Client(base_url=BASE, timeout=10)
    r = c.post("/api/v1/auth/login", json={"email": email, "password": password, "device_label": "smoke"})
    r.raise_for_status()
    c.headers["x-csrf-token"] = c.cookies["dv_csrf"]
    return c


def main() -> None:
    bride = client_for("bride@example.test", PASSWORD)
    me = bride.get("/api/v1/me").json()
    hotel = next(t for t in me["tenants"] if t["slug"] == "wm-hotel")
    tenant_id = hotel["id"]
    print("me:", me["display_name"], "tenant:", tenant_id)

    convs = bride.get(f"/api/v1/tenants/{tenant_id}/conversations").json()
    conv = next(c for c in convs["items"] if c["title"] == "Our Wedding")
    detail = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}").json()["conversation"]
    print("conversation:", conv["id"], "unread:", conv["unread_count"], "members:", len(detail["members"]))

    r = bride.post(
        f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "content": {"type": "text", "version": 1, "text": "@Elli When is our tasting?"},
            "mentions": [{"principal_id": m["principal_id"]} for m in detail["members"] if m["display_name"] == "Elli"],
        },
    )
    print("send:", r.status_code, r.text[:400])
    assert r.status_code == 201, r.text

    history = bride.get(f"/api/v1/tenants/{tenant_id}/conversations/{conv['id']}/messages").json()
    print("history items:", len(history["items"]), "high_water:", history["high_water_seq"])

    agents = bride.get(f"/api/v1/tenants/{tenant_id}/agents").json()
    print("agents:", [a["display_name"] for a in agents["items"]])


if __name__ == "__main__":
    main()

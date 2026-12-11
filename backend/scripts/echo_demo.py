"""Exercise the Echo connector in the seeded demo group."""
from __future__ import annotations

import os
import sys
import time
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PASSWORD = os.environ.get("SEED_PASSWORD", "")
if not PASSWORD:
    raise SystemExit("SEED_PASSWORD must be set (demo account password)")


def main() -> None:
    c = httpx.Client(base_url=BASE, timeout=10)
    r = c.post("/api/v1/auth/login", json={"email": "bride@example.test", "password": PASSWORD})
    r.raise_for_status()
    c.headers["x-csrf-token"] = c.cookies["dv_csrf"]
    me = c.get("/api/v1/me").json()
    tenant = next(t for t in me["tenants"] if t["slug"] == "wm-hotel")
    convs = c.get(f"/api/v1/tenants/{tenant['id']}/conversations").json()["items"]
    conv = next(x for x in convs if x["title"] == "Our Wedding")
    detail = c.get(f"/api/v1/tenants/{tenant['id']}/conversations/{conv['id']}").json()["conversation"]
    echo = next(m for m in detail["members"] if m["display_name"] == "Echo Agent")
    r = c.post(
        f"/api/v1/tenants/{tenant['id']}/conversations/{conv['id']}/messages",
        json={
            "client_message_id": str(uuid.uuid4()),
            "content": {"type": "text", "version": 1, "text": "@Echo Agent please confirm"},
            "mentions": [{"principal_id": echo["principal_id"]}],
        },
    )
    print("sent", r.status_code, r.json()["message"]["seq"])
    for _ in range(20):
        time.sleep(1)
        items = c.get(f"/api/v1/tenants/{tenant['id']}/conversations/{conv['id']}/messages").json()["items"]
        agents = [m for m in items if m["sender"]["kind"] == "agent"]
        if agents:
            print("agent reply:", agents[-1]["sender"]["display_name"], "|", agents[-1]["content"]["text"][:80])
            return
    print("no agent reply observed within 20s")


if __name__ == "__main__":
    main()

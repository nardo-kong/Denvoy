"""Minimal Agent Messenger client used by connectors.

No SDK is required to integrate: this file only wraps documented HTTP calls.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class MessengerClient:
    base_url: str
    token: str  # "<key_id>.<secret>"
    timeout: float = 15.0

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def me(self) -> dict[str, Any]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as c:
            r = c.get("/api/v1/agent/me", headers=self._headers())
            r.raise_for_status()
            return r.json()

    def conversations(self, context_ref: str | None = None) -> list[dict[str, Any]]:
        params = {"context_ref": context_ref} if context_ref else None
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as c:
            r = c.get("/api/v1/agent/conversations", headers=self._headers(), params=params)
            r.raise_for_status()
            return r.json()["items"]

    def messages(self, conversation_id: str, after_seq: int | None = None) -> list[dict[str, Any]]:
        params = {"after_seq": after_seq} if after_seq else None
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as c:
            r = c.get(
                f"/api/v1/agent/conversations/{conversation_id}/messages",
                headers=self._headers(),
                params=params,
            )
            r.raise_for_status()
            return r.json()["items"]

    def send(self, conversation_id: str, text: str, idempotency_key: str, reply_to: str | None = None) -> dict[str, Any]:
        body = {
            "idempotency_key": idempotency_key,
            "content": {"type": "text", "version": 1, "text": text},
        }
        if reply_to:
            body["reply_to_message_id"] = reply_to
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as c:
            r = c.post(
                f"/api/v1/agent/conversations/{conversation_id}/messages",
                headers=self._headers(),
                json=body,
            )
            r.raise_for_status()
            return r.json()

    def identity_link(self, principal_id: str) -> dict[str, Any] | None:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as c:
            r = c.get(f"/api/v1/agent/identity-links/{principal_id}", headers=self._headers())
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.json()


def verify_signature(secret: str, headers: dict[str, str], raw_body: bytes, tolerance_seconds: int = 300) -> bool:
    """HMAC-SHA256(secret, timestamp + '.' + event_id + '.' || raw_body), constant time."""
    event_id = headers.get("x-messenger-event-id") or headers.get("X-Messenger-Event-Id")
    timestamp = headers.get("x-messenger-timestamp") or headers.get("X-Messenger-Timestamp")
    signature = headers.get("x-messenger-signature") or headers.get("X-Messenger-Signature")
    if not event_id or not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - ts) > tolerance_seconds:
        return False
    expected = hmac.new(
        secret.encode("utf-8"), f"{timestamp}.{event_id}.".encode("utf-8") + raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, f"sha256={expected}")


def parse_event(raw_body: bytes) -> dict[str, Any]:
    return json.loads(raw_body.decode("utf-8"))

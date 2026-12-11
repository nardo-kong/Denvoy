import type { RealtimeEvent, Status } from "./types";

type Handlers = {
  onEvent: (event: RealtimeEvent) => void;
  onStatus: (status: Status) => void;
};

export class Realtime {
  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private heartbeat: number | null = null;
  private attempts = 0;
  private tenantId = "";
  private handlers: Handlers | null = null;
  private stopped = true;

  connect(tenantId: string, handlers: Handlers) {
    this.tenantId = tenantId;
    this.handlers = handlers;
    this.stopped = false;
    this.open();
    window.addEventListener("online", this.wake);
    document.addEventListener("visibilitychange", this.wake);
  }

  private wake = () => {
    if (!this.stopped && (!this.ws || this.ws.readyState > WebSocket.OPEN)) {
      this.attempts = 0;
      this.open();
    }
  };

  private open() {
    if (this.stopped || !this.tenantId) return;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) return;
    this.handlers?.onStatus("connecting");
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/api/v1/realtime?tenant_id=${encodeURIComponent(this.tenantId)}`);
    this.ws = ws;

    ws.onopen = () => {
      this.attempts = 0;
      this.handlers?.onStatus("online");
      ws.send(JSON.stringify({ type: "resync" }));
      this.startHeartbeat();
    };
    ws.onmessage = (raw) => {
      let event: RealtimeEvent;
      try {
        event = JSON.parse(raw.data);
      } catch {
        return;
      }
      if (event.type === "ping") {
        ws.send(JSON.stringify({ type: "ping" }));
        return;
      }
      if (event.type === "pong") return;
      this.handlers?.onEvent(event);
    };
    ws.onclose = (ev) => {
      this.stopHeartbeat();
      this.handlers?.onStatus("offline");
      this.ws = null;
      if (this.stopped) return;
      if (ev.code === 4401 || ev.code === 4403) {
        window.dispatchEvent(new Event("dv-unauthorized"));
        return;
      }
      this.scheduleReconnect();
    };
    ws.onerror = () => ws.close();
  }

  private scheduleReconnect() {
    if (this.reconnectTimer || this.stopped) return;
    const base = Math.min(30000, 1000 * 2 ** Math.min(this.attempts, 5));
    const delay = base * (0.5 + Math.random() * 0.5);
    this.attempts += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.open();
    }, delay);
  }

  private startHeartbeat() {
    this.stopHeartbeat();
    this.heartbeat = window.setInterval(() => {
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "ping" }));
    }, 25000);
  }

  private stopHeartbeat() {
    if (this.heartbeat) window.clearInterval(this.heartbeat);
    this.heartbeat = null;
  }

  resync() {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "resync" }));
  }

  close() {
    this.stopped = true;
    this.stopHeartbeat();
    if (this.reconnectTimer) window.clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    this.ws?.close();
    this.ws = null;
    window.removeEventListener("online", this.wake);
    document.removeEventListener("visibilitychange", this.wake);
  }
}

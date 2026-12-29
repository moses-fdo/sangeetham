import type { SessionSnapshot, WsRole } from "./types";

export type WsStatus = "connecting" | "open" | "closed" | "auth_error";

export interface SangeethamSocketOptions {
  role: WsRole;
  code?: string;
  onSnapshot: (snapshot: SessionSnapshot) => void;
  onStatus?: (status: WsStatus) => void;
  onError?: (detail: string) => void;
}

export class SangeethamSocket {
  private ws: WebSocket | null = null;
  private disposed = false;
  private retryDelayMs = 400;
  private retryTimer: number | null = null;
  private readonly opts: SangeethamSocketOptions;

  constructor(opts: SangeethamSocketOptions) {
    this.opts = opts;
    this.connect();
  }

  private buildUrl(): string {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({ role: this.opts.role });
    if (this.opts.code) params.set("code", this.opts.code.trim().toUpperCase());
    return `${proto}//${window.location.host}/ws?${params.toString()}`;
  }

  private connect(): void {
    if (this.disposed) return;
    this.opts.onStatus?.("connecting");
    const ws = new WebSocket(this.buildUrl());
    this.ws = ws;

    ws.onopen = () => {
      if (this.disposed) return;
      this.retryDelayMs = 400;
      this.opts.onStatus?.("open");
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(String(event.data));
        if (msg?.type === "state_snapshot") {
          this.opts.onSnapshot(msg as SessionSnapshot);
        } else if (msg?.type === "error" || (msg?.type === "ack" && msg.ok === false)) {
          this.opts.onError?.(String(msg.error || msg.detail || "command_failed"));
        }
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = (event) => {
      if (this.disposed) return;
      if (event.code === 4001 || event.code === 4008) {
        this.opts.onStatus?.("auth_error");
        return;
      }
      this.opts.onStatus?.("closed");
      this.scheduleReconnect();
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  private scheduleReconnect(): void {
    if (this.disposed || this.retryTimer !== null) return;
    const delay = this.retryDelayMs;
    this.retryDelayMs = Math.min(8000, Math.round(this.retryDelayMs * 1.7));
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, delay);
  }

  sendCommand(command: string, payload: Record<string, unknown> = {}): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify({ command, payload }));
    return true;
  }

  close(): void {
    this.disposed = true;
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
    this.ws?.close();
    this.ws = null;
  }
}

import type { PairingInfo, SessionSnapshot } from "./types";

export interface SongSummary {
  id: string;
  title: string;
  language: string;
  default_arrangement: string[];
}

export interface BackgroundItem {
  id: string;
  kind: "video" | "photo";
  filename: string;
  url: string;
  width?: number;
  height?: number;
  format?: string;
}

export async function fetchSongs(query = "", signal?: AbortSignal): Promise<SongSummary[]> {
  const qs = query ? `?q=${encodeURIComponent(query)}` : "";
  const res = await fetch(`/api/v1/songs${qs}`, { signal });
  if (!res.ok) throw new Error(`Failed to load songs (${res.status})`);
  const data = await res.json();
  return Array.isArray(data) ? data : (data.items ?? []);
}

export async function fetchState(): Promise<SessionSnapshot> {
  const res = await fetch("/api/v1/state");
  if (!res.ok) throw new Error(`Failed to load state (${res.status})`);
  return res.json();
}

export async function fetchBackgrounds(): Promise<BackgroundItem[]> {
  const res = await fetch("/api/v1/backgrounds");
  if (!res.ok) throw new Error(`Failed to load backgrounds (${res.status})`);
  const data = await res.json();
  return Array.isArray(data) ? data : (data.items ?? []);
}

export async function rotatePairingCode(): Promise<PairingInfo> {
  const res = await fetch("/api/v1/pairing/rotate", { method: "POST" });
  if (!res.ok) throw new Error(`Failed to rotate pairing code (${res.status})`);
  const data = await res.json();
  return data.pairing ?? data;
}

export function announceLive(message: string): void {
  const el = document.getElementById("live-region");
  if (!el) return;
  el.textContent = "";
  window.requestAnimationFrame(() => {
    el.textContent = message;
  });
}

export function contrastRatio(hexA: string, hexB: string): number {
  const isValidHex = (h: string) => /^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(h.trim());
  if (!isValidHex(hexA) || !isValidHex(hexB)) return 1;
  const lum = (hex: string) => {
    const clean = hex.trim().replace("#", "");
    const num = parseInt(clean.length === 3 ? clean.replace(/(.)/g, "$1$1") : clean, 16);
    const [r, g, b] = [(num >> 16) & 255, (num >> 8) & 255, num & 255].map((v) => {
      const c = v / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const l1 = lum(hexA);
  const l2 = lum(hexB);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

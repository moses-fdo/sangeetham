import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  announceLive,
  BackgroundItem,
  contrastRatio,
  fetchBackgrounds,
  fetchSongs,
  fetchState,
  rotatePairingCode,
  SongSummary,
} from "./api";
import { extractLineText, type DisplayState, type SessionSnapshot, type ViewName } from "./types";
import { SangeethamSocket, type WsStatus } from "./ws";

function detectView(): ViewName {
  const path = window.location.pathname.toLowerCase();
  if (path.startsWith("/display")) return "display";
  if (path.startsWith("/remote")) return "remote";
  if (path.startsWith("/pairing")) return "pairing";
  return "operator";
}

function getInitialCode(): string {
  const params = new URLSearchParams(window.location.search);
  return (params.get("code") || window.localStorage.getItem("sangeetham_remote_code") || "").toUpperCase();
}

function currentSlideLines(snapshot: SessionSnapshot | null): string[] {
  if (!snapshot) return [];
  if (snapshot.mode === "bible" && snapshot.active_bible) {
    const out = [snapshot.active_bible.text];
    if (snapshot.active_bible.companion_text) out.push(snapshot.active_bible.companion_text);
    return out;
  }
  const song = snapshot.active_song;
  if (!song || !song.lines?.length) return [];
  const start = Math.max(0, song.line_index);
  const count = snapshot.lines_per_slide === 2 ? 2 : 4;
  return song.lines.slice(start, start + count).map(extractLineText).filter(Boolean);
}

function DisplayStage({
  snapshot,
  textColorOverride,
  compact = false,
}: {
  snapshot: SessionSnapshot | null;
  textColorOverride: string;
  compact?: boolean;
}) {
  const state: DisplayState = snapshot?.display_state ?? "active";
  const bg = snapshot?.display_bg || "#000000";
  const isMedia = bg.startsWith("/") || bg.startsWith("http");
  const isVideo = /\.(mp4|webm|mov)(\?|$)/i.test(bg);
  const lines = currentSlideLines(snapshot);
  const dimmer = Math.max(0, Math.min(80, snapshot?.display_dimmer ?? 0)) / 100;
  const fg = textColorOverride || snapshot?.display_text_color_override || "#FFFFFF";
  const pad = compact ? 20 : `${snapshot?.display_safe_margin ?? 4}vw`;

  return (
    <div
      style={{
        position: "relative",
        width: "100%",
        height: compact ? 240 : "100dvh",
        overflow: "hidden",
        background: isMedia ? "#000000" : bg,
        color: fg,
        display: "grid",
        placeItems: "center",
        textAlign: "center",
        padding: pad,
        borderRadius: compact ? 8 : 0,
        border: compact ? "1px solid var(--border)" : "none",
      }}
    >
      {isMedia && state !== "blank" && isVideo && (
        <video
          src={bg}
          autoPlay
          loop
          muted
          playsInline
          preload="metadata"
          style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover" }}
        />
      )}
      {isMedia && state !== "blank" && !isVideo && (
        <img
          src={bg}
          alt=""
          style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover" }}
        />
      )}
      {dimmer > 0 && state !== "blank" && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            background: `rgba(0, 0, 0, ${dimmer})`,
          }}
        />
      )}
      <div style={{ position: "relative", zIndex: 1, maxWidth: "90%", lineHeight: 1.4, overflowWrap: "anywhere" }}>
        {state === "blank" ? null : state === "logo" ? (
          snapshot?.display_logo ? (
            <img
              src={snapshot.display_logo}
              alt="Church logo"
              style={{ maxWidth: compact ? 120 : 320, maxHeight: compact ? 120 : 320, objectFit: "contain" }}
            />
          ) : (
            <div style={{ fontSize: compact ? "1.6rem" : "clamp(2rem, 5vw, 4rem)", fontWeight: 700 }}>
              Sangeetham
            </div>
          )
        ) : state === "pairing" ? (
          <div>
            <div style={{ fontSize: compact ? "1rem" : "1.5rem", opacity: 0.8, marginBottom: 8 }}>
              Remote Pairing Code
            </div>
            <div style={{ fontSize: compact ? "2rem" : "clamp(3rem, 7vw, 6rem)", fontWeight: 700, letterSpacing: "0.14em" }}>
              {snapshot?.pairing?.session_code ?? "----"}
            </div>
          </div>
        ) : lines.length > 0 ? (
          <div style={{ display: "grid", gap: compact ? 6 : 14 }}>
            {snapshot?.mode === "bible" && snapshot.active_bible && (
              <div style={{ fontSize: compact ? "0.85rem" : "clamp(1rem, 1.8vw, 1.6rem)", opacity: 0.85 }}>
                {snapshot.active_bible.book_name} {snapshot.active_bible.chapter}:{snapshot.active_bible.verse}
              </div>
            )}
            {lines.map((line, idx) => (
              <div
                key={`${idx}-${line.slice(0, 12)}`}
                style={{
                  fontSize: compact ? "1.05rem" : "clamp(1.8rem, 4.2vw, 3.8rem)",
                  fontWeight: 600,
                  textShadow: "0 2px 12px rgba(0,0,0,0.7)",
                }}
              >
                {line}
              </div>
            ))}
          </div>
        ) : (
          <div style={{ fontSize: compact ? "1.2rem" : "clamp(2rem, 5vw, 4rem)", fontWeight: 700 }}>
            {snapshot?.active_song?.title || "Sangeetham"}
          </div>
        )}
      </div>
    </div>
  );
}

export default function App() {
  const [view, setView] = useState<ViewName>(detectView);
  const [snapshot, setSnapshot] = useState<SessionSnapshot | null>(null);
  const [wsStatus, setWsStatus] = useState<WsStatus>("connecting");
  const [wsError, setWsError] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [songs, setSongs] = useState<SongSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const [backgrounds, setBackgrounds] = useState<BackgroundItem[]>([]);

  const [remoteCode, setRemoteCode] = useState<string>(getInitialCode);
  const [submittedCode, setSubmittedCode] = useState<string>(getInitialCode);
  const [textColor, setTextColor] = useState("#FFFFFF");

  const socketRef = useRef<SangeethamSocket | null>(null);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onPop = () => setView(detectView());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // Initial HTTP hydration + live WebSocket sync
  useEffect(() => {
    const role = view === "display" ? "display" : view === "remote" ? "remote" : "operator";
    let active = true;

    fetchState()
      .then((snap) => {
        if (active) setSnapshot(snap);
      })
      .catch(() => {
        // WS will retry
      });

    if (role === "remote" && !submittedCode) {
      setWsStatus("closed");
      return () => {
        active = false;
      };
    }

    const socket = new SangeethamSocket({
      role,
      code: role === "remote" ? submittedCode : undefined,
      onSnapshot: (snap) => {
        setSnapshot(snap);
        setWsError(null);
      },
      onStatus: setWsStatus,
      onError: setWsError,
    });
    socketRef.current = socket;

    return () => {
      active = false;
      socket.close();
      socketRef.current = null;
    };
  }, [view, submittedCode]);

  const sendCmd = useCallback((command: string, payload: Record<string, unknown> = {}) => {
    const ok = socketRef.current?.sendCommand(command, payload) ?? false;
    if (!ok) setWsError("Not connected to server.");
    return ok;
  }, []);

  // Fetch songs for Operator search
  useEffect(() => {
    if (view !== "operator") return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      setSearchError(null);
      fetchSongs(query, controller.signal)
        .then((rows) => {
          setSongs(rows.slice(0, 50));
          setLoading(false);
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          setSearchError(err instanceof Error ? err.message : "Could not load songs.");
          setSongs([]);
          setLoading(false);
        });
    }, 180);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [view, query, retryToken]);

  // Fetch backgrounds once for Operator
  useEffect(() => {
    if (view !== "operator") return;
    fetchBackgrounds()
      .then((items) => setBackgrounds(items.slice(0, 24)))
      .catch(() => setBackgrounds([]));
  }, [view]);

  // Keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput = target?.tagName === "INPUT" || target?.tagName === "TEXTAREA" || target?.tagName === "SELECT";

      if (view === "display" && e.key === "Escape") {
        window.history.pushState({}, "", "/operator");
        setView("operator");
        return;
      }

      if (view !== "operator") return;

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchInputRef.current?.focus();
        return;
      }
      if (inInput) return;

      if (e.key === "/") {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "ArrowRight" || e.key === "ArrowDown" || e.key === "PageDown") {
        e.preventDefault();
        sendCmd("next_line");
      } else if (e.key === "ArrowLeft" || e.key === "ArrowUp" || e.key === "PageUp") {
        e.preventDefault();
        sendCmd("prev_line");
      } else if (e.key.toLowerCase() === "b") {
        e.preventDefault();
        const next = snapshot?.display_state === "blank" ? "active" : "blank";
        sendCmd("set_display_state", { state: next });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [view, sendCmd, snapshot?.display_state]);

  const navigate = (next: ViewName) => {
    window.history.pushState({}, "", `/${next}`);
    setView(next);
  };

  const ratioNum = useMemo(() => contrastRatio(textColor, "#000000"), [textColor]);
  const passesAA = ratioNum >= 4.5;

  if (view === "display") {
    return (
      <main id="main-content" style={{ cursor: "none" }}>
        <DisplayStage snapshot={snapshot} textColorOverride={textColor} />
        <p className="sr-only">Press Escape to return to Operator view.</p>
      </main>
    );
  }

  return (
    <div style={{ minHeight: "100dvh", display: "flex", flexDirection: "column" }}>
      <header
        style={{
          display: "flex",
          gap: 8,
          padding: "10px 16px",
          borderBottom: "1px solid var(--border)",
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <strong style={{ marginRight: 8 }}>Sangeetham</strong>
        <nav aria-label="Primary views" style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {(["operator", "display", "remote", "pairing"] as ViewName[]).map((tab) => (
            <button
              key={tab}
              type="button"
              aria-current={view === tab ? "page" : undefined}
              onClick={() => navigate(tab)}
              style={{ borderColor: view === tab ? "var(--accent)" : "var(--border)" }}
            >
              {tab[0].toUpperCase() + tab.slice(1)}
            </button>
          ))}
        </nav>
        <span style={{ marginLeft: "auto", fontSize: 12, color: wsStatus === "open" ? "#4ade80" : "var(--muted)" }}>
          WS: {wsStatus}
        </span>
      </header>

      {wsError && (
        <div role="alert" style={{ padding: "8px 16px", background: "#3f1d1d", color: "#fecaca", fontSize: 13 }}>
          {wsError}
        </div>
      )}

      <main id="main-content" style={{ padding: 20, flex: 1 }}>
        {view === "pairing" && (
          <section style={{ maxWidth: 520, display: "grid", gap: 12 }}>
            <h1 style={{ margin: 0 }}>Mobile Remote Pairing</h1>
            <p style={{ color: "var(--muted)", margin: 0 }}>
              Open the URL below on a phone connected to the same Wi-Fi network.
            </p>
            <div style={{ padding: 16, border: "1px solid var(--border)", borderRadius: 8, display: "grid", gap: 8 }}>
              <div style={{ fontSize: 13, color: "var(--muted)" }}>Session Code</div>
              <div style={{ fontSize: "2.2rem", fontWeight: 700, letterSpacing: "0.14em" }}>
                {snapshot?.pairing?.session_code ?? "----"}
              </div>
              <div style={{ fontSize: 14, overflowWrap: "anywhere" }}>
                {snapshot?.pairing?.remote_url || "Connect as operator to view pairing URL."}
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                onClick={async () => {
                  try {
                    const info = await rotatePairingCode();
                    setSnapshot((prev) => (prev ? { ...prev, pairing: info } : prev));
                    announceLive(`New pairing code ${info.session_code}`);
                  } catch (err) {
                    setWsError(err instanceof Error ? err.message : "Could not rotate code.");
                  }
                }}
              >
                Rotate Code
              </button>
              <button
                type="button"
                onClick={() => {
                  const url = snapshot?.pairing?.remote_url;
                  if (url) {
                    void navigator.clipboard?.writeText(url);
                    announceLive("Remote URL copied");
                  }
                }}
              >
                Copy URL
              </button>
            </div>
          </section>
        )}

        {view === "remote" && (
          <section style={{ maxWidth: 460, margin: "0 auto", display: "grid", gap: 16 }}>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const cleaned = remoteCode.trim().toUpperCase();
                window.localStorage.setItem("sangeetham_remote_code", cleaned);
                setSubmittedCode(cleaned);
              }}
              style={{ display: "flex", gap: 8 }}
            >
              <input
                type="text"
                aria-label="Pairing code"
                placeholder="4-letter code"
                value={remoteCode}
                onChange={(e) => setRemoteCode(e.target.value.toUpperCase())}
                style={{ flex: 1, letterSpacing: "0.12em", fontWeight: 700 }}
              />
              <button type="submit">Pair</button>
            </form>

            {wsStatus === "auth_error" && (
              <p role="alert" style={{ color: "#fca5a5", margin: 0 }}>
                Invalid pairing code or rate limited. Check the Operator pairing screen.
              </p>
            )}

            <DisplayStage snapshot={snapshot} textColorOverride={textColor} compact />

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <button type="button" onClick={() => sendCmd("prev_line")} style={{ minHeight: 56, fontSize: 16 }}>
                Prev
              </button>
              <button type="button" onClick={() => sendCmd("next_line")} style={{ minHeight: 56, fontSize: 16 }}>
                Next
              </button>
              <button type="button" onClick={() => sendCmd("set_display_state", { state: "active" })} style={{ minHeight: 48 }}>
                Live
              </button>
              <button type="button" onClick={() => sendCmd("set_display_state", { state: "blank" })} style={{ minHeight: 48 }}>
                Blank
              </button>
              <button type="button" onClick={() => sendCmd("set_display_state", { state: "logo" })} style={{ minHeight: 48, gridColumn: "1 / -1" }}>
                Logo
              </button>
            </div>
          </section>
        )}

        {view === "operator" && (
          <div style={{ display: "grid", gridTemplateColumns: "minmax(260px, 1fr) minmax(300px, 1.2fr)", gap: 20 }}>
            <section style={{ display: "grid", gap: 12, alignContent: "start" }}>
              <input
                ref={searchInputRef}
                type="search"
                aria-label="Search Tamil or English songs"
                placeholder="Search songs (Tamil / Tanglish / English)...  [/]"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />

              {searchError && (
                <div role="alert" style={{ color: "#fca5a5", display: "flex", gap: 8, alignItems: "center" }}>
                  <span>{searchError}</span>
                  <button type="button" onClick={() => setRetryToken((t) => t + 1)}>
                    Retry
                  </button>
                </div>
              )}

              {loading && !searchError && <p style={{ color: "var(--muted)", margin: 0 }}>Loading songs…</p>}
              {!loading && !searchError && songs.length === 0 && (
                <p style={{ color: "var(--muted)", margin: 0 }}>No songs found.</p>
              )}

              <ul aria-label="Song results" style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 6, maxHeight: "65dvh", overflowY: "auto" }}>
                {songs.map((song) => {
                  const isActive = snapshot?.active_song?.id === song.id;
                  return (
                    <li key={song.id}>
                      <button
                        type="button"
                        aria-pressed={isActive}
                        onClick={() => {
                          sendCmd("jump_to_song", { song_id: song.id, line_index: 0 });
                          announceLive(`Live: ${song.title}`);
                        }}
                        style={{
                          width: "100%",
                          textAlign: "left",
                          padding: "10px 14px",
                          borderColor: isActive ? "var(--accent)" : "var(--border)",
                        }}
                      >
                        {song.title}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>

            <section style={{ display: "grid", gap: 14, alignContent: "start" }}>
              <DisplayStage snapshot={snapshot} textColorOverride={textColor} compact />

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button type="button" onClick={() => sendCmd("prev_line")}>
                  Prev
                </button>
                <button type="button" onClick={() => sendCmd("next_line")}>
                  Next
                </button>
                {(["active", "blank", "logo", "pairing"] as DisplayState[]).map((st) => (
                  <button
                    key={st}
                    type="button"
                    aria-pressed={snapshot?.display_state === st}
                    onClick={() => sendCmd("set_display_state", { state: st })}
                    style={{ borderColor: snapshot?.display_state === st ? "var(--accent)" : "var(--border)" }}
                  >
                    {st[0].toUpperCase() + st.slice(1)}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => window.open("/display", "sangeetham-display", "popup,width=1280,height=720")}
                >
                  Open Display
                </button>
              </div>

              <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
                <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span>Text color</span>
                  <input
                    type="color"
                    value={textColor}
                    onChange={(e) => {
                      const val = e.target.value;
                      setTextColor(val);
                      sendCmd("set_display_style", { display_text_color_override: val });
                    }}
                    style={{ width: 48, padding: 2 }}
                  />
                  <span style={{ color: passesAA ? "var(--muted)" : "#f87171", fontSize: 13 }}>
                    Contrast: {ratioNum.toFixed(1)}:1 {passesAA ? "(AA)" : "(Low)"}
                  </span>
                </label>

                {backgrounds.length > 0 && (
                  <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span>Background</span>
                    <select
                      aria-label="Select display background"
                      value={snapshot?.display_bg || "#000000"}
                      onChange={(e) => sendCmd("set_display_style", { display_bg: e.target.value })}
                    >
                      <option value="#000000">Solid Black</option>
                      {backgrounds.map((bg) => (
                        <option key={bg.id} value={bg.url}>
                          {bg.kind}: {bg.filename}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>

              {snapshot?.active_song && (
                <div style={{ display: "grid", gap: 6 }}>
                  <strong>{snapshot.active_song.title}</strong>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {snapshot.active_song.sections.map((sec) => (
                      <button
                        key={sec.id}
                        type="button"
                        aria-pressed={sec.id === snapshot.active_song?.section_id}
                        onClick={() => sendCmd("jump_to_line", { section_id: sec.id, line_index: 0 })}
                        style={{
                          borderColor: sec.id === snapshot.active_song?.section_id ? "var(--accent)" : "var(--border)",
                        }}
                      >
                        {sec.label}
                      </button>
                    ))}
                  </div>
                  <div style={{ display: "grid", gap: 4, maxHeight: "30dvh", overflowY: "auto" }}>
                    {snapshot.active_song.lines.map((line, idx) => (
                      <button
                        key={line.id ?? idx}
                        type="button"
                        aria-pressed={idx === snapshot.active_song?.line_index}
                        onClick={() =>
                          sendCmd("jump_to_line", {
                            section_id: snapshot.active_song!.section_id,
                            line_index: idx,
                          })
                        }
                        style={{
                          textAlign: "left",
                          borderColor: idx === snapshot.active_song?.line_index ? "var(--accent)" : "var(--border)",
                        }}
                      >
                        {extractLineText(line)}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

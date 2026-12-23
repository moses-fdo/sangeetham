import { useEffect, useState } from "react";
import { announceLive, contrastRatio, fetchSongs, SongSummary } from "./api";

type View = "operator" | "display" | "remote" | "pairing";

function detectView(): View {
  const path = window.location.pathname.toLowerCase();
  if (path.startsWith("/display")) return "display";
  if (path.startsWith("/remote")) return "remote";
  if (path.startsWith("/pairing")) return "pairing";
  return "operator";
}

export default function App() {
  const [view, setView] = useState<View>(detectView);
  const [query, setQuery] = useState("");
  const [songs, setSongs] = useState<SongSummary[]>([]);
  const [selected, setSelected] = useState<SongSummary | null>(null);
  const [textColor, setTextColor] = useState("#FFFFFF");

  useEffect(() => {
    const onPop = () => setView(detectView());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    fetchSongs(query)
      .then((rows) => setSongs(rows.slice(0, 50)))
      .catch(() => setSongs([]));
  }, [query]);

  const navigate = (next: View) => {
    window.history.pushState({}, "", `/${next}`);
    setView(next);
  };

  if (view === "display") {
    const ratio = contrastRatio(textColor, "#000000").toFixed(2);
    return (
      <main
        id="main-content"
        role="main"
        style={{
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          background: "#000",
          color: textColor,
          padding: 48,
          textAlign: "center",
        }}
      >
        <div>
          <h1 style={{ fontSize: "clamp(2rem, 5vw, 4.5rem)", margin: 0 }}>
            {selected ? selected.title : "Sangeetham"}
          </h1>
          <p className="sr-only">Display contrast ratio {ratio}:1</p>
        </div>
      </main>
    );
  }

  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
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
        <strong style={{ marginRight: 12 }}>Sangeetham</strong>
        <nav role="navigation" aria-label="Primary views" style={{ display: "flex", gap: 8 }}>
          {(["operator", "display", "remote", "pairing"] as View[]).map((tab) => (
            <button
              key={tab}
              type="button"
              aria-label={`Open ${tab} view`}
              aria-current={view === tab ? "page" : undefined}
              onClick={() => navigate(tab)}
              style={{
                borderColor: view === tab ? "var(--accent)" : "var(--border)",
              }}
            >
              {tab[0].toUpperCase() + tab.slice(1)}
            </button>
          ))}
        </nav>
      </header>

      <main id="main-content" role="main" style={{ padding: 20, flex: 1 }}>
        <div style={{ display: "flex", gap: 12, marginBottom: 16, flexWrap: "wrap" }}>
          <input
            type="search"
            aria-label="Search Tamil or English songs"
            placeholder="Search songs (Tamil / Tanglish / English)..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            style={{ flex: "1 1 280px", maxWidth: 520 }}
          />
          <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span>Text color</span>
            <input
              type="color"
              aria-label="Display text color override"
              value={textColor}
              onChange={(e) => setTextColor(e.target.value)}
              style={{ width: 48, padding: 2 }}
            />
            <span style={{ color: "var(--muted)", fontSize: 13 }}>
              Contrast: {contrastRatio(textColor, "#000000").toFixed(1)}:1
            </span>
          </label>
        </div>

        <ul aria-label="Song results" style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
          {songs.map((song) => (
            <li key={song.id}>
              <button
                type="button"
                aria-label={`Select song ${song.title}`}
                onClick={() => {
                  setSelected(song);
                  announceLive(`Selected ${song.title}`);
                }}
                style={{ width: "100%", textAlign: "left", padding: "10px 14px" }}
              >
                {song.title}
              </button>
            </li>
          ))}
        </ul>
      </main>
    </div>
  );
}

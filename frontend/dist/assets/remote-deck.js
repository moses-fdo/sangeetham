(function () {
  if (!(window.location.pathname || "").toLowerCase().startsWith("/remote")) return;

  const THEME_KEY = "sangeetham_theme_v1";
  const CODE_KEY = "sangeetham_remote_code";
  const ASPECT_RATIOS = ["16:9", "4:3", "16:10", "21:9", "9:16"];
  const SPEED_PRESETS = [0.5, 1.0, 1.5, 2.0];
  const COLOR_SWATCHES = [
    { hex: "", label: "Auto" },
    { hex: "#FFFFFF", label: "White" },
    { hex: "#FFD166", label: "Gold" },
    { hex: "#7DD3FC", label: "Sky" },
    { hex: "#6EE7B7", label: "Mint" },
    { hex: "#FDA4AF", label: "Rose" },
  ];

  let appEl = null;
  let state = null;
  let bgItems = [];
  let ws = null;
  let wsOnline = false;
  let sessionCode = "";
  let pastorMode = false;
  let activeTab = "slides"; // slides | bg | display
  let bgFilter = "all";
  let searchOpen = false;
  let searchQuery = "";
  let searchSongs = [];
  let searchBible = [];
  let searchTimer = null;
  let settingsOpen = false;
  let toastEl = null;

  const ICONS = {
    search: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="20" y1="20" x2="16.2" y2="16.2"/></svg>',
    settings: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    close: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>',
  };

  function iconBtn(svg, label, onClick) {
    const b = el("button", "sgm-icon-btn");
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.title = label;
    b.innerHTML = svg;
    b.addEventListener("click", onClick);
    return b;
  }

  function applyTheme(t) {
    const val = t === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = val;
    try { localStorage.setItem(THEME_KEY, val); } catch {}
  }

  function currentTheme() {
    return document.documentElement.dataset.theme === "light" ? "light" : "dark";
  }

  function getSessionCode() {
    try {
      const qs = new URLSearchParams(window.location.search);
      const fromUrl = (qs.get("code") || "").trim().toUpperCase();
      if (fromUrl) {
        sessionStorage.setItem(CODE_KEY, fromUrl);
        return fromUrl;
      }
      return (sessionStorage.getItem(CODE_KEY) || "").trim().toUpperCase();
    } catch {
      return "";
    }
  }

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function showToast(msg, isErr) {
    if (toastEl) { toastEl.remove(); toastEl = null; }
    if (!msg) return;
    const t = el("div", "sgm-toast" + (isErr ? " is-err" : ""), msg);
    document.body.appendChild(t);
    toastEl = t;
    setTimeout(() => { if (toastEl === t) { t.remove(); toastEl = null; } }, 2600);
  }

  async function sendCmd(command, payload) {
    const code = sessionCode || getSessionCode();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ command, payload: payload || {} }));
      return;
    }
    try {
      const res = await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Session-Code": code },
        body: JSON.stringify({ role: "remote", code, command, payload: payload || {} }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        showToast(d.detail || "Command failed", true);
      }
    } catch {
      showToast("Cannot reach Sangeetham on Wi-Fi", true);
    }
  }

  function connectWs() {
    const code = sessionCode || getSessionCode();
    if (!code) {
      setTimeout(connectWs, 1200);
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    try {
      ws = new WebSocket(`${proto}//${window.location.host}/ws?role=remote&code=${encodeURIComponent(code)}`);
    } catch {
      return;
    }
    ws.onopen = () => {
      wsOnline = true;
      updateStatusBadge();
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg && msg.type === "state_snapshot") {
          state = msg;
          render();
        } else if (msg && msg.type === "ack" && msg.ok === false) {
          showToast(msg.error || "Command rejected", true);
        }
      } catch {}
    };
    ws.onclose = (ev) => {
      wsOnline = false;
      updateStatusBadge();
      if (ev && ev.code === 4001) {
        showToast("Pairing code expired — re-scan QR code", true);
        return;
      }
      setTimeout(connectWs, 2200);
    };
  }

  function updateStatusBadge() {
    const b = appEl && appEl.querySelector(".sgm-status");
    if (!b) return;
    b.classList.toggle("is-online", wsOnline);
    const lbl = b.querySelector("span:last-child");
    if (lbl) lbl.textContent = wsOnline ? "LIVE" : "SYNC";
  }

  async function loadInitial() {
    sessionCode = getSessionCode();
    try {
      const [stRes, bgRes] = await Promise.all([
        fetch("/api/v1/state"),
        fetch("/api/v1/backgrounds"),
      ]);
      if (stRes.ok) state = await stRes.json();
      if (bgRes.ok) {
        const d = await bgRes.json();
        bgItems = Array.isArray(d.items) ? d.items : [];
      }
    } catch {}
    render();
    connectWs();
  }

  // ---------------- Universal Search Overlay ----------------
  let searchAbort = null;

  function runUniversalSearch(q) {
    const trimmed = (q || "").trim();
    if (!trimmed) {
      if (searchAbort) { searchAbort.abort(); searchAbort = null; }
      searchSongs = [];
      searchBible = [];
      renderSearchResults();
      return;
    }
    if (searchAbort) searchAbort.abort();
    searchAbort = new AbortController();
    fetch(`/api/v1/search?q=${encodeURIComponent(trimmed)}&limit=18`, {
      signal: searchAbort.signal,
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d) return;
        searchSongs = Array.isArray(d.songs) ? d.songs : [];
        searchBible = Array.isArray(d.bible) ? d.bible : [];
        renderSearchResults();
      })
      .catch(() => {});
  }

  function renderSearchResults() {
    const list = document.querySelector(".sgm-search-list");
    if (!list) return;
    list.innerHTML = "";
    if (!searchQuery.trim()) {
      list.appendChild(el("div", "sgm-empty", "Type Tamil, Tanglish, English lyrics, title, or Bible ref (e.g. John 3:16, ummai thuthippen)…"));
      return;
    }
    if (!searchSongs.length && !searchBible.length) {
      list.appendChild(el("div", "sgm-empty", "No matches found."));
      return;
    }
    if (searchSongs.length) {
      list.appendChild(el("div", "sgm-grp", `Songs (${searchSongs.length})`));
      searchSongs.forEach((s) => {
        const btn = el("button", "sgm-item");
        btn.type = "button";
        const top = el("div", "sgm-item-top");
        top.appendChild(el("span", "sgm-item-title", s.title || "Untitled"));
        top.appendChild(el("span", "sgm-pill", s.language === "en" ? "EN" : "TA"));
        btn.appendChild(top);
        if (s.matched_line) {
          btn.appendChild(el("div", "sgm-item-sub", s.matched_line));
        }
        btn.addEventListener("click", () => {
          sendCmd("jump_to_song", { song_id: s.id });
          closeSearch();
          pastorMode = false;
          activeTab = "slides";
          render();
        });
        list.appendChild(btn);
      });
    }
    if (searchBible.length) {
      list.appendChild(el("div", "sgm-grp", `Bible (${searchBible.length})`));
      searchBible.forEach((v) => {
        const btn = el("button", "sgm-item");
        btn.type = "button";
        const top = el("div", "sgm-item-top");
        top.appendChild(el("span", "sgm-item-title", `${v.book_name || ""} ${v.chapter}:${v.verse}`));
        top.appendChild(el("span", "sgm-pill is-bible", v.translation_code || ""));
        btn.appendChild(top);
        btn.appendChild(el("div", "sgm-item-sub", v.text || ""));
        btn.addEventListener("click", () => {
          sendCmd("jump_to_verse", {
            translation: v.translation_code,
            book_number: v.book_number,
            chapter: v.chapter,
            verse: v.verse,
          });
          closeSearch();
          render();
        });
        list.appendChild(btn);
      });
    }
  }

  function openSearch() {
    searchOpen = true;
    renderOverlay();
  }

  function closeSearch() {
    searchOpen = false;
    renderOverlay();
  }

  function openSettings() {
    settingsOpen = true;
    renderOverlay();
  }

  function closeSettings() {
    settingsOpen = false;
    renderOverlay();
  }

  function renderOverlay() {
    const old = document.querySelector(".sgm-overlay");
    if (old) old.remove();
    if (!searchOpen && !settingsOpen) return;

    const ov = el("div", "sgm-overlay");
    if (searchOpen) {
      const sheet = el("div", "sgm-sheet is-full");
      const head = el("div", "sgm-sheet-head");
      const inp = el("input", "sgm-search-inp");
      inp.type = "search";
      inp.placeholder = "Search songs, lyrics, Bible refs, verses…";
      inp.value = searchQuery;
      inp.addEventListener("input", (e) => {
        searchQuery = e.target.value;
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(() => runUniversalSearch(searchQuery), 130);
      });
      const closeBtn = iconBtn(ICONS.close, "Close search", closeSearch);
      head.appendChild(inp);
      head.appendChild(closeBtn);
      sheet.appendChild(head);
      sheet.appendChild(el("div", "sgm-search-list"));
      ov.appendChild(sheet);
      document.body.appendChild(ov);
      renderSearchResults();
      setTimeout(() => inp.focus(), 40);
      return;
    }

    if (settingsOpen) {
      const st = state || {};
      const sheet = el("div", "sgm-sheet");
      const head = el("div", "sgm-sheet-head");
      head.appendChild(el("strong", "sgm-sheet-title", "Remote Settings"));
      const closeBtn = iconBtn(ICONS.close, "Close settings", closeSettings);
      head.appendChild(closeBtn);
      sheet.appendChild(head);

      // Pastor Mode toggle (lives cleanly inside Settings)
      const pmRow = el("div", "sgm-set-row");
      pmRow.appendChild(el("span", "sgm-set-lbl", "Pastor Mode"));
      const pmSeg = el("div", "sgm-seg");
      [[false, "Standard"], [true, "Pastor"]].forEach(([val, lbl]) => {
        const b = el("button", "sgm-seg-btn" + (pastorMode === val ? " is-active" : ""), lbl);
        b.type = "button";
        b.addEventListener("click", () => {
          pastorMode = val;
          closeSettings();
          render();
        });
        pmSeg.appendChild(b);
      });
      pmRow.appendChild(pmSeg);
      sheet.appendChild(pmRow);

      // Theme (Light / Dark)
      const thRow = el("div", "sgm-set-row");
      thRow.appendChild(el("span", "sgm-set-lbl", "Appearance"));
      const thSeg = el("div", "sgm-seg");
      [["dark", "Dark"], ["light", "Light"]].forEach(([k, lbl]) => {
        const b = el("button", "sgm-seg-btn" + (currentTheme() === k ? " is-active" : ""), lbl);
        b.type = "button";
        b.addEventListener("click", () => {
          applyTheme(k);
          renderOverlay();
        });
        thSeg.appendChild(b);
      });
      thRow.appendChild(thSeg);
      sheet.appendChild(thRow);

      // Background mode (Same / Random)
      const bgRow = el("div", "sgm-set-row");
      bgRow.appendChild(el("span", "sgm-set-lbl", "Background per song"));
      const bgSeg = el("div", "sgm-seg");
      [["normal", "Same"], ["random", "Random"]].forEach(([k, lbl]) => {
        const cur = st.display_bg_mode === "random" ? "random" : "normal";
        const b = el("button", "sgm-seg-btn" + (cur === k ? " is-active" : ""), lbl);
        b.type = "button";
        b.addEventListener("click", () => sendCmd("set_display_style", { display_bg_mode: k }));
        bgSeg.appendChild(b);
      });
      bgRow.appendChild(bgSeg);
      sheet.appendChild(bgRow);

      // Bilingual Bible
      const biRow = el("div", "sgm-set-row");
      biRow.appendChild(el("span", "sgm-set-lbl", "Bible TA + EN"));
      const biBtn = el("button", "sgm-seg-btn" + (st.display_bible_bilingual ? " is-active" : ""), st.display_bible_bilingual ? "On" : "Off");
      biBtn.type = "button";
      biBtn.addEventListener("click", () => sendCmd("set_display_style", { display_bible_bilingual: !st.display_bible_bilingual }));
      biRow.appendChild(biBtn);
      sheet.appendChild(biRow);

      // Aspect ratio
      const arRow = el("div", "sgm-set-block");
      arRow.appendChild(el("div", "sgm-set-lbl", "Aspect Ratio"));
      const arGrid = el("div", "sgm-chip-row");
      ASPECT_RATIOS.forEach((r) => {
        const b = el("button", "sgm-chip" + (st.display_aspect_ratio === r ? " is-active" : ""), r);
        b.type = "button";
        b.addEventListener("click", () => sendCmd("set_display_style", { display_aspect_ratio: r }));
        arGrid.appendChild(b);
      });
      arRow.appendChild(arGrid);
      sheet.appendChild(arRow);

      // Video speed
      const spRow = el("div", "sgm-set-block");
      spRow.appendChild(el("div", "sgm-set-lbl", "Video Speed"));
      const spGrid = el("div", "sgm-chip-row");
      SPEED_PRESETS.forEach((pv) => {
        const b = el("button", "sgm-chip" + (Number(st.display_bg_speed || 1) === pv ? " is-active" : ""), `${pv}x`);
        b.type = "button";
        b.addEventListener("click", () => sendCmd("set_display_style", { display_bg_speed: pv }));
        spGrid.appendChild(b);
      });
      spRow.appendChild(spGrid);
      sheet.appendChild(spRow);

      // Text color
      const clRow = el("div", "sgm-set-block");
      clRow.appendChild(el("div", "sgm-set-lbl", "Text Color"));
      const clGrid = el("div", "sgm-chip-row");
      COLOR_SWATCHES.forEach((sw) => {
        const b = el("button", "sgm-chip" + ((st.display_text_color_override || "") === sw.hex ? " is-active" : ""), sw.label);
        b.type = "button";
        b.addEventListener("click", () => sendCmd("set_display_style", { display_text_color_override: sw.hex }));
        clGrid.appendChild(b);
      });
      clRow.appendChild(clGrid);
      sheet.appendChild(clRow);

      ov.addEventListener("click", (e) => { if (e.target === ov) closeSettings(); });
      ov.appendChild(sheet);
      document.body.appendChild(ov);
    }
  }

  function render() {
    if (!appEl) return;
    const st = state || {};
    const isBible = st.mode === "bible";
    const isListening = Boolean(st.listening);
    const isBlank = st.display_state === "blank";

    appEl.innerHTML = "";
    appEl.className = "sgm-app";

    // 1. Top Header: Brand + Status | Search + Pastor + Settings
    const hdr = el("header", "sgm-header");
    const left = el("div", "sgm-brand");
    left.appendChild(el("span", "sgm-logo", "S"));
    const status = el("span", "sgm-status" + (wsOnline ? " is-online" : ""));
    status.appendChild(el("span", "sgm-dot"));
    status.appendChild(el("span", "", wsOnline ? "LIVE" : "SYNC"));
    left.appendChild(status);
    const es = st.engine_status || {};
    const eb = String(es.backend || "manual").toLowerCase();
    const aiLabel = eb.includes("sarvam")
      ? (es.model ? `Sarvam · ${es.model}` : "Sarvam")
      : (eb !== "manual" && eb ? (es.model ? `Local · ${es.model}` : eb) : "Manual");
    const aiChip = el(
      "span",
      "sgm-ai-chip" + (isListening && eb !== "manual" ? " is-active" : (es.configured && eb !== "manual" ? " is-ready" : "")),
      aiLabel
    );
    left.appendChild(aiChip);
    hdr.appendChild(left);

    const actions = el("div", "sgm-actions");
    actions.appendChild(iconBtn(ICONS.search, "Search songs and Bible", openSearch));
    actions.appendChild(iconBtn(ICONS.settings, "Settings", openSettings));
    hdr.appendChild(actions);
    appEl.appendChild(hdr);

    // 2. Song Mode | Bible Mode bar (always visible!)
    const modeBar = el("div", "sgm-modes");
    [["song", "Song Mode"], ["bible", "Bible Mode"]].forEach(([mKey, mLbl]) => {
      const b = el("button", "sgm-mode-btn" + ((isBible ? "bible" : "song") === mKey ? " is-active" : ""), mLbl);
      b.type = "button";
      b.addEventListener("click", () => sendCmd("set_mode", { mode: mKey }));
      modeBar.appendChild(b);
    });
    appEl.appendChild(modeBar);

    // 3. PASTOR MODE VIEW (ultra-simple)
    if (pastorMode) {
      const wrap = el("main", "sgm-pastor");
      let title = isBible ? "Bible Mode" : "Song Mode";
      let sub = "Tap Record to start listening";
      if (isBible && st.active_bible) {
        title = `${st.active_bible.book_name || ""} ${st.active_bible.chapter}:${st.active_bible.verse}`;
        sub = st.active_bible.text || "";
      } else if (!isBible && st.active_song) {
        title = st.active_song.title || "Current Song";
        const curSec = (st.active_song.sections || []).find((s) => s.id === st.active_song.section_id);
        const firstLine = curSec && curSec.lines && curSec.lines[0];
        sub = firstLine ? (firstLine.text_tamil || firstLine.text_english || firstLine.text_tanglish || "") : "";
      }
      const cap = el("div", "sgm-pastor-cap");
      cap.appendChild(el("div", "sgm-pastor-title", title));
      if (sub) cap.appendChild(el("div", "sgm-pastor-sub", sub));
      wrap.appendChild(cap);

      const rec = el("button", "sgm-rec" + (isListening ? " is-listening" : ""));
      rec.type = "button";
      rec.appendChild(el("span", "sgm-rec-dot"));
      rec.appendChild(el("span", "sgm-rec-lbl", isListening ? "Listening…" : "Record"));
      rec.appendChild(el("span", "sgm-rec-hint", isListening ? "Tap to stop" : "Tap to start"));
      rec.addEventListener("click", () => sendCmd("set_listening", { listening: !isListening }));
      wrap.appendChild(rec);

      const nav = el("div", "sgm-pastor-nav");
      const prev = el("button", "sgm-big-btn", isBible ? "← Prev Verse" : "← Prev Slide");
      prev.type = "button";
      prev.addEventListener("click", () => sendCmd("prev_line", {}));
      const next = el("button", "sgm-big-btn is-primary", isBible ? "Next Verse →" : "Next Slide →");
      next.type = "button";
      next.addEventListener("click", () => sendCmd("next_line", {}));
      nav.appendChild(prev);
      nav.appendChild(next);
      wrap.appendChild(nav);

      appEl.appendChild(wrap);
      return;
    }

    // 4. Clean 3-tab bar (no separate Songs / Bible tabs — use Universal Search!)
    const tabs = el("nav", "sgm-tabs");
    [["slides", "Slides"], ["bg", "BG"], ["display", "Display"]].forEach(([k, lbl]) => {
      const b = el("button", "sgm-tab" + (activeTab === k ? " is-active" : ""), lbl);
      b.type = "button";
      b.addEventListener("click", () => { activeTab = k; render(); });
      tabs.appendChild(b);
    });
    appEl.appendChild(tabs);

    // 5. Body
    const body = el("main", "sgm-body");
    if (activeTab === "slides") {
      if (isBible && st.active_bible) {
        const card = el("div", "sgm-live-card");
        card.appendChild(el("div", "sgm-live-tag", `${st.active_bible.translation_code || "TA"} · ${st.active_bible.book_name || ""} ${st.active_bible.chapter}:${st.active_bible.verse}`));
        card.appendChild(el("div", "sgm-live-text", st.active_bible.text || ""));
        body.appendChild(card);
        body.appendChild(el("div", "sgm-empty", "Tap Search above to find any Bible verse, chapter, or song lyric."));
      } else if (st.active_song && Array.isArray(st.active_song.sections) && st.active_song.sections.length) {
        body.appendChild(el("div", "sgm-grp", st.active_song.title || "Current Song"));
        st.active_song.sections.forEach((sec, idx) => {
          const isLive = !isBible && sec.id === st.active_song.section_id;
          const card = el("button", "sgm-item" + (isLive ? " is-live" : ""));
          card.type = "button";
          const top = el("div", "sgm-item-top");
          top.appendChild(el("span", "sgm-pill", `${idx + 1} · ${sec.label || "S"}`));
          if (isLive) top.appendChild(el("span", "sgm-pill is-live", "ON AIR"));
          card.appendChild(top);
          const lines = (sec.lines || [])
            .map((l) => l.text_tamil || l.text_english || l.text_tanglish || "")
            .filter(Boolean)
            .slice(0, 4)
            .join("\n");
          card.appendChild(el("div", "sgm-item-sub sgm-pre", lines));
          card.addEventListener("click", () => sendCmd("jump_to_line", { section_id: sec.id, line_index: 0 }));
          body.appendChild(card);
        });
      } else {
        body.appendChild(el("div", "sgm-empty", "Tap Search above to find any song or Bible verse."));
      }
    } else if (activeTab === "bg") {
      const filters = el("div", "sgm-chip-row");
      [["all", "All"], ["video", "Video"], ["photo", "Photo"]].forEach(([k, lbl]) => {
        const b = el("button", "sgm-chip" + (bgFilter === k ? " is-active" : ""), lbl);
        b.type = "button";
        b.addEventListener("click", () => { bgFilter = k; render(); });
        filters.appendChild(b);
      });
      body.appendChild(filters);

      const pool = bgFilter === "all" ? bgItems : bgItems.filter((b) => b.kind === bgFilter);
      const grid = el("div", "sgm-bg-grid");
      const curBg = st.display_bg || "";
      pool.slice(0, 36).forEach((item) => {
        const isLive = Boolean(curBg && item.url && curBg.includes(item.url.split("?")[0]));
        const tile = el("button", "sgm-bg-tile" + (isLive ? " is-live" : ""));
        tile.type = "button";
        if (item.kind === "video") {
          const v = document.createElement("video");
          v.src = item.url;
          v.muted = true;
          v.playsInline = true;
          v.preload = "metadata";
          tile.appendChild(v);
          tile.appendChild(el("span", "sgm-bg-badge", "VID"));
        } else {
          const img = document.createElement("img");
          img.src = item.url;
          img.alt = "";
          img.loading = "lazy";
          tile.appendChild(img);
        }
        tile.addEventListener("click", () => {
          sendCmd("set_display_style", { display_bg_mode: "normal", display_bg: item.url });
          sendCmd("set_display_state", { state: "active" });
        });
        grid.appendChild(tile);
      });
      body.appendChild(grid);
    } else if (activeTab === "display") {
      const grid = el("div", "sgm-disp-grid");
      [
        ["active", "Live", () => { sendCmd("set_display_style", { display_bg_mode: "normal" }); sendCmd("set_display_state", { state: "active" }); }],
        ["logo", "Logo", () => sendCmd("set_display_state", { state: "logo" })],
        ["blank", "Blank", () => sendCmd("set_display_state", { state: "blank" })],
        ["pairing", "QR", () => sendCmd("set_display_state", { state: "pairing" })],
      ].forEach(([key, lbl, fn]) => {
        const b = el("button", "sgm-disp-btn" + (st.display_state === key ? " is-active" : ""), lbl);
        b.type = "button";
        b.addEventListener("click", fn);
        grid.appendChild(b);
      });
      body.appendChild(grid);
    }
    appEl.appendChild(body);

    // 6. Clean Bottom Dock
    const dock = el("footer", "sgm-dock");
    const dPrev = el("button", "sgm-dock-btn", "← Prev");
    dPrev.type = "button";
    dPrev.addEventListener("click", () => sendCmd("prev_line", {}));

    const dMid = el("button", "sgm-dock-btn sgm-dock-rec" + (isListening ? " is-rec-live" : ""));
    dMid.type = "button";
    dMid.setAttribute("aria-pressed", String(isListening));
    dMid.appendChild(el("span", "sgm-dock-rec-dot"));
    dMid.appendChild(el("span", "", isListening ? "Listening" : "Record"));
    dMid.addEventListener("click", () => sendCmd("set_listening", { listening: !isListening }));

    const dNext = el("button", "sgm-dock-btn is-primary", "Next →");
    dNext.type = "button";
    dNext.addEventListener("click", () => sendCmd("next_line", {}));

    dock.appendChild(dPrev);
    dock.appendChild(dMid);
    dock.appendChild(dNext);
    appEl.appendChild(dock);
  }

  function boot() {
    // Mount our reworked mobile remote directly on document.body and hide React's
    // legacy #root container so module script execution never overwrites it.
    const root = document.getElementById("root");
    if (root) root.style.display = "none";
    const old = document.querySelector(".sgm-app");
    if (old) old.remove();
    appEl = document.createElement("div");
    appEl.className = "sgm-app";
    document.body.appendChild(appEl);
    loadInitial();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();

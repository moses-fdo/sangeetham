(function () {
  if (!(window.location.pathname || "").toLowerCase().startsWith("/remote")) return;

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
  let activeTab = "slides"; // slides | songs | bible | bg | deck
  let songQuery = "";
  let songResults = [];
  let songTimer = null;
  let bibleQuery = "";
  let bibleResults = [];
  let bibleTimer = null;
  let bgFilter = "all"; // all | video | photo
  let sessionCode = "";
  let usearchOpen = false;
  let usearchQuery = "";
  let usearchSongs = [];
  let usearchBible = [];
  let usearchTimer = null;

  function getSessionCode() {
    try {
      const qs = new URLSearchParams(window.location.search);
      const fromUrl = (qs.get("code") || "").trim().toUpperCase();
      if (fromUrl) {
        sessionStorage.setItem("sangeetham_remote_code", fromUrl);
        return fromUrl;
      }
      const fromState = (state && state.pairing && state.pairing.session_code) || "";
      if (fromState) return fromState.toUpperCase();
      return (sessionStorage.getItem("sangeetham_remote_code") || "").trim().toUpperCase();
    } catch {
      return "";
    }
  }

  function makeEl(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  let toastEl = null;

  function showToast(msg, isErr) {
    if (toastEl) { toastEl.remove(); toastEl = null; }
    if (!msg) return;
    const t = makeEl("div", "", msg);
    t.style.cssText =
      "position:fixed;left:50%;bottom:82px;transform:translateX(-50%);z-index:9800;" +
      "padding:8px 14px;border-radius:10px;font-size:12px;font-weight:700;white-space:nowrap;" +
      "box-shadow:0 8px 24px rgba(0,0,0,0.45);" +
      (isErr
        ? "background:#7f1d1d;color:#fecaca;border:1px solid #ef4444;"
        : "background:#115e59;color:#ccfbf1;border:1px solid #5eead4;");
    document.body.appendChild(t);
    toastEl = t;
    setTimeout(() => { if (toastEl === t) { t.remove(); toastEl = null; } }, 2800);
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
        if (res.status === 403 && d.detail === "invalid_pairing_code") {
          showToast("Pairing code expired — re-scan the QR code", true);
        } else {
          showToast(d.detail || "Command failed", true);
        }
      }
    } catch {
      showToast("Cannot reach Sangeetham on Wi-Fi", true);
    }
  }

  async function loadInitial() {
    try {
      const [stRes, bgRes] = await Promise.all([
        fetch("/api/v1/state"),
        fetch("/api/v1/backgrounds"),
      ]);
      if (stRes.ok) {
        state = await stRes.json();
        if (!sessionCode) sessionCode = getSessionCode();
      }
      if (bgRes.ok) {
        const d = await bgRes.json();
        bgItems = Array.isArray(d.items) ? d.items : [];
      }
      render();
      loadSongs("");
    } catch {}
  }

  function connectWs() {
    const code = sessionCode || getSessionCode();
    if (!code) {
      // Wait for user to pair via the native pairing screen
      setTimeout(connectWs, 1000);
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
      renderHeader();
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
      renderHeader();
      if (ev && ev.code === 4001) {
        showToast("Pairing code expired — re-scan the QR code", true);
        try { sessionStorage.removeItem("sangeetham_remote_code"); } catch {}
        // Refresh code from server state in case the session rotated
        fetch("/api/v1/state")
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => {
            const fresh = d && d.pairing && d.pairing.session_code;
            if (fresh && fresh.toUpperCase() !== sessionCode) {
              sessionCode = fresh.toUpperCase();
              setTimeout(connectWs, 600);
            } else {
              setTimeout(connectWs, 3500);
            }
          })
          .catch(() => setTimeout(connectWs, 3500));
        return;
      }
      setTimeout(connectWs, 2200);
    };
  }

  async function loadSongs(q) {
    const url = q
      ? `/api/v1/songs?q=${encodeURIComponent(q)}&limit=40`
      : "/api/v1/songs?limit=30";
    try {
      const res = await fetch(url);
      if (res.ok) {
        const d = await res.json();
        songResults = Array.isArray(d.items) ? d.items : [];
        if (activeTab === "songs") renderBodyListOnly();
      }
    } catch {}
  }

  async function loadBible(q) {
    const trimmed = (q || "").trim();
    if (!trimmed) {
      bibleResults = [];
      if (activeTab === "bible") renderBodyListOnly();
      return;
    }
    try {
      const res = await fetch(`/api/v1/bible/search?q=${encodeURIComponent(trimmed)}&limit=25`);
      if (res.ok) {
        const d = await res.json();
        bibleResults = Array.isArray(d.items) ? d.items : [];
        if (activeTab === "bible") renderBodyListOnly();
      }
    } catch {}
  }

  function confClass(pct) {
    if (pct >= 85) return " is-high";
    if (pct >= 65) return " is-mid";
    return "";
  }

  function renderHeader() {
    if (!appEl) return;
    let hdr = appEl.querySelector(".sgr-header");
    if (!hdr) return;
    const st = hdr.querySelector(".sgr-status");
    if (st) {
      st.classList.toggle("is-online", wsOnline);
      const lbl = st.querySelector("span:last-child");
      if (lbl) lbl.textContent = wsOnline ? "LIVE" : "SYNC";
    }
  }

  function renderPreview(parent) {
    const wrap = makeEl("div", "sgr-preview-wrap");
    const box = makeEl("div", "sgr-preview");
    const st = state || {};
    const dispState = st.display_state || "active";
    const bgMode = st.display_bg_mode || "normal";
    const bgUrl = st.display_bg || "";

    if (dispState === "active" && bgMode !== "blank" && bgUrl) {
      if (bgUrl.includes("/photos/") || /\.(webp|png|jpe?g|gif|avif)(\?|$)/i.test(bgUrl)) {
        const img = document.createElement("img");
        img.className = "sgr-preview-bg";
        img.src = bgUrl;
        img.alt = "";
        box.appendChild(img);
      } else {
        const v = document.createElement("video");
        v.className = "sgr-preview-bg";
        v.muted = true;
        v.playsInline = true;
        v.preload = "metadata";
        v.src = bgUrl.includes("#") ? bgUrl : `${bgUrl}#t=1.2`;
        box.appendChild(v);
      }
      box.appendChild(makeEl("div", "sgr-preview-dim"));
    }

    const badgeCls =
      dispState === "blank" || bgMode === "blank"
        ? "sgr-preview-badge is-blank"
        : dispState === "logo"
        ? "sgr-preview-badge is-logo"
        : "sgr-preview-badge";
    const badgeTxt =
      dispState === "blank" || bgMode === "blank"
        ? "BLANK"
        : dispState === "logo"
        ? "LOGO"
        : dispState === "pairing"
        ? "QR CODE"
        : "ON AIR";
    box.appendChild(makeEl("span", badgeCls, badgeTxt));

    let mainText = "";
    let refText = "";
    if (dispState === "blank" || bgMode === "blank") {
      mainText = "";
    } else if (dispState === "logo") {
      mainText = "Church Logo Active";
    } else if (dispState === "pairing") {
      mainText = `Code: ${sessionCode || "----"}`;
    } else if (st.mode === "bible" && st.active_bible) {
      mainText = st.active_bible.text || "";
      refText = `${st.active_bible.book_name || ""} ${st.active_bible.chapter}:${st.active_bible.verse}`;
      if (st.display_bible_bilingual && st.active_bible.companion_text) {
        refText += `  •  ${st.active_bible.companion_book_name || ""} ${st.active_bible.chapter}:${st.active_bible.verse}`;
      }
    } else if (st.active_song && Array.isArray(st.active_song.sections)) {
      const sec = st.active_song.sections.find((s) => s.id === st.active_song.section_id) || st.active_song.sections[0];
      if (sec && Array.isArray(sec.lines)) {
        const idx = st.active_song.line_index || 0;
        const ln = sec.lines[idx];
        if (ln) {
          mainText = ln.text_tamil || ln.text_english || ln.text_tanglish || "";
        }
        refText = `${st.active_song.title || ""}  ·  ${sec.label || ""}`;
      }
    }

    if (mainText) box.appendChild(makeEl("div", "sgr-preview-text", mainText));
    if (refText) box.appendChild(makeEl("div", "sgr-preview-ref", refText));
    wrap.appendChild(box);
    parent.appendChild(wrap);
  }

  function buildBodyList(container) {
    container.innerHTML = "";
    const st = state || {};

    if (activeTab === "slides") {
      const song = st.active_song;
      if (!song || !Array.isArray(song.sections) || song.sections.length === 0) {
        container.appendChild(makeEl("div", "sgr-empty", "No song selected. Open Songs tab to pick one."));
        return;
      }
      song.sections.forEach((sec, idx) => {
        const isLive = st.mode === "song" && sec.id === song.section_id;
        const card = makeEl("button", "sgr-card" + (isLive ? " is-live" : ""));
        card.type = "button";
        const top = makeEl("div", "sgr-card-top");
        top.appendChild(makeEl("span", "sgr-pill", `${idx + 1} · ${sec.label || "S"}`));
        if (isLive) top.appendChild(makeEl("span", "sgr-pill is-live", "ON AIR"));
        card.appendChild(top);
        const lines = (sec.lines || [])
          .map((l) => l.text_tamil || l.text_english || l.text_tanglish || "")
          .filter(Boolean)
          .slice(0, 6)
          .join("\n");
        card.appendChild(makeEl("div", "sgr-card-lines", lines));
        card.addEventListener("click", () => {
          sendCmd("jump_to_section", { section_id: sec.id, line_index: 0 });
        });
        container.appendChild(card);
      });
      return;
    }

    if (activeTab === "songs") {
      if (!songResults.length) {
        container.appendChild(makeEl("div", "sgr-empty", "No matching songs found."));
        return;
      }
      songResults.forEach((s) => {
        const isCur = st.active_song && st.active_song.id === s.id;
        const card = makeEl("button", "sgr-card" + (isCur ? " is-live" : ""));
        card.type = "button";
        const top = makeEl("div", "sgr-card-top");
        top.appendChild(makeEl("span", "sgr-card-title", s.title || "Untitled"));
        const right = document.createElement("span");
        right.style.display = "inline-flex";
        right.style.gap = "5px";
        right.style.alignItems = "center";
        right.style.flexShrink = "0";
        if (typeof s.confidence === "number") {
          right.appendChild(makeEl("span", "sgr-pill" + confClass(s.confidence), `${s.confidence}%`));
        }
        right.appendChild(
          makeEl("span", "sgr-pill", s.language === "en" ? "EN" : s.language === "mixed" ? "TA/EN" : "TA")
        );
        top.appendChild(right);
        card.appendChild(top);
        card.addEventListener("click", () => {
          sendCmd("select_song", { song_id: s.id });
          activeTab = "slides";
          render();
        });
        container.appendChild(card);
      });
      return;
    }

    if (activeTab === "bible") {
      if (!bibleQuery.trim()) {
        container.appendChild(makeEl("div", "sgr-empty", "Type a verse (e.g. John 3:16 or yovan 3 16) to project it."));
        return;
      }
      if (!bibleResults.length) {
        container.appendChild(makeEl("div", "sgr-empty", "No matching Bible verses."));
        return;
      }
      bibleResults.forEach((v) => {
        const card = makeEl("button", "sgr-card");
        card.type = "button";
        const top = makeEl("div", "sgr-card-top");
        top.appendChild(makeEl("span", "sgr-card-title", `${v.book_name || ""} ${v.chapter}:${v.verse}`));
        top.appendChild(makeEl("span", "sgr-pill", v.translation_code || ""));
        card.appendChild(top);
        card.appendChild(makeEl("div", "sgr-card-lines", v.text || ""));
        card.addEventListener("click", () => {
          sendCmd("jump_to_verse", {
            translation: v.translation_code,
            book_number: v.book_number,
            chapter: v.chapter,
            verse: v.verse,
          });
        });
        container.appendChild(card);
      });
      return;
    }

    if (activeTab === "bg") {
      const pool = bgFilter === "all" ? bgItems : bgItems.filter((b) => b.kind === bgFilter);
      const grid = makeEl("div", "sgr-bg-grid");
      const curBg = st.display_bg || "";
      pool.slice(0, 36).forEach((item, idx) => {
        const isLive = Boolean(curBg && item.url && curBg.includes(item.url.split("?")[0]));
        const tile = makeEl("button", "sgr-bg-tile" + (isLive ? " is-live" : ""));
        tile.type = "button";
        if (item.kind === "photo") {
          const img = document.createElement("img");
          img.src = item.url;
          img.alt = "";
          img.loading = "lazy";
          tile.appendChild(img);
        } else {
          const v = document.createElement("video");
          v.src = item.url.includes("#") ? item.url : `${item.url}#t=1.0`;
          v.muted = true;
          v.playsInline = true;
          v.preload = idx < 8 ? "metadata" : "none";
          tile.appendChild(v);
        }
        tile.appendChild(makeEl("span", "sgr-bg-badge", item.kind === "photo" ? "PIC" : "VID"));
        tile.addEventListener("click", () => {
          sendCmd("set_display_style", { display_bg_mode: "normal", display_bg: item.url });
          sendCmd("set_display_state", { state: "active" });
        });
        grid.appendChild(tile);
      });
      container.appendChild(grid);
      return;
    }

    // DECK TAB — full control matching PC Broadcast Deck
    const dispState = st.display_state || "active";
    const bgMode = st.display_bg_mode || "normal";
    const curBus =
      dispState === "blank" || bgMode === "blank"
        ? "blank"
        : dispState === "logo"
        ? "logo"
        : dispState === "pairing"
        ? "qr"
        : "live";

    const busSec = makeEl("div", "sgr-section");
    busSec.appendChild(makeEl("div", "sgr-sec-lbl", "Program Screen"));
    const busRow = makeEl("div", "sgr-bus-row");
    [
      { key: "live", label: "Live", fn: () => { sendCmd("set_display_style", { display_bg_mode: "normal" }); sendCmd("set_display_state", { state: "active" }); } },
      { key: "logo", label: "Logo", fn: () => sendCmd("set_display_state", { state: "logo" }) },
      { key: "blank", label: "Blank", fn: () => sendCmd("set_display_state", { state: "blank" }) },
      { key: "qr", label: "QR", fn: () => sendCmd("set_display_state", { state: "pairing" }) },
    ].forEach((m) => {
      const b = makeEl("button", "sgr-bus-btn" + (curBus === m.key ? " is-active" : ""), m.label);
      b.type = "button";
      b.dataset.bus = m.key;
      b.addEventListener("click", m.fn);
      busRow.appendChild(b);
    });
    busSec.appendChild(busRow);
    container.appendChild(busSec);

    // Output Aspect Ratio
    const ar = st.display_aspect_ratio || "16:9";
    const arSec = makeEl("div", "sgr-section");
    const arLbl = makeEl("div", "sgr-sec-lbl");
    arLbl.appendChild(makeEl("span", "", "Output Ratio"));
    arLbl.appendChild(makeEl("span", "", ar));
    arSec.appendChild(arLbl);
    const arRow = makeEl("div", "sgr-seg-row cols-5");
    ASPECT_RATIOS.forEach((r) => {
      const b = makeEl("button", "sgr-chip" + (ar === r ? " is-active" : ""), r);
      b.type = "button";
      b.addEventListener("click", () => sendCmd("set_display_style", { display_aspect_ratio: r }));
      arRow.appendChild(b);
    });
    arSec.appendChild(arRow);
    container.appendChild(arSec);

    // Video Speed
    const spd = typeof st.display_bg_speed === "number" ? st.display_bg_speed : 1.0;
    const spSec = makeEl("div", "sgr-section");
    const spLbl = makeEl("div", "sgr-sec-lbl");
    spLbl.appendChild(makeEl("span", "", "Video Speed"));
    spLbl.appendChild(makeEl("span", "", `${spd}×`));
    spSec.appendChild(spLbl);
    const spRow = makeEl("div", "sgr-seg-row cols-4");
    SPEED_PRESETS.forEach((pv) => {
      const b = makeEl("button", "sgr-chip" + (Math.abs(spd - pv) < 0.05 ? " is-active" : ""), `${pv}×`);
      b.type = "button";
      b.addEventListener("click", () => sendCmd("set_display_style", { display_bg_speed: pv }));
      spRow.appendChild(b);
    });
    spSec.appendChild(spRow);
    container.appendChild(spSec);

    // Text Color
    const tc = (st.display_text_color_override || "").toUpperCase();
    const colSec = makeEl("div", "sgr-section");
    colSec.appendChild(makeEl("div", "sgr-sec-lbl", "Lyric Text Color"));
    const colRow = makeEl("div", "sgr-swatch-row");
    COLOR_SWATCHES.forEach((sw) => {
      const b = makeEl("button", "sgr-swatch" + (tc === sw.hex ? " is-active" : ""), "");
      b.type = "button";
      b.title = sw.label;
      b.style.background = sw.hex || "conic-gradient(#fff,#ffd166,#7dd3fc,#6ee7b7,#fda4af,#fff)";
      b.addEventListener("click", () => sendCmd("set_display_style", { display_text_color_override: sw.hex }));
      colRow.appendChild(b);
    });
    colSec.appendChild(colRow);
    container.appendChild(colSec);

    // Quick Toggles: Background Mode (Same / Random)
    const bgModeSec = makeEl("div", "sgr-section");
    bgModeSec.appendChild(makeEl("div", "sgr-sec-lbl", "Background Per Song"));
    const bgModeRow = makeEl("div", "sgr-seg-row cols-2");
    const isRand = st.display_bg_mode === "random";
    const sameBtn = makeEl("button", "sgr-chip" + (!isRand ? " is-active" : ""), "Same");
    sameBtn.type = "button";
    sameBtn.addEventListener("click", () => sendCmd("set_display_style", { display_bg_mode: "normal" }));
    const randBtn = makeEl("button", "sgr-chip" + (isRand ? " is-active" : ""), "Random");
    randBtn.type = "button";
    randBtn.addEventListener("click", () => sendCmd("set_display_style", { display_bg_mode: "random" }));
    bgModeRow.appendChild(sameBtn);
    bgModeRow.appendChild(randBtn);
    bgModeSec.appendChild(bgModeRow);
    container.appendChild(bgModeSec);

    // Quick Toggles: Bilingual Bible & Voice Listening & Appearance
    const tgSec = makeEl("div", "sgr-section");
    tgSec.appendChild(makeEl("div", "sgr-sec-lbl", "Live Tools"));
    const tgRow = makeEl("div", "sgr-seg-row cols-2");
    const biBtn = makeEl("button", "sgr-chip" + (st.display_bible_bilingual ? " is-active" : ""), "TA + EN Bible");
    biBtn.type = "button";
    biBtn.addEventListener("click", () =>
      sendCmd("set_display_style", { display_bible_bilingual: !st.display_bible_bilingual })
    );
    const micBtn = makeEl("button", "sgr-chip" + (st.listening ? " is-active" : ""), st.listening ? "Listening…" : "Record / Track");
    micBtn.type = "button";
    micBtn.addEventListener("click", () => sendCmd("set_listening", { listening: !st.listening }));
    tgRow.appendChild(biBtn);
    tgRow.appendChild(micBtn);
    tgSec.appendChild(tgRow);

    const curTheme = window.SangeethamTheme ? window.SangeethamTheme.get() : "dark";
    const thRow = makeEl("div", "sgr-seg-row cols-2");
    [
      ["dark", "Dark"],
      ["light", "Light"],
    ].forEach(([mode, label]) => {
      const b = makeEl("button", "sgr-chip" + (curTheme === mode ? " is-active" : ""), label);
      b.type = "button";
      b.addEventListener("click", () => {
        if (window.SangeethamTheme) window.SangeethamTheme.set(mode);
        render();
      });
      thRow.appendChild(b);
    });
    tgSec.appendChild(thRow);
    container.appendChild(tgSec);
  }

  function renderBodyListOnly() {
    if (!appEl) return;
    const listWrap = appEl.querySelector(".sgr-list-wrap");
    if (listWrap) buildBodyList(listWrap);
  }

  function render() {
    // Only take over /remote once we have a pairing code (keep native pairing screen otherwise!)
    const code = sessionCode || getSessionCode();
    if (!code) return;
    sessionCode = code;

    if (!appEl) {
      appEl = makeEl("div");
      appEl.id = "sg-remote-app";
      document.body.appendChild(appEl);
    }

    // Preserve focused search input across WS snapshot updates
    const focusedCls = document.activeElement && document.activeElement.className;
    if (focusedCls === "sgr-search-input") {
      renderHeader();
      const prevWrap = appEl.querySelector(".sgr-preview-wrap");
      if (prevWrap) {
        const tmp = document.createElement("div");
        renderPreview(tmp);
        prevWrap.replaceWith(tmp.firstChild);
      }
      renderBodyListOnly();
      return;
    }

    appEl.innerHTML = "";
    const theme = window.SangeethamTheme ? window.SangeethamTheme.get() : "dark";
    const st = state || {};
    const isBlank = st.display_state === "blank" || st.display_bg_mode === "blank";

    // Header
    const hdr = makeEl("header", "sgr-header");
    const brand = makeEl("div", "sgr-brand");
    const logo = document.createElement("img");
    logo.src = "/assets/brand/brand-mark.png";
    logo.alt = "Sangeetham";
    brand.appendChild(logo);
    brand.appendChild(makeEl("span", "", "Sangeetham"));
    hdr.appendChild(brand);

    const status = makeEl("div", "sgr-status" + (wsOnline ? " is-online" : ""));
    status.appendChild(makeEl("span", "sgr-status-dot"));
    status.appendChild(makeEl("span", "", wsOnline ? "LIVE" : "SYNC"));
    hdr.appendChild(status);

    const actions = makeEl("div", "sgr-hdr-actions");
    const searchBtn = makeEl("button", "sgr-icon-btn");
    searchBtn.type = "button";
    searchBtn.title = "Universal search (Songs & Bible)";
    searchBtn.setAttribute("aria-label", "Universal search");
    searchBtn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>`;
    searchBtn.addEventListener("click", openUniversalSearch);
    actions.appendChild(searchBtn);
    hdr.appendChild(actions);
    appEl.appendChild(hdr);

    // Live Mini Preview Mirror
    renderPreview(appEl);

    // 5-Tab Bar matching PC Panels
    const tabs = makeEl("nav", "sgr-tabs");
    [
      ["slides", "Slides"],
      ["songs", "Songs"],
      ["bible", "Bible"],
      ["bg", "BG"],
      ["deck", "Deck"],
    ].forEach(([key, label]) => {
      const t = makeEl("button", "sgr-tab" + (activeTab === key ? " is-active" : ""), label);
      t.type = "button";
      t.addEventListener("click", () => {
        activeTab = key;
        render();
      });
      tabs.appendChild(t);
    });
    appEl.appendChild(tabs);

    // Body
    const body = makeEl("main", "sgr-body");
    if (activeTab === "songs") {
      const inp = makeEl("input", "sgr-search-input");
      inp.type = "search";
      inp.placeholder = "Search Tamil, Tanglish, or English…";
      inp.value = songQuery;
      inp.addEventListener("input", (e) => {
        songQuery = e.target.value;
        if (songTimer) clearTimeout(songTimer);
        songTimer = setTimeout(() => loadSongs(songQuery), 160);
      });
      body.appendChild(inp);
    } else if (activeTab === "bible") {
      const row = makeEl("div", "sgr-bible-bar");
      const inp = makeEl("input", "sgr-search-input");
      inp.type = "search";
      inp.placeholder = "John 3:16 or yovan 3 16…";
      inp.value = bibleQuery;
      inp.addEventListener("input", (e) => {
        bibleQuery = e.target.value;
        if (bibleTimer) clearTimeout(bibleTimer);
        bibleTimer = setTimeout(() => loadBible(bibleQuery), 200);
      });
      const biBtn = makeEl("button", "sgr-bi-btn" + (st.display_bible_bilingual ? " is-active" : ""), "TA+EN");
      biBtn.type = "button";
      biBtn.addEventListener("click", () => {
        sendCmd("set_display_style", { display_bible_bilingual: !st.display_bible_bilingual });
      });
      row.appendChild(inp);
      row.appendChild(biBtn);
      body.appendChild(row);
    } else if (activeTab === "bg") {
      const modeRow = makeEl("div", "sgr-seg-row cols-2");
      const isRand = st.display_bg_mode === "random";
      const sameBtn = makeEl("button", "sgr-chip" + (!isRand ? " is-active" : ""), "Same");
      sameBtn.type = "button";
      sameBtn.addEventListener("click", () => sendCmd("set_display_style", { display_bg_mode: "normal" }));
      const randBtn = makeEl("button", "sgr-chip" + (isRand ? " is-active" : ""), "Random");
      randBtn.type = "button";
      randBtn.addEventListener("click", () => sendCmd("set_display_style", { display_bg_mode: "random" }));
      modeRow.appendChild(sameBtn);
      modeRow.appendChild(randBtn);
      body.appendChild(modeRow);

      const row = makeEl("div", "sgr-seg-row cols-3");
      [
        ["all", "All"],
        ["video", "Video"],
        ["photo", "Photo"],
      ].forEach(([k, l]) => {
        const b = makeEl("button", "sgr-chip" + (bgFilter === k ? " is-active" : ""), l);
        b.type = "button";
        b.addEventListener("click", () => {
          bgFilter = k;
          render();
        });
        row.appendChild(b);
      });
      body.appendChild(row);
    }

    const listWrap = makeEl("div", "sgr-list-wrap");
    listWrap.style.display = "flex";
    listWrap.style.flexDirection = "column";
    listWrap.style.gap = "8px";
    buildBodyList(listWrap);
    body.appendChild(listWrap);
    appEl.appendChild(body);

    // Sticky Bottom Broadcast Paddle
    const foot = makeEl("footer", "sgr-footer");
    const prev = makeEl("button", "sgr-pad-prev", "‹ Prev");
    prev.type = "button";
    prev.addEventListener("click", () => sendCmd("prev_line", {}));

    const next = makeEl("button", "sgr-pad-next", "Next ›");
    next.type = "button";
    next.addEventListener("click", () => sendCmd("next_line", {}));

    const live = makeEl("button", "sgr-pad-live" + (isBlank ? " is-blank" : ""), isBlank ? "Live" : "Blank");
    live.type = "button";
    live.addEventListener("click", () => {
      if (isBlank) {
        sendCmd("set_display_style", { display_bg_mode: "normal" });
        sendCmd("set_display_state", { state: "active" });
      } else {
        sendCmd("set_display_state", { state: "blank" });
      }
    });

    foot.appendChild(prev);
    foot.appendChild(next);
    foot.appendChild(live);
    appEl.appendChild(foot);
  }

  function closeUniversalSearch() {
    usearchOpen = false;
    const old = document.getElementById("sgr-usearch-backdrop");
    if (old) old.remove();
  }

  function renderUniversalSearchResults() {
    const list = document.getElementById("sgr-usearch-list");
    if (!list) return;
    list.innerHTML = "";
    if (!usearchQuery.trim()) {
      list.appendChild(makeEl("div", "sgr-empty", "Type any Tamil, Tanglish, English song or Bible verse (e.g. yesuve, John 3:16)."));
      return;
    }
    if (usearchSongs.length > 0) {
      list.appendChild(makeEl("div", "sgr-usearch-grp", `Songs (${usearchSongs.length})`));
      usearchSongs.forEach((s) => {
        const card = makeEl("button", "sgr-card");
        card.type = "button";
        const top = makeEl("div", "sgr-card-top");
        top.appendChild(makeEl("span", "sgr-card-title", s.title || "Untitled"));
        const right = document.createElement("span");
        right.style.display = "inline-flex";
        right.style.gap = "5px";
        right.style.alignItems = "center";
        right.style.flexShrink = "0";
        if (typeof s.confidence === "number") {
          right.appendChild(makeEl("span", "sgr-pill" + confClass(s.confidence), `${s.confidence}%`));
        }
        right.appendChild(makeEl("span", "sgr-pill", s.language === "en" ? "EN" : s.language === "mixed" ? "TA/EN" : "TA"));
        top.appendChild(right);
        card.appendChild(top);
        card.addEventListener("click", () => {
          sendCmd("select_song", { song_id: s.id });
          closeUniversalSearch();
          activeTab = "slides";
          render();
        });
        list.appendChild(card);
      });
    }
    if (usearchBible.length > 0) {
      list.appendChild(makeEl("div", "sgr-usearch-grp", `Bible (${usearchBible.length})`));
      usearchBible.forEach((v) => {
        const card = makeEl("button", "sgr-card");
        card.type = "button";
        const top = makeEl("div", "sgr-card-top");
        top.appendChild(makeEl("span", "sgr-card-title", `${v.book_name || ""} ${v.chapter}:${v.verse}`));
        top.appendChild(makeEl("span", "sgr-pill", v.translation_code || ""));
        card.appendChild(top);
        card.appendChild(makeEl("div", "sgr-card-lines", v.text || ""));
        card.addEventListener("click", () => {
          sendCmd("jump_to_verse", {
            translation: v.translation_code,
            book_number: v.book_number,
            chapter: v.chapter,
            verse: v.verse,
          });
          closeUniversalSearch();
        });
        list.appendChild(card);
      });
    }
    if (!usearchSongs.length && !usearchBible.length) {
      list.appendChild(makeEl("div", "sgr-empty", "No matching songs or Bible verses."));
    }
  }

  async function runUniversalSearch(q) {
    usearchQuery = q;
    const trimmed = (q || "").trim();
    if (!trimmed) {
      usearchSongs = [];
      usearchBible = [];
      renderUniversalSearchResults();
      return;
    }
    try {
      const [sRes, bRes] = await Promise.all([
        fetch(`/api/v1/songs?q=${encodeURIComponent(trimmed)}&limit=15`),
        fetch(`/api/v1/bible/search?q=${encodeURIComponent(trimmed)}&limit=10`),
      ]);
      usearchSongs = sRes.ok ? ((await sRes.json()).items || []) : [];
      usearchBible = bRes.ok ? ((await bRes.json()).items || []) : [];
      renderUniversalSearchResults();
    } catch {}
  }

  function openUniversalSearch() {
    closeUniversalSearch();
    usearchOpen = true;
    const bd = makeEl("div");
    bd.id = "sgr-usearch-backdrop";
    bd.setAttribute("role", "dialog");
    bd.setAttribute("aria-modal", "true");
    bd.setAttribute("aria-label", "Universal search");

    const top = makeEl("div", "sgr-usearch-top");
    const inp = makeEl("input", "sgr-search-input");
    inp.type = "search";
    inp.placeholder = "Search songs (Tamil/Tanglish/EN) or Bible…";
    inp.value = usearchQuery;
    inp.addEventListener("input", (e) => {
      if (usearchTimer) clearTimeout(usearchTimer);
      usearchTimer = setTimeout(() => runUniversalSearch(e.target.value), 160);
    });
    const closeBtn = makeEl("button", "sgr-icon-btn", "×");
    closeBtn.type = "button";
    closeBtn.style.fontSize = "20px";
    closeBtn.setAttribute("aria-label", "Close search");
    closeBtn.addEventListener("click", closeUniversalSearch);
    top.appendChild(inp);
    top.appendChild(closeBtn);

    const list = makeEl("div", "sgr-usearch-list");
    list.id = "sgr-usearch-list";
    bd.appendChild(top);
    bd.appendChild(list);
    document.body.appendChild(bd);
    renderUniversalSearchResults();
    setTimeout(() => inp.focus(), 40);
  }

  function boot() {
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && usearchOpen) closeUniversalSearch();
    });
    loadInitial().then(() => {
      connectWs();
      render();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();

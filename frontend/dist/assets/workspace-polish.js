(function () {
  let latestState = null;
  let latestTelemetry = null;
  let searchScoreMap = new Map(); // normalized title -> confidence %
  let searchSnippetMap = new Map(); // normalized title -> matched_line
  let lastQueryFetched = "";
  let searchTimer = null;
  let bgLazyObs = null;

  function normKey(s) {
    return String(s || "")
      .toLowerCase()
      .replace(/[^\p{L}\p{N}\s]+/gu, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function confClass(pct) {
    if (pct >= 85) return " is-high";
    if (pct >= 65) return " is-mid";
    return "";
  }

  function findConfidenceForTitle(title) {
    const key = normKey(title);
    if (!key) return null;
    if (searchScoreMap.has(key)) return searchScoreMap.get(key);
    for (const [k, v] of searchScoreMap.entries()) {
      if (k.startsWith(key) || key.startsWith(k)) return v;
    }
    return null;
  }

  function findMatchedSnippetForTitle(title) {
    const key = normKey(title);
    if (!key) return null;
    if (searchSnippetMap.has(key)) return searchSnippetMap.get(key);
    for (const [k, v] of searchSnippetMap.entries()) {
      if (k.startsWith(key) || key.startsWith(k)) return v;
    }
    return null;
  }

  function applyConfidenceBadges() {
    // 1. Inline Library Search Dropdown
    document.querySelectorAll(".app-search-dd-row").forEach((row) => {
      const titleEl = row.querySelector("span:first-child") || row;
      const title = (titleEl.childNodes[0] && titleEl.childNodes[0].textContent || titleEl.textContent || "").trim();
      const existing = row.querySelector(".sg-conf-pill");
      const existingSnip = row.querySelector(".sg-search-snippet");
      const pct = lastQueryFetched ? findConfidenceForTitle(title) : null;
      const snip = lastQueryFetched ? findMatchedSnippetForTitle(title) : null;
      if (pct === null) {
        if (existing) existing.remove();
        if (existingSnip) existingSnip.remove();
        return;
      }
      if (snip && !existingSnip && titleEl && titleEl.tagName === "SPAN") {
        const sEl = document.createElement("span");
        sEl.className = "sg-search-snippet";
        sEl.textContent = snip;
        sEl.title = snip;
        titleEl.appendChild(sEl);
      } else if (existingSnip) {
        if (snip) existingSnip.textContent = snip;
        else existingSnip.remove();
      }
      if (existing) {
        const nextTxt = `${pct}%`;
        if (existing.textContent !== nextTxt) existing.textContent = nextTxt;
        const nextCls = "sg-conf-pill" + confClass(pct);
        if (existing.className !== nextCls) existing.className = nextCls;
        return;
      }
      const pill = document.createElement("span");
      pill.className = "sg-conf-pill" + confClass(pct);
      pill.textContent = `${pct}%`;
      pill.title = `Match confidence: ${pct}%`;
      row.appendChild(pill);
    });

    // 2. Ctrl+K Quick Jump Palette
    document.querySelectorAll(".ws-palette-row").forEach((row) => {
      const rowHead = row.querySelector("div");
      if (!rowHead) return;
      const titleEl = rowHead.querySelector("span");
      const title = titleEl ? titleEl.textContent.trim() : "";
      const rightBox = rowHead.querySelector("div") || rowHead;
      const existing = row.querySelector(".sg-conf-pill");
      const pct = lastQueryFetched ? findConfidenceForTitle(title) : null;
      if (pct === null) {
        if (existing) existing.remove();
        return;
      }
      if (existing) {
        const nextTxt = `${pct}%`;
        if (existing.textContent !== nextTxt) existing.textContent = nextTxt;
        const nextCls = "sg-conf-pill" + confClass(pct);
        if (existing.className !== nextCls) existing.className = nextCls;
        return;
      }
      const pill = document.createElement("span");
      pill.className = "sg-conf-pill" + confClass(pct);
      pill.textContent = `${pct}%`;
      pill.title = `Match confidence: ${pct}%`;
      rightBox.insertBefore(pill, rightBox.firstChild);
    });
  }

  let searchAbort = null;

  function scheduleSearchFetch(query) {
    const q = (query || "").trim();
    if (!q) {
      if (searchAbort) { searchAbort.abort(); searchAbort = null; }
      lastQueryFetched = "";
      searchScoreMap.clear();
      searchSnippetMap.clear();
      applyConfidenceBadges();
      return;
    }
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      if (searchAbort) searchAbort.abort();
      searchAbort = new AbortController();
      try {
        const res = await fetch(`/api/v1/songs?q=${encodeURIComponent(q)}&limit=25`, {
          signal: searchAbort.signal,
        });
        if (!res.ok) return;
        const data = await res.json();
        const nextMap = new Map();
        const nextSnip = new Map();
        (data.items || []).forEach((it) => {
          const k = normKey(it.title);
          if (typeof it.confidence === "number") {
            nextMap.set(k, it.confidence);
          }
          if (it.matched_line) {
            nextSnip.set(k, String(it.matched_line));
          }
        });
        lastQueryFetched = q;
        searchScoreMap = nextMap;
        searchSnippetMap = nextSnip;
        applyConfidenceBadges();
      } catch {}
    }, 120);
  }

  function bindSearchInputs() {
    document.addEventListener("input", (e) => {
      const t = e.target;
      if (!t || !t.matches) return;
      if (t.matches(".app-search-input, .ws-palette-input")) {
        scheduleSearchFetch(t.value);
      }
    }, true);
    document.addEventListener("focusin", (e) => {
      const t = e.target;
      if (t && t.matches && t.matches(".app-search-input, .ws-palette-input") && t.value.trim()) {
        scheduleSearchFetch(t.value);
      }
    }, true);
  }

  // ---------------------------------------------------------------------------
  // 2. Bilingual Bible (TA + EN) toggle & projector companion verse overlay
  // ---------------------------------------------------------------------------
  async function toggleBilingualBible() {
    const cur = Boolean(latestState && latestState.display_bible_bilingual);
    const nextVal = !cur;
    try {
      await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "operator",
          command: "set_display_style",
          payload: { display_bible_bilingual: nextVal },
        }),
      });
      if (latestState) latestState.display_bible_bilingual = nextVal;
      await fetchState();
      syncBilingualUI();
    } catch {}
  }

  function mountBilingualButton() {
    const path = (window.location.pathname || "").toLowerCase();
    if (path.startsWith("/display") || path.startsWith("/remote") || path.startsWith("/stage") || path.startsWith("/lower-third")) {
      return;
    }
    const slidesPanel = document.querySelector('[data-tour="panel-slides"]');
    if (!slidesPanel) return;
    const head = slidesPanel.querySelector("header.dw-panel-head, .dw-panel-head");
    if (!head || head.querySelector(".sg-bilingual-btn")) return;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sg-bilingual-btn";
    btn.textContent = "TA + EN";
    btn.title = "Show both Tamil and English Bible verses together on screen";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleBilingualBible();
    });

    const rightWrap = head.querySelector(".sg-slides-head-right");
    if (rightWrap) {
      rightWrap.insertBefore(btn, rightWrap.firstChild);
    } else {
      head.appendChild(btn);
    }
    syncBilingualUI();
  }

  function renderBibleCompanionOnCanvases() {
    const st = latestState;
    const active = Boolean(
      st &&
      st.mode === "bible" &&
      st.display_state === "active" &&
      st.display_bible_bilingual &&
      st.active_bible &&
      st.active_bible.companion_text
    );

    document.querySelectorAll(".display-canvas").forEach((canvas) => {
      const existing = canvas.querySelector(".sg-bible-companion");
      if (!active) {
        if (existing) existing.remove();
        return;
      }
      const b = st.active_bible;
      const refStr = `${b.companion_book_name || b.book_name} ${b.chapter}:${b.verse}`;
      // Locate the foreground text wrapper (z-index: 2)
      const contentWrap = [...canvas.children].find(
        (ch) => ch.tagName === "DIV" && ch.style.zIndex === "2"
      ) || canvas;

      if (existing) {
        const tEl = existing.querySelector(".sg-bible-companion-text");
        const rEl = existing.querySelector(".sg-bible-companion-ref");
        if (tEl && tEl.textContent !== b.companion_text) tEl.textContent = b.companion_text;
        if (rEl && rEl.textContent !== refStr) rEl.textContent = refStr;
        return;
      }

      const wrap = document.createElement("div");
      wrap.className = "sg-bible-companion";
      const txt = document.createElement("div");
      txt.className = "sg-bible-companion-text";
      txt.textContent = b.companion_text;
      const ref = document.createElement("div");
      ref.className = "sg-bible-companion-ref";
      ref.textContent = refStr;
      wrap.appendChild(txt);
      wrap.appendChild(ref);
      if (contentWrap !== canvas) {
        contentWrap.style.display = "flex";
        contentWrap.style.flexDirection = "column";
        contentWrap.style.alignItems = "center";
      } else {
        canvas.style.display = "flex";
        canvas.style.flexDirection = "column";
        canvas.style.alignItems = "center";
        canvas.style.justifyContent = "center";
      }
      contentWrap.appendChild(wrap);
    });
  }

  function syncBilingualUI() {
    const on = Boolean(latestState && latestState.display_bible_bilingual);
    document.querySelectorAll(".sg-bilingual-btn").forEach((b) => {
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", String(on));
    });
    renderBibleCompanionOnCanvases();
  }

  // ---------------------------------------------------------------------------
  // 3. Reworked Efficient Backgrounds Panel (Same / Random + lazy videos + LIVE + +Pic)
  // ---------------------------------------------------------------------------
  function hideLinesPerSlideSetting() {
    document.querySelectorAll(".vss-row").forEach((row) => {
      const txt = (row.textContent || "").toLowerCase();
      if (txt.includes("lines per slide")) {
        if (row.style.display !== "none") row.style.display = "none";
      }
    });
  }

  async function setBgMode(mode) {
    try {
      await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "operator",
          command: "set_display_style",
          payload: { display_bg_mode: mode },
        }),
      });
      if (latestState) latestState.display_bg_mode = mode;
      enhanceBackgroundsPanel();
    } catch {}
  }

  let bgItemsCache = [];
  let bgFilterKind = "all"; // all | video | photo
  let bgFetching = false;
  let bgLoadedOnce = false;

  async function loadBgItems(force) {
    if (bgFetching) return;
    if (bgLoadedOnce && !force) return;
    bgFetching = true;
    try {
      const res = await fetch("/api/v1/backgrounds");
      if (res.ok) {
        const data = await res.json();
        bgItemsCache = Array.isArray(data.items) ? data.items : [];
        bgLoadedOnce = true;
        renderBgDeckGrid();
      }
    } catch {}
    bgFetching = false;
  }

  async function selectBackgroundUrl(url) {
    try {
      await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "operator",
          command: "set_display_style",
          payload: { display_bg: url, display_bg_mode: "normal" },
        }),
      });
      await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "operator",
          command: "set_display_state",
          payload: { state: "active" },
        }),
      });
      if (latestState) {
        latestState.display_bg = url;
        latestState.display_bg_mode = "normal";
      }
      renderBgDeckGrid();
    } catch {}
  }

  async function shuffleBackground() {
    const pool = bgItemsCache.filter((it) =>
      bgFilterKind === "all" ? true : it.kind === bgFilterKind
    );
    if (!pool.length) return;
    const cur = ((latestState && latestState.display_bg) || "").split("?")[0];
    const choices = pool.length > 1 ? pool.filter((it) => it.url.split("?")[0] !== cur) : pool;
    const pick = choices[Math.floor(Math.random() * choices.length)];
    if (pick && pick.url) await selectBackgroundUrl(pick.url);
  }

  function renderBgDeckGrid() {
    const deck = document.querySelector(".sg-bg-deck");
    if (!deck) return;
    const grid = deck.querySelector(".sg-bg-grid");
    if (!grid) return;

    const curMode = (latestState && latestState.display_bg_mode) === "random" ? "random" : "normal";
    deck.querySelectorAll(".sg-bg-mode-pill").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.bgMode === curMode);
    });
    deck.querySelectorAll(".sg-bg-seg-btn").forEach((b) => {
      b.classList.toggle("is-active", b.dataset.filter === bgFilterKind);
    });

    const activeUrl = ((latestState && latestState.display_bg) || "").split("?")[0];
    const filtered = bgItemsCache.filter((it) =>
      bgFilterKind === "all" ? true : it.kind === bgFilterKind
    );

    const countEl = deck.querySelector(".sg-bg-count");
    if (countEl) countEl.textContent = String(filtered.length);

    const sig = `${bgFilterKind}|${activeUrl}|${filtered.map((f) => f.id).join(",")}`;
    if (grid.dataset.sig === sig) return;
    grid.dataset.sig = sig;

    grid.innerHTML = "";
    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "sg-bg-empty";
      empty.textContent = bgLoadedOnce ? "No backgrounds here." : "Loading…";
      grid.appendChild(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    filtered.forEach((item, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const cleanUrl = (item.url || "").split("?")[0];
      const isLive = Boolean(activeUrl && cleanUrl && cleanUrl === activeUrl);
      btn.className = "sg-bg-card" + (isLive ? " is-live" : "");
      btn.title = item.filename || "Set background";

      const img = document.createElement("img");
      img.alt = "";
      img.loading = idx < 8 ? "eager" : "lazy";
      img.decoding = "async";
      img.src = item.kind === "video"
        ? `/api/v1/backgrounds/thumb?url=${encodeURIComponent(cleanUrl)}`
        : cleanUrl;
      img.addEventListener("error", () => {
        btn.classList.add("is-fallback");
        img.remove();
      }, { once: true });
      btn.appendChild(img);

      if (item.kind === "video") {
        const badge = document.createElement("span");
        badge.className = "sg-bg-kind";
        badge.textContent = "VID";
        btn.appendChild(badge);
      }
      if (isLive) {
        const live = document.createElement("span");
        live.className = "sg-bg-live-dot";
        live.title = "Active background";
        btn.appendChild(live);
      }
      btn.addEventListener("click", () => selectBackgroundUrl(item.url));
      frag.appendChild(btn);
    });
    grid.appendChild(frag);
  }

  function enhanceBackgroundsPanel() {
    hideLinesPerSlideSetting();
    const panel = document.querySelector('[data-tour="panel-backgrounds"]');
    if (!panel) return;
    const body = panel.querySelector(".dw-panel-body");
    if (!body) return;

    // Remove legacy clutter injected by previous version if present
    body.querySelectorAll(".sg-bg-mode-bar").forEach((n) => n.remove());

    let deck = body.querySelector(".sg-bg-deck");
    if (!deck) {
      deck = document.createElement("div");
      deck.className = "sg-bg-deck";

      // Row 1: Compact single toolbar (All | Vid | Pic) + Upload + Shuffle icons
      const top = document.createElement("div");
      top.className = "sg-bg-toolbar";

      const seg = document.createElement("div");
      seg.className = "sg-bg-seg";
      [
        ["all", "All"],
        ["video", "Vid"],
        ["photo", "Pic"],
      ].forEach(([val, lbl]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "sg-bg-seg-btn";
        b.dataset.filter = val;
        b.textContent = lbl;
        b.addEventListener("click", () => {
          bgFilterKind = val;
          renderBgDeckGrid();
        });
        seg.appendChild(b);
      });
      top.appendChild(seg);

      const acts = document.createElement("div");
      acts.className = "sg-bg-acts";

      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = "image/*";
      inp.style.display = "none";
      inp.addEventListener("change", async (e) => {
        const f = e.target.files && e.target.files[0];
        e.target.value = "";
        if (!f) return;
        const fd = new FormData();
        fd.append("file", f);
        try {
          const r = await fetch("/api/v1/backgrounds/upload-photo", { method: "POST", body: fd });
          if (r.ok) loadBgItems(true);
        } catch {}
      });

      const addBtn = document.createElement("button");
      addBtn.type = "button";
      addBtn.className = "sg-bg-ico";
      addBtn.title = "Add photo background";
      addBtn.setAttribute("aria-label", "Add photo background");
      addBtn.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>`;
      addBtn.addEventListener("click", () => inp.click());

      const shufBtn = document.createElement("button");
      shufBtn.type = "button";
      shufBtn.className = "sg-bg-ico";
      shufBtn.title = "Pick random background";
      shufBtn.setAttribute("aria-label", "Pick random background");
      shufBtn.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/></svg>`;
      shufBtn.addEventListener("click", shuffleBackground);

      acts.appendChild(inp);
      acts.appendChild(addBtn);
      acts.appendChild(shufBtn);
      top.appendChild(acts);
      deck.appendChild(top);

      // Row 2: Ultra-slim mode bar (Same | Random per song) + subtle count
      const sub = document.createElement("div");
      sub.className = "sg-bg-sub";
      const modeWrap = document.createElement("div");
      modeWrap.className = "sg-bg-mode-pills";
      [
        ["normal", "Same"],
        ["random", "Random"],
      ].forEach(([m, lbl]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "sg-bg-mode-pill";
        b.dataset.bgMode = m;
        b.textContent = lbl;
        b.title = m === "random" ? "Pick a new background for each song" : "Keep the same background";
        b.addEventListener("click", () => setBgMode(m));
        modeWrap.appendChild(b);
      });
      sub.appendChild(modeWrap);
      const count = document.createElement("span");
      count.className = "sg-bg-count";
      sub.appendChild(count);
      deck.appendChild(sub);

      // Row 3: Maximized 2-column thumbnail grid
      const grid = document.createElement("div");
      grid.className = "sg-bg-grid";
      deck.appendChild(grid);

      body.classList.add("sg-has-bg-deck");
      body.appendChild(deck);
      loadBgItems(false);
    }
    renderBgDeckGrid();
  }

  function syncAiStatusPill() {
    const p = (window.location.pathname || "").toLowerCase();
    if (p.startsWith("/display") || p.startsWith("/stage") || p.startsWith("/lower-third") || p.startsWith("/remote")) {
      const old = document.querySelector(".sg-ai-pill");
      if (old) old.remove();
      return;
    }
    let pill = document.querySelector(".sg-ai-pill");
    const helpBtn = [...document.querySelectorAll("header button, nav button, .vs-menubar button")].find(
      (b) => (b.textContent || "").trim() === "Help"
    );
    const bar = helpBtn && helpBtn.parentElement;
    if (!pill) {
      pill = document.createElement("div");
      pill.className = "sg-ai-pill";
      pill.innerHTML = `<span class="sg-ai-dot" aria-hidden="true"></span><span class="sg-ai-txt"></span>`;
      if (bar) {
        bar.appendChild(pill);
      } else {
        document.body.appendChild(pill);
      }
    } else if (bar && pill.parentElement !== bar) {
      bar.appendChild(pill);
    }
    const es = (latestState && latestState.engine_status) || {};
    const backend = String(es.backend || "manual").toLowerCase();
    const model = es.model ? String(es.model) : "";
    const listening = Boolean(latestState && latestState.listening);
    const configured = Boolean(es.configured);
    let label = "Manual";
    if (backend.includes("sarvam")) {
      label = model ? `Sarvam · ${model}` : "Sarvam AI";
    } else if (backend !== "manual" && backend !== "") {
      label = model ? `Local · ${model}` : backend;
    }
    if (listening && backend !== "manual") {
      label += " · Listening";
    }
    pill.classList.toggle("is-active", listening && backend !== "manual");
    pill.classList.toggle("is-ready", !listening && configured && backend !== "manual");
    pill.classList.toggle("is-warn", !configured && backend !== "manual");
    const txtEl = pill.querySelector(".sg-ai-txt");
    if (txtEl && txtEl.textContent !== label) txtEl.textContent = label;
    pill.title = configured
      ? (listening ? `Active AI engine: ${label}` : `Configured AI engine: ${label} (standby)`)
      : "AI voice recognition not configured (Manual mode)";
  }

  async function toggleAutoSwitchLock() {
    const cur = Boolean(latestState && latestState.auto_switch_locked);
    const nextVal = !cur;
    try {
      await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "operator",
          command: "set_auto_switch_lock",
          payload: { locked: nextVal },
        }),
      });
      if (latestState) latestState.auto_switch_locked = nextVal;
      syncLockButtonUI();
    } catch {}
  }

  function syncLockButtonUI() {
    const locked = Boolean(latestState && latestState.auto_switch_locked);
    const btn = document.querySelector(".sg-lock-btn");
    if (!btn) return;
    btn.classList.toggle("is-locked", locked);
    btn.setAttribute("aria-pressed", String(locked));
    btn.textContent = locked ? "Locked" : "Lock";
    btn.title = locked
      ? "Locked to current song/chapter (click to allow auto-switching)"
      : "Lock voice recognition to the current song/chapter";
  }

  function mountLockButton() {
    const p = (window.location.pathname || "").toLowerCase();
    if (p.startsWith("/display") || p.startsWith("/stage") || p.startsWith("/lower-third") || p.startsWith("/remote")) {
      return;
    }
    const aiPill = document.querySelector(".sg-ai-pill");
    if (!aiPill || !aiPill.parentElement) return;
    if (document.querySelector(".sg-lock-btn")) {
      syncLockButtonUI();
      return;
    }
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sg-lock-btn";
    btn.textContent = "Lock";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleAutoSwitchLock();
    });
    aiPill.insertAdjacentElement("afterend", btn);
    syncLockButtonUI();
    mountAiTranscriptPill();
  }

  function syncAiTranscriptUI() {
    const el = document.querySelector(".sg-ai-transcript");
    if (!el) return;
    const listening = Boolean(latestState && latestState.listening);
    const t = latestTelemetry || {};
    const heard = String(t.last_transcript || "").trim();
    const combined = String(t.last_combined || "").trim();
    const conf = typeof t.last_confidence === "number" ? Math.round(t.last_confidence * 100) : null;
    const action = String(t.last_action || "").trim();
    const err = String(t.last_error || "").trim();

    el.style.display = "inline-flex";
    el.classList.toggle("is-listening", listening);
    el.classList.toggle("is-error", Boolean(err));

    const txtEl = el.querySelector(".sg-ait-txt");
    const metaEl = el.querySelector(".sg-ait-meta");
    if (err) {
      if (txtEl) txtEl.textContent = err.slice(0, 60);
      if (metaEl) metaEl.textContent = "ERR";
      el.title = err;
      return;
    }
    if (heard) {
      const displayPhrase = (combined && combined.length > heard.length) ? combined : heard;
      if (txtEl) txtEl.textContent = `“${displayPhrase}”`;
      const metaParts = [];
      if (conf !== null) metaParts.push(`${conf}%`);
      if (action) metaParts.push(action.replace(/_/g, " "));
      if (metaEl) metaEl.textContent = metaParts.join(" · ");
      el.title = `Latest: ${heard}` + (combined && combined !== heard ? `\nCombined: ${combined}` : "") + (metaParts.length ? `\nResult: ${metaParts.join(" · ")}` : "");
    } else if (listening) {
      if (txtEl) txtEl.textContent = "Listening for voice…";
      if (metaEl) metaEl.textContent = "";
      el.title = "Microphone is active — waiting for speech or singing";
    } else {
      if (txtEl) txtEl.textContent = "Heard: —";
      if (metaEl) metaEl.textContent = "";
      el.title = "Shows what the AI hears in real time when Record is active";
    }
  }

  function mountAiTranscriptPill() {
    const p = (window.location.pathname || "").toLowerCase();
    if (p.startsWith("/display") || p.startsWith("/stage") || p.startsWith("/lower-third") || p.startsWith("/remote")) {
      return;
    }
    const anchor = document.querySelector(".sg-lock-btn") || document.querySelector(".sg-ai-pill");
    if (!anchor || !anchor.parentElement) return;
    if (document.querySelector(".sg-ai-transcript")) {
      syncAiTranscriptUI();
      return;
    }
    const pill = document.createElement("div");
    pill.className = "sg-ai-transcript";
    pill.setAttribute("role", "status");
    pill.setAttribute("aria-live", "polite");
    pill.style.display = "none";
    pill.innerHTML = `<span class="sg-ait-txt"></span><span class="sg-ait-meta"></span>`;
    anchor.insertAdjacentElement("afterend", pill);
    syncAiTranscriptUI();
  }

  async function fetchState() {
    try {
      const res = await fetch("/api/v1/state");
      if (res.ok) {
        latestState = await res.json();
        syncBilingualUI();
        syncRecognitionModeUI();
        syncAiStatusPill();
        mountLockButton();
        syncLockButtonUI();
        mountAiTranscriptPill();
        syncAiTranscriptUI();
        enhanceBackgroundsPanel();
      }
      const ares = await fetch("/api/v1/audio/status");
      if (ares.ok) {
        latestTelemetry = await ares.json();
        syncAiTranscriptUI();
      }
    } catch {}
  }

  function connectWs() {
    const path = (window.location.pathname || "").toLowerCase();
    if (path.startsWith("/remote")) return;
    const role = path.startsWith("/display") || path.startsWith("/stage") || path.startsWith("/lower-third")
      ? "display"
      : "operator";
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    let ws;
    try {
      ws = new WebSocket(`${proto}//${window.location.host}/ws?role=${role}`);
    } catch {
      return;
    }
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg && msg.type === "state_snapshot") {
          latestState = msg;
          syncBilingualUI();
          syncRecognitionModeUI();
          syncAiStatusPill();
          mountLockButton();
          syncLockButtonUI();
          mountAiTranscriptPill();
          syncAiTranscriptUI();
          enhanceBackgroundsPanel();
        } else if (msg && msg.type === "telemetry") {
          latestTelemetry = msg;
          syncAiTranscriptUI();
        }
      } catch {}
    };
    ws.onclose = () => setTimeout(connectWs, 2500);
  }

  // -------------------------------------------------------------------------
  // 4. Global Download Progress Bar (intercepts download fetch calls)
  // -------------------------------------------------------------------------
  let dlDockEl = null;

  function ensureDlDock() {
    if (dlDockEl && document.body.contains(dlDockEl)) return dlDockEl;
    dlDockEl = document.createElement("div");
    dlDockEl.className = "sg-dl-dock";
    dlDockEl.setAttribute("role", "status");
    dlDockEl.setAttribute("aria-live", "polite");
    document.body.appendChild(dlDockEl);
    return dlDockEl;
  }

  function describeDownload(url) {
    const u = String(url || "").toLowerCase();
    if (u.includes("/updates/install")) return "Downloading Sangeetham update…";
    if (u.includes("/songs/download-catalog")) return "Downloading song catalog…";
    if (u.includes("/bible/download")) return "Downloading Bible translation…";
    if (u.includes("/fonts/download")) return "Downloading Tamil font…";
    if (u.includes("/export")) return "Preparing export…";
    return "Downloading…";
  }

  function isDownloadUrl(url) {
    const u = String(url || "").toLowerCase();
    return (
      u.includes("/api/v1/updates/install") ||
      u.includes("/api/v1/songs/download-catalog") ||
      u.includes("/api/v1/bible/download") ||
      u.includes("/api/v1/fonts/download") ||
      /\/api\/v1\/[^?]*download/.test(u)
    );
  }

  function createDlCard(label) {
    const dock = ensureDlDock();
    const card = document.createElement("div");
    card.className = "sg-dl-card is-indeterminate";
    card.innerHTML =
      `<div class="sg-dl-head">` +
      `<span class="sg-dl-label"></span>` +
      `<span class="sg-dl-status">In progress</span>` +
      `</div>` +
      `<div class="sg-dl-track"><div class="sg-dl-fill"></div></div>`;
    card.querySelector(".sg-dl-label").textContent = label;
    dock.appendChild(card);

    const statusEl = card.querySelector(".sg-dl-status");
    const fillEl = card.querySelector(".sg-dl-fill");

    return {
      setProgress(pct) {
        if (typeof pct === "number" && Number.isFinite(pct)) {
          const clamped = Math.max(2, Math.min(100, Math.round(pct)));
          card.classList.remove("is-indeterminate");
          fillEl.style.width = `${clamped}%`;
          statusEl.textContent = `${clamped}%`;
        }
      },
      finish(ok, msg) {
        card.classList.remove("is-indeterminate");
        card.classList.add(ok ? "is-done" : "is-error");
        statusEl.textContent = msg || (ok ? "Done" : "Failed");
        setTimeout(() => {
          card.classList.add("is-closing");
          setTimeout(() => card.remove(), 180);
        }, ok ? 2600 : 4200);
      },
    };
  }

  function installDownloadProgressHook() {
    if (window.__sgDlHookInstalled || typeof window.fetch !== "function") return;
    window.__sgDlHookInstalled = true;
    const origFetch = window.fetch.bind(window);
    window.fetch = async function (input, init) {
      const url = typeof input === "string" ? input : (input && input.url) || "";
      if (!isDownloadUrl(url)) {
        return origFetch(input, init);
      }
      const tracker = createDlCard(describeDownload(url));
      try {
        const res = await origFetch(input, init);
        if (!res.ok) {
          tracker.finish(false, "Failed");
          return res;
        }
        const total = Number(res.headers.get("Content-Length") || 0);
        if (total > 1024 && res.body && typeof res.body.getReader === "function") {
          const clone = res.clone();
          const reader = clone.body.getReader();
          let loaded = 0;
          (async () => {
            try {
              while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                loaded += value ? value.byteLength : 0;
                tracker.setProgress((loaded / total) * 100);
              }
              tracker.finish(true, "Done");
            } catch {
              tracker.finish(true, "Done");
            }
          })();
        } else {
          tracker.finish(true, "Done");
        }
        if (url.toLowerCase().includes("/updates/install")) {
          res.clone().json().then((d) => {
            if (d && d.ok && d.staged) {
              openRestartUpdateModal(d.message);
            }
          }).catch(() => {});
        }
        return res;
      } catch (err) {
        tracker.finish(false, "Network error");
        throw err;
      }
    };
  }

  // -------------------------------------------------------------------------
  // 5. Smooth Settings Modal Close Animation
  // -------------------------------------------------------------------------
  function installSettingsExitAnimation() {
    if (window.__sgSettingsAnimInstalled) return;
    window.__sgSettingsAnimInstalled = true;
    let bypass = false;

    function animateClose(backdrop, trigger) {
      if (!backdrop || backdrop.classList.contains("is-closing")) return;
      backdrop.classList.add("is-closing");
      setTimeout(() => {
        bypass = true;
        try { trigger(); } finally { bypass = false; }
      }, 150);
    }

    document.addEventListener("click", (e) => {
      if (bypass) return;
      const backdrop = document.querySelector(".vss-backdrop[aria-label='Settings']");
      if (!backdrop) return;
      const t = e.target;
      // Clicking the backdrop itself
      if (t === backdrop) {
        e.preventDefault();
        e.stopPropagation();
        animateClose(backdrop, () => backdrop.click());
        return;
      }
      // Clicking the Settings close button inside header
      const btn = t && t.closest ? t.closest(".vss-header button") : null;
      if (btn && backdrop.contains(btn)) {
        const lbl = ((btn.getAttribute("aria-label") || "") + " " + (btn.textContent || "")).trim().toLowerCase();
        if (lbl.includes("close") || lbl === "×" || lbl === "x" || btn.classList.contains("vss-close")) {
          e.preventDefault();
          e.stopPropagation();
          animateClose(backdrop, () => btn.click());
        }
      }
    }, true);

    document.addEventListener("keydown", (e) => {
      if (bypass || e.key !== "Escape") return;
      const backdrop = document.querySelector(".vss-backdrop[aria-label='Settings']");
      if (!backdrop) return;
      e.preventDefault();
      e.stopPropagation();
      animateClose(backdrop, () => {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
      });
    }, true);
  }

  // -------------------------------------------------------------------------
  // 6. Help Menu -> About Sangeetham Modal
  // -------------------------------------------------------------------------
  let cachedVersion = "1.0.0-beta.6";

  function openAboutModal() {
    if (document.querySelector(".sg-about-backdrop")) return;
    fetch("/api/v1/health")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.version) {
          cachedVersion = String(d.version);
          const vEl = document.querySelector(".sg-about-ver");
          if (vEl) vEl.textContent = `Version ${cachedVersion}`;
        }
      })
      .catch(() => {});

    const bd = document.createElement("div");
    bd.className = "sg-about-backdrop";
    bd.setAttribute("role", "dialog");
    bd.setAttribute("aria-modal", "true");
    bd.setAttribute("aria-label", "About Sangeetham");
    bd.innerHTML =
      `<div class="sg-about-card">` +
      `<div class="sg-about-brand">` +
      `<img src="/assets/brand/brand-mark.png" alt="Sangeetham logo" />` +
      `<div><h2 class="sg-about-title">Sangeetham</h2><div class="sg-about-ver">Version ${cachedVersion}</div></div>` +
      `</div>` +
      `<p class="sg-about-body">Real-time Tamil lyrics, scripture sync, HDMI projection, and mobile remote control built for worship services.</p>` +
      `<p class="sg-about-note"><strong>About this project:</strong> Sangeetham is an independent project created and maintained by me (Moses Fernando).</p>` +
      `<div class="sg-about-foot"><button type="button" class="ws-btn ws-btn-primary sg-about-close">Close</button></div>` +
      `</div>`;

    const close = () => {
      if (bd.classList.contains("is-closing")) return;
      bd.classList.add("is-closing");
      setTimeout(() => bd.remove(), 150);
    };
    bd.addEventListener("click", (e) => {
      if (e.target === bd) close();
    });
    bd.querySelector(".sg-about-close").addEventListener("click", close);
    const onKey = (e) => {
      if (e.key === "Escape") {
        document.removeEventListener("keydown", onKey);
        close();
      }
    };
    document.addEventListener("keydown", onKey);
    document.body.appendChild(bd);
    bd.querySelector(".sg-about-close").focus();
  }

  function injectAboutInHelpMenu() {
    document.querySelectorAll(".vs-menu-drop").forEach((menu) => {
      if (menu.querySelector(".sg-about-item")) return;
      const text = menu.textContent || "";
      if (!text.includes("Setup Guide") && !text.includes("Welcome & Quick Tour")) return;
      const sep = document.createElement("div");
      sep.className = "sg-menu-sep";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vs-menu-item sg-about-item";
      btn.innerHTML = "<span>About Sangeetham…</span>";
      btn.addEventListener("click", () => {
        menu.remove();
        openAboutModal();
      });
      menu.appendChild(sep);
      menu.appendChild(btn);
    });
  }

  // -------------------------------------------------------------------------
  // 7. Update Ready -> Restart Now / Later Modal
  // -------------------------------------------------------------------------
  function openRestartUpdateModal(customMsg) {
    if (document.querySelector(".sg-restart-backdrop")) return;
    const bd = document.createElement("div");
    bd.className = "sg-about-backdrop sg-restart-backdrop";
    bd.setAttribute("role", "dialog");
    bd.setAttribute("aria-modal", "true");
    bd.setAttribute("aria-label", "Update ready to install");
    bd.innerHTML =
      `<div class="sg-about-card">` +
      `<div class="sg-about-brand">` +
      `<img src="/assets/brand/brand-mark.png" alt="Sangeetham logo" />` +
      `<div><h2 class="sg-about-title">Update Ready</h2><div class="sg-about-ver">No setup wizard required</div></div>` +
      `</div>` +
      `<p class="sg-about-body"></p>` +
      `<p class="sg-about-note">Click <strong>Restart now</strong> to apply the update silently and reopen Sangeetham automatically, or choose <strong>Later</strong> to keep working.</p>` +
      `<div class="sg-about-foot" style="gap:8px;">` +
      `<button type="button" class="ws-btn sg-restart-later">Later</button>` +
      `<button type="button" class="ws-btn ws-btn-primary sg-restart-now">Restart now</button>` +
      `</div>` +
      `</div>`;
    bd.querySelector(".sg-about-body").textContent =
      customMsg || "The latest Sangeetham update has been downloaded and verified.";

    const close = () => {
      if (bd.classList.contains("is-closing")) return;
      bd.classList.add("is-closing");
      setTimeout(() => bd.remove(), 150);
    };
    bd.querySelector(".sg-restart-later").addEventListener("click", close);
    bd.querySelector(".sg-restart-now").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      btn.disabled = true;
      btn.textContent = "Restarting…";
      try {
        const res = await fetch("/api/v1/updates/apply-restart", { method: "POST" });
        if (!res.ok) {
          const d = await res.json().catch(() => ({}));
          btn.disabled = false;
          btn.textContent = "Restart now";
          bd.querySelector(".sg-about-body").textContent = d.detail || "Could not restart automatically.";
          return;
        }
        bd.querySelector(".sg-about-body").textContent = "Installing update silently and reopening Sangeetham…";
      } catch {
        bd.querySelector(".sg-about-body").textContent = "Installing update silently and reopening Sangeetham…";
      }
    });
    document.body.appendChild(bd);
    bd.querySelector(".sg-restart-now").focus();
  }

  function checkPendingStagedUpdate() {
    const p = (window.location.pathname || "").toLowerCase();
    if (!p.startsWith("/operator") && p !== "/") return;
    fetch("/api/v1/updates/pending")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.ok && d.pending) {
          openRestartUpdateModal("A downloaded Sangeetham update is ready to install.");
        }
      })
      .catch(() => {});
  }

  // -------------------------------------------------------------------------
  // 8. Recognition Mode Toggle (Song Mode | Bible Mode) in Control Panel
  // -------------------------------------------------------------------------
  async function setRecognitionMode(mode) {
    try {
      await fetch("/api/v1/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: "operator",
          command: "set_mode",
          payload: { mode },
        }),
      });
      if (latestState) latestState.mode = mode;
      syncRecognitionModeUI();
    } catch {}
  }

  function syncRecognitionModeUI() {
    const curMode = (latestState && latestState.mode) === "bible" ? "bible" : "song";
    document.querySelectorAll(".sg-mode-btn").forEach((b) => {
      const active = b.dataset.mode === curMode;
      b.classList.toggle("is-active", active);
      b.setAttribute("aria-pressed", String(active));
    });
  }

  function mountRecognitionModeToggle() {
    const p = (window.location.pathname || "").toLowerCase();
    if (p.startsWith("/display") || p.startsWith("/stage") || p.startsWith("/lower-third") || p.startsWith("/remote")) {
      const old = document.querySelector(".sg-mode-bar");
      if (old) old.remove();
      return;
    }
    const ctrlPanel = document.querySelector('[data-tour="panel-controls"]');
    const body = ctrlPanel && ctrlPanel.querySelector(".dw-panel-body");
    if (!body) return;
    const existing = body.querySelector(".sg-mode-bar");
    if (existing) {
      syncRecognitionModeUI();
      return;
    }
    // Remove any previously body-mounted bar
    const stray = document.querySelector("body > .sg-mode-bar");
    if (stray) stray.remove();

    const bar = document.createElement("div");
    bar.className = "sg-mode-bar is-inline";
    bar.setAttribute("role", "group");
    bar.setAttribute("aria-label", "Voice recognition mode");
    [
      { mode: "song", label: "Song Mode", title: "Recognize songs only" },
      { mode: "bible", label: "Bible Mode", title: "Recognize Bible verses & chapter names only" },
    ].forEach(({ mode, label, title }) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "sg-mode-btn";
      b.dataset.mode = mode;
      b.textContent = label;
      b.title = title;
      b.addEventListener("click", () => setRecognitionMode(mode));
      bar.appendChild(b);
    });
    // Insert as first child inside Controls panel body (Controls panel never
    // unmounts/replaces children on Songs <-> Bible switch).
    body.style.paddingTop = "";
    body.insertBefore(bar, body.firstChild);
    syncRecognitionModeUI();
  }

  function mountSettingsUtilityCards() {
    const content = document.querySelector(".vss-backdrop[aria-label='Settings'] .vss-content");
    if (!content || content.querySelector(".sg-settings-utility-card")) return;

    const card = document.createElement("div");
    card.className = "sg-settings-utility-card";
    card.innerHTML =
      `<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">` +
      `<div><strong style="font-size:13px;">Pre-Service Ready Check &amp; Library Maintenance</strong>` +
      `<div style="font-size:11.5px;color:var(--text-secondary,#a1a1aa);">Verify network, voice, media, and remove exact duplicate songs.</div></div>` +
      `<div style="display:flex;gap:6px;flex-wrap:wrap;">` +
      `<button type="button" class="ws-btn sg-btn-recheck" style="height:28px;font-size:11.5px;padding:0 10px;">Run Check</button>` +
      `<button type="button" class="ws-btn sg-btn-dedup" style="height:28px;font-size:11.5px;padding:0 10px;">Clean Duplicates</button>` +
      `</div></div>` +
      `<div class="sg-ready-grid" style="display:none;"></div>` +
      `<div class="sg-dedup-status" style="display:none;margin-top:8px;font-size:11.5px;color:var(--text-secondary,#a1a1aa);"></div>`;

    const grid = card.querySelector(".sg-ready-grid");
    const dedupStatus = card.querySelector(".sg-dedup-status");

    async function runCheck() {
      grid.style.display = "grid";
      grid.innerHTML = `<div style="font-size:11.5px;color:var(--text-secondary,#a1a1aa);">Checking system readiness…</div>`;
      try {
        const res = await fetch("/api/v1/readiness");
        if (!res.ok) throw new Error("readiness_failed");
        const data = await res.json();
        grid.innerHTML = "";
        (data.checks || []).forEach((c) => {
          const item = document.createElement("div");
          item.className = "sg-ready-item" + (c.warn ? " is-warn" : (!c.ok ? " is-fail" : ""));
          const dot = document.createElement("span");
          dot.className = "sg-ready-dot";
          const txt = document.createElement("div");
          const lbl = document.createElement("div");
          lbl.className = "sg-ready-label";
          lbl.textContent = c.label;
          const det = document.createElement("div");
          det.className = "sg-ready-detail";
          det.textContent = c.detail;
          txt.appendChild(lbl);
          txt.appendChild(det);
          item.appendChild(dot);
          item.appendChild(txt);
          grid.appendChild(item);
        });
      } catch {
        grid.innerHTML = `<div style="font-size:11.5px;color:#fca5a5;">Could not run readiness check.</div>`;
      }
    }

    card.querySelector(".sg-btn-recheck").addEventListener("click", runCheck);
    card.querySelector(".sg-btn-dedup").addEventListener("click", async (ev) => {
      const btn = ev.currentTarget;
      dedupStatus.style.display = "block";
      btn.disabled = true;
      dedupStatus.textContent = "Scanning library for exact duplicates…";
      try {
        const scan = await fetch("/api/v1/songs/duplicates");
        const sdata = await scan.json();
        const removable = Number(sdata.total_removable || 0);
        if (removable === 0) {
          dedupStatus.textContent = "No exact duplicates found. Library is clean.";
          return;
        }
        dedupStatus.textContent = `Removing ${removable} exact duplicate song(s)…`;
        const clean = await fetch("/api/v1/songs/duplicates/clean", { method: "POST" });
        const cdata = await clean.json();
        dedupStatus.textContent = `Cleaned ${cdata.removed || 0} duplicate song(s) across ${cdata.groups_cleaned || 0} group(s).`;
      } catch {
        dedupStatus.textContent = "Failed to scan/clean duplicates.";
      } finally {
        btn.disabled = false;
      }
    });

    content.insertBefore(card, content.firstChild);
    runCheck();
  }

  function boot() {
    installDownloadProgressHook();
    installSettingsExitAnimation();
    bindSearchInputs();
    fetchState().then(() => {
      connectWs();
      setTimeout(checkPendingStagedUpdate, 800);
    });
    // Coalesce DOM mutations to at most once per animation frame (huge CPU win)
    let rafPending = false;
    const obs = new MutationObserver(() => {
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        mountBilingualButton();
        mountRecognitionModeToggle();
        enhanceBackgroundsPanel();
        mountSettingsUtilityCards();
        renderBibleCompanionOnCanvases();
        injectAboutInHelpMenu();
        if (lastQueryFetched) applyConfidenceBadges();
      });
    });
    obs.observe(document.documentElement, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();

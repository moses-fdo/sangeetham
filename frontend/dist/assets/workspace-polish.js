(function () {
  let latestState = null;
  let searchScoreMap = new Map(); // normalized title -> confidence %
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

  function applyConfidenceBadges() {
    // 1. Inline Library Search Dropdown
    document.querySelectorAll(".app-search-dd-row").forEach((row) => {
      const titleEl = row.querySelector("span:first-child") || row;
      const title = (titleEl.textContent || "").trim();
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

  function scheduleSearchFetch(query) {
    const q = (query || "").trim();
    if (!q) {
      lastQueryFetched = "";
      searchScoreMap.clear();
      applyConfidenceBadges();
      return;
    }
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/v1/songs?q=${encodeURIComponent(q)}&limit=25`);
        if (!res.ok) return;
        const data = await res.json();
        const nextMap = new Map();
        (data.items || []).forEach((it) => {
          if (typeof it.confidence === "number") {
            nextMap.set(normKey(it.title), it.confidence);
          }
        });
        lastQueryFetched = q;
        searchScoreMap = nextMap;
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

  function enhanceBackgroundsPanel() {
    hideLinesPerSlideSetting();
    const panel = document.querySelector('[data-tour="panel-backgrounds"]');
    if (!panel) return;
    const body = panel.querySelector(".dw-panel-body");

    // Mount clean 2-button Same / Random mode bar at the top of Backgrounds
    let modeBar = panel.querySelector(".sg-bg-mode-bar");
    if (body && !modeBar) {
      modeBar = document.createElement("div");
      modeBar.className = "sg-bg-mode-bar";
      modeBar.setAttribute("role", "group");
      modeBar.setAttribute("aria-label", "Background mode per song");
      [
        { mode: "normal", label: "Same", title: "Keep the same background for every song" },
        { mode: "random", label: "Random", title: "Pick a random background for each song" },
      ].forEach(({ mode, label, title }) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "sg-bg-mode-btn";
        b.dataset.bgMode = mode;
        b.textContent = label;
        b.title = title;
        b.addEventListener("click", () => setBgMode(mode));
        modeBar.appendChild(b);
      });
      body.insertBefore(modeBar, body.firstChild);
    }
    if (modeBar) {
      const curMode = (latestState && latestState.display_bg_mode) === "random" ? "random" : "normal";
      modeBar.querySelectorAll(".sg-bg-mode-btn").forEach((b) => {
        b.classList.toggle("is-active", b.dataset.bgMode === curMode);
      });
    }

    // Add compact + Pic button right beside Shuffle
    const shufBtn = [...panel.querySelectorAll("button")].find((b) =>
      b.textContent.trim().toLowerCase() === "shuffle"
    );
    if (shufBtn && !panel.querySelector(".sg-bg-upload-mini")) {
      const upBtn = document.createElement("button");
      upBtn.type = "button";
      upBtn.className = "sg-bg-upload-mini";
      upBtn.textContent = "+ Pic";
      upBtn.title = "Upload a photo background";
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
          await fetch("/api/v1/backgrounds/upload-photo", { method: "POST", body: fd });
        } catch {}
      });
      upBtn.addEventListener("click", () => inp.click());
      shufBtn.parentElement.style.display = "inline-flex";
      shufBtn.parentElement.style.gap = "5px";
      shufBtn.parentElement.insertBefore(upBtn, shufBtn);
      shufBtn.parentElement.appendChild(inp);
    }

    // Highlight active LIVE background tile & lazy-load video thumbnails
    const activeUrl = (latestState && latestState.display_bg) || "";
    if (!bgLazyObs && typeof IntersectionObserver === "function") {
      bgLazyObs = new IntersectionObserver(
        (entries) => {
          entries.forEach((en) => {
            if (!en.isIntersecting) return;
            const v = en.target;
            if (v.preload === "none") {
              v.preload = "metadata";
              if (v.dataset.src && !v.src) v.src = v.dataset.src;
            }
            bgLazyObs.unobserve(v);
          });
        },
        { rootMargin: "120px" }
      );
    }

    panel.querySelectorAll(".bg-tile").forEach((tile) => {
      const media = tile.querySelector("video, img");
      if (media) {
        const rawSrc = media.getAttribute("src") || media.dataset.src || "";
        const isLive = Boolean(activeUrl && rawSrc && rawSrc.includes(activeUrl.split("?")[0]));
        tile.classList.toggle("sg-is-live-bg", isLive);
        if (media.tagName === "VIDEO" && bgLazyObs && !media.dataset.sgLazyBound) {
          media.dataset.sgLazyBound = "1";
          // Only eager-load first 6 visible thumbnails; lazy-load the rest
          const idx = [...panel.querySelectorAll(".bg-tile")].indexOf(tile);
          if (idx >= 6) {
            media.preload = "none";
            bgLazyObs.observe(media);
          }
        }
      }
    });
  }

  async function fetchState() {
    try {
      const res = await fetch("/api/v1/state");
      if (res.ok) {
        latestState = await res.json();
        syncBilingualUI();
        enhanceBackgroundsPanel();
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
          enhanceBackgroundsPanel();
        }
      } catch {}
    };
    ws.onclose = () => setTimeout(connectWs, 2500);
  }

  function boot() {
    bindSearchInputs();
    fetchState().then(connectWs);
    const obs = new MutationObserver(() => {
      mountBilingualButton();
      enhanceBackgroundsPanel();
      renderBibleCompanionOnCanvases();
      if (lastQueryFetched) applyConfidenceBadges();
    });
    obs.observe(document.documentElement, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();

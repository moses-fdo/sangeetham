(function () {
  const SPEED_PRESETS = [0.5, 1.0, 1.5, 2.0];
  const ASPECT_RATIOS = ["16:9", "4:3", "16:10", "21:9", "9:16"];
  const COLOR_SWATCHES = [
    { hex: "#FFFFFF", label: "White" },
    { hex: "#FFD166", label: "Warm Gold" },
    { hex: "#7DD3FC", label: "Sky Blue" },
    { hex: "#6EE7B7", label: "Soft Mint" },
    { hex: "#FDA4AF", label: "Soft Rose" },
  ];
  const BG_CLEANUP_MS = 1400;
  const BG_LOAD_TIMEOUT_MS = 5000;

  let liveSpeed = 1.0;
  let liveAspect = "16:9";
  let liveTextColor = "";
  let lastState = null;
  let prevSongKey = null;
  let prevSlideKey = null;
  let bgItems = [];

  // Deck DOM refs
  let busEl = null;
  let voiceBgEl = null;
  let bgCardEl = null;
  let dockEl = null;
  let popEl = null;
  let activePopKey = ""; // "ratio" | "speed" | "color" | "media" | ""
  let statusText = "";
  let statusErr = false;
  let toastEl = null;
  let lastBusSig = "";
  let lastCardSig = "";
  let lastDockSig = "";
  let lastSlideBadge = "";
  let isInteracting = false;
  let photoInputEl = null;
  let logoInputEl = null;

  // Per-canvas dual-layer A/B crossfade state
  const stageStates = new WeakMap();
  let lastDesiredBg = { url: "", visible: false, kind: "none" };

  // Inline geometric SVG icons (Lucide-compatible stroke)
  const ICONS = {
    live: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="2.2" fill="currentColor"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49M7.76 16.24a6 6 0 0 1 0-8.49M19.07 4.93a10 10 0 0 1 0 14.14M4.93 19.07a10 10 0 0 1 0-14.14"/></svg>`,
    logo: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.6 5.6L20 11.2l-5.4 2.6L12 19.4l-2.6-5.6L4 11.2l5.4-2.6z"/></svg>`,
    blank: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 5l18 14"/></svg>`,
    qr: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.2"/><rect x="14" y="3" width="7" height="7" rx="1.2"/><rect x="3" y="14" width="7" height="7" rx="1.2"/><path d="M14 14h3v3h-3zM19 14h2v2M14 19h2v2M19 19h2v2"/></svg>`,
    image: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5"/><circle cx="8.5" cy="10" r="1.5"/><path d="M21 16l-5-5L5 19"/></svg>`,
    sun: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>`,
    moon: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>`,
  };

  function detectMediaKind(url) {
    if (!url || typeof url !== "string") return "none";
    const match = bgItems.find((b) => b.url === url);
    if (match && (match.kind === "video" || match.kind === "photo")) return match.kind;
    if (url.includes("/photos/") || url.startsWith("data:image/") || /\.(webp|png|jpe?g|gif|avif)(\?|$)/i.test(url)) {
      return "photo";
    }
    if (url.includes("/videos/") || /\.(mp4|webm|mov|m4v)(\?|$)/i.test(url)) {
      return "video";
    }
    return "none";
  }

  function formatSpeed(sp) {
    const v = Number(sp) || 1.0;
    return `${v.toFixed(2).replace(/\.00$/, ".0").replace(/(\.\d)0$/, "$1")}×`;
  }

  function makeEl(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function applySpeedToVideos(speed) {
    const clamped = Math.max(0.25, Math.min(2.0, Number(speed) || 1.0));
    liveSpeed = clamped;
    document.querySelectorAll(".sg-bg-layer, .display-canvas video").forEach((v) => {
      if (v.tagName !== "VIDEO") return;
      if (Math.abs((v.playbackRate || 1.0) - clamped) > 0.01) {
        try {
          v.playbackRate = clamped;
        } catch {}
      }
    });
  }

  function applyAspectRatio(ratio) {
    const valid = ASPECT_RATIOS.includes(ratio) ? ratio : "16:9";
    liveAspect = valid;
    const cssRatio = valid.replace(":", " / ");
    const path = (window.location.pathname || "").toLowerCase();

    document.querySelectorAll(".dw-panel").forEach((panel) => {
      const hdr = panel.querySelector(".dw-panel-head, header");
      if (!hdr || !hdr.textContent.toUpperCase().includes("OUTPUT")) return;
      hdr.querySelectorAll("span").forEach((sp) => {
        const cur = sp.textContent.trim();
        if (ASPECT_RATIOS.includes(cur) && cur !== valid) {
          sp.textContent = valid;
        }
      });
      const frame = panel.querySelector(".dw-output-frame");
      if (frame && frame.style.aspectRatio !== cssRatio) {
        frame.style.aspectRatio = cssRatio;
        frame.style.width = valid === "9:16" ? "auto" : "100%";
        frame.style.height = valid === "9:16" ? "100%" : "auto";
        frame.style.maxWidth = "100%";
        frame.style.maxHeight = "100%";
        frame.style.margin = "0 auto";
      }
      const vp = panel.querySelector(".display-preview-viewport");
      if (vp && vp.style.overflow !== "hidden") {
        vp.style.width = "100%";
        vp.style.height = "100%";
        vp.style.overflow = "hidden";
      }
    });

    if (path.startsWith("/display")) {
      const rootEl = document.getElementById("root");
      if (rootEl && (rootEl.style.width !== "100vw" || rootEl.style.height !== "100vh")) {
        rootEl.style.width = "100vw";
        rootEl.style.height = "100vh";
        rootEl.style.position = "relative";
        rootEl.style.overflow = "hidden";
      }
      if (document.body.style.width !== "100vw" || document.body.style.margin !== "0px") {
        document.documentElement.style.background = "#000";
        document.documentElement.style.overflow = "hidden";
        document.body.style.background = "#000";
        document.body.style.width = "100vw";
        document.body.style.height = "100vh";
        document.body.style.margin = "0";
        document.body.style.overflow = "hidden";
      }
      const canvas = document.querySelector(".display-canvas");
      if (canvas && canvas.style.aspectRatio !== cssRatio) {
        canvas.style.aspectRatio = cssRatio;
        canvas.style.maxWidth = "100vw";
        canvas.style.maxHeight = "100vh";
        canvas.style.width = valid === "9:16" ? "auto" : "100vw";
        canvas.style.height = valid === "9:16" ? "100vh" : "auto";
      }
    }
  }

  function applyTextColor(color) {
    const clean = typeof color === "string" ? color.trim() : "";
    liveTextColor = clean;
    const styleId = "sg-text-color-override";
    let tag = document.getElementById(styleId);
    if (!clean) {
      if (tag) tag.remove();
      return;
    }
    if (!tag) {
      tag = document.createElement("style");
      tag.id = styleId;
      document.head.appendChild(tag);
    }
    const css = `.display-canvas .display-line-primary, .display-canvas .display-line-secondary, .display-canvas .display-bible-text, .display-canvas .display-bible-ref { color: ${clean} !important; }`;
    if (tag.textContent !== css) tag.textContent = css;
  }

  function triggerContentTransition(kind) {
    const cls = kind === "song" ? "sg-trans-song" : "sg-trans-slide";
    document.querySelectorAll(".display-canvas").forEach((canvas) => {
      canvas.classList.remove("sg-trans-slide", "sg-trans-song");
    });
    // Restart animation on next frame to avoid synchronous layout reflow jerk in WebView2
    requestAnimationFrame(() => {
      document.querySelectorAll(".display-canvas").forEach((canvas) => {
        canvas.classList.add(cls);
      });
    });
  }

  function replaceDefaultLogoWord() {
    document.querySelectorAll(".display-canvas .display-logo-word").forEach((el) => {
      if (el.dataset.sgLogoImg) return;
      el.dataset.sgLogoImg = "1";
      el.textContent = "";
      const img = document.createElement("img");
      img.src = "/assets/brand/default-logo.png";
      img.alt = "Sangeetham";
      img.className = "sg-default-logo-img";
      el.style.display = "flex";
      el.style.alignItems = "center";
      el.style.justifyContent = "center";
      el.style.width = "100%";
      el.style.height = "100%";
      el.appendChild(img);
    });
  }

  function updateSlidePositionBadge() {
    const stepEl = document.querySelector('[data-tour="panel-controls"] .dw-ctrl-step');
    if (!stepEl) return;
    const cards = document.querySelectorAll(".app-slide-card");
    let badge = "";
    if (cards.length > 0) {
      const liveIdx = [...cards].findIndex((c) => c.classList.contains("is-live"));
      if (liveIdx >= 0) {
        const cur = String(liveIdx + 1).padStart(2, "0");
        const tot = String(cards.length).padStart(2, "0");
        badge = `${cur} / ${tot}`;
      }
    }
    if (badge !== lastSlideBadge) {
      lastSlideBadge = badge;
      if (badge) stepEl.setAttribute("data-slide-pos", badge);
      else stepEl.removeAttribute("data-slide-pos");
    }
  }

  // ---------------------------------------------------------------------------
  // True Dual-Layer A/B Preloaded Video & Photo Crossfade Engine
  // ---------------------------------------------------------------------------

  function disposeLayerEl(el) {
    if (!el) return;
    if (el.tagName === "VIDEO") {
      try {
        el.pause();
        el.removeAttribute("src");
        el.load();
      } catch {}
    }
    el.remove();
  }

  function suppressNativeVideos() {
    document.querySelectorAll(".display-canvas.sg-has-bg-stage > video").forEach((v) => {
      if (!v.paused) {
        try {
          v.pause();
        } catch {}
      }
      if (!v.muted) v.muted = true;
    });
  }

  function ensureBgStage(canvas) {
    let ss = stageStates.get(canvas);
    if (ss && ss.stage && ss.stage.parentNode === canvas) return ss;

    let stage = canvas.querySelector(":scope > .sg-bg-stage");
    if (!stage) {
      stage = document.createElement("div");
      stage.className = "sg-bg-stage is-hidden";
      stage.setAttribute("aria-hidden", "true");
      canvas.insertBefore(stage, canvas.firstChild);
    }
    if (!canvas.classList.contains("sg-has-bg-stage")) {
      canvas.classList.add("sg-has-bg-stage");
    }

    ss = {
      stage,
      activeUrl: "",
      activeKind: "none",
      activeEl: null,
      loadingUrl: "",
      loadingEl: null,
      token: 0,
      cleanupTimer: null,
    };
    stageStates.set(canvas, ss);
    suppressNativeVideos();
    return ss;
  }

  function waitNextFrames(count) {
    return new Promise((resolve) => {
      let left = count;
      function step() {
        left -= 1;
        if (left <= 0) resolve();
        else requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    });
  }

  function waitForVideoReady(vid, timeoutMs) {
    return new Promise((resolve, reject) => {
      let done = false;
      const timer = setTimeout(() => {
        if (done) return;
        done = true;
        cleanup();
        if (vid.readyState >= 2) resolve();
        else reject(new Error("video_timeout"));
      }, timeoutMs);

      function cleanup() {
        clearTimeout(timer);
        vid.removeEventListener("canplay", onReady);
        vid.removeEventListener("loadeddata", onReady);
        vid.removeEventListener("error", onErr);
      }
      function onReady() {
        if (done) return;
        done = true;
        cleanup();
        resolve();
      }
      function onErr() {
        if (done) return;
        done = true;
        cleanup();
        reject(new Error("video_error"));
      }

      if (vid.readyState >= 2) {
        onReady();
        return;
      }
      vid.addEventListener("canplay", onReady, { once: true });
      vid.addEventListener("loadeddata", onReady, { once: true });
      vid.addEventListener("error", onErr, { once: true });
    });
  }

  function waitForImageReady(img, timeoutMs) {
    return new Promise((resolve, reject) => {
      let done = false;
      const timer = setTimeout(() => {
        if (done) return;
        done = true;
        if (img.complete && img.naturalWidth > 0) resolve();
        else reject(new Error("img_timeout"));
      }, timeoutMs);

      const finish = (ok, err) => {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (ok) resolve();
        else reject(err || new Error("img_error"));
      };

      if (typeof img.decode === "function") {
        img.decode().then(() => finish(true)).catch(() => {
          if (img.complete && img.naturalWidth > 0) finish(true);
          else finish(false);
        });
      } else {
        img.onload = () => finish(true);
        img.onerror = () => finish(false);
      }
    });
  }

  async function transitionCanvasBg(canvas, url, visible, kind) {
    const ss = ensureBgStage(canvas);

    if (!visible || !url || kind === "none") {
      if (!ss.stage.classList.contains("is-hidden")) ss.stage.classList.add("is-hidden");
      if (canvas.classList.contains("sg-stage-has-photo")) canvas.classList.remove("sg-stage-has-photo");
      if (ss.activeEl && ss.activeEl.tagName === "VIDEO") {
        const pausedTarget = ss.activeEl;
        setTimeout(() => {
          if (ss.stage.classList.contains("is-hidden") && ss.activeEl === pausedTarget) {
            try { pausedTarget.pause(); } catch {}
          }
        }, 700);
      }
      return;
    }

    if (ss.activeUrl === url && ss.activeEl) {
      if (ss.loadingEl) {
        disposeLayerEl(ss.loadingEl);
        ss.loadingEl = null;
        ss.loadingUrl = "";
      }
      if (ss.activeEl.tagName === "VIDEO") {
        try {
          ss.activeEl.playbackRate = liveSpeed;
          if (ss.activeEl.paused) ss.activeEl.play().catch(() => {});
        } catch {}
      }
      if (kind === "photo") canvas.classList.add("sg-stage-has-photo");
      else canvas.classList.remove("sg-stage-has-photo");
      ss.stage.classList.remove("is-hidden");
      return;
    }

    if (ss.loadingUrl === url && ss.loadingEl) return;

    ss.token += 1;
    const myToken = ss.token;
    if (ss.loadingEl) {
      disposeLayerEl(ss.loadingEl);
      ss.loadingEl = null;
      ss.loadingUrl = "";
    }

    let el;
    if (kind === "video") {
      el = document.createElement("video");
      el.className = "sg-bg-layer";
      el.muted = true;
      el.defaultMuted = true;
      el.loop = true;
      el.playsInline = true;
      el.preload = "auto";
      el.setAttribute("muted", "");
      el.setAttribute("playsinline", "");
      el.setAttribute("loop", "");
      el.addEventListener("loadedmetadata", () => {
        try { el.playbackRate = liveSpeed; } catch {}
      });
      el.src = url;
    } else {
      el = document.createElement("img");
      el.className = "sg-bg-layer";
      el.alt = "";
      el.decoding = "async";
      el.src = url;
    }

    ss.loadingUrl = url;
    ss.loadingEl = el;
    ss.stage.appendChild(el);

    try {
      if (kind === "video") {
        el.playbackRate = liveSpeed;
        await waitForVideoReady(el, BG_LOAD_TIMEOUT_MS);
        if (myToken !== ss.token) { disposeLayerEl(el); return; }
        try { await el.play(); } catch {}
        if (typeof el.requestVideoFrameCallback === "function") {
          await new Promise((res) => {
            let done = false;
            const fb = setTimeout(() => { if (!done) { done = true; res(); } }, 220);
            el.requestVideoFrameCallback(() => { if (!done) { done = true; clearTimeout(fb); res(); } });
          });
        } else {
          await waitNextFrames(2);
        }
      } else {
        await waitForImageReady(el, BG_LOAD_TIMEOUT_MS);
        await waitNextFrames(2);
      }
    } catch {
      if (myToken === ss.token) { ss.loadingEl = null; ss.loadingUrl = ""; }
      disposeLayerEl(el);
      return;
    }

    if (myToken !== ss.token || el.parentNode !== ss.stage) {
      disposeLayerEl(el);
      return;
    }

    ss.stage.classList.remove("is-hidden");
    if (kind === "photo") canvas.classList.add("sg-stage-has-photo");
    else canvas.classList.remove("sg-stage-has-photo");

    void el.offsetWidth;
    const prevEl = ss.activeEl;
    ss.activeEl = el;
    ss.activeUrl = url;
    ss.activeKind = kind;
    ss.loadingEl = null;
    ss.loadingUrl = "";
    el.classList.add("is-visible");

    if (ss.cleanupTimer) clearTimeout(ss.cleanupTimer);
    ss.cleanupTimer = setTimeout(() => {
      if (prevEl && prevEl !== ss.activeEl) disposeLayerEl(prevEl);
      ss.stage.querySelectorAll(".sg-bg-layer").forEach((node) => {
        if (node !== ss.activeEl && node !== ss.loadingEl) disposeLayerEl(node);
      });
    }, BG_CLEANUP_MS);
  }

  function syncAllBgStages(next) {
    const st = next || lastState;
    if (!st) return;
    const dispState = st.display_state || "active";
    const bgMode = st.display_bg_mode || "normal";
    const bgUrl = st.display_bg || "";
    const kind = detectMediaKind(bgUrl);
    const visible = dispState === "active" && bgMode !== "blank" && kind !== "none";
    lastDesiredBg = { url: bgUrl, visible, kind };
    document.querySelectorAll(".display-canvas").forEach((canvas) => {
      transitionCanvasBg(canvas, bgUrl, visible, kind);
    });
  }

  function mountMissingBgStages() {
    let mounted = false;
    document.querySelectorAll(".display-canvas").forEach((canvas) => {
      if (!canvas.classList.contains("sg-has-bg-stage")) {
        ensureBgStage(canvas);
        mounted = true;
        if (lastDesiredBg.url || lastState) {
          transitionCanvasBg(canvas, lastDesiredBg.url, lastDesiredBg.visible, lastDesiredBg.kind);
        }
      }
    });
    if (mounted) suppressNativeVideos();
  }

  function handleStateTransitions(next) {
    if (!next) return;
    const songKey =
      next.mode === "bible"
        ? `bible:${next.active_bible ? next.active_bible.book_number : ""}`
        : `song:${next.active_song ? next.active_song.id : ""}`;
    const slideKey =
      next.mode === "bible"
        ? `b:${next.active_bible ? `${next.active_bible.chapter}:${next.active_bible.verse}` : ""}`
        : `s:${next.active_song ? `${next.active_song.section_id}:${next.active_song.line_index}` : ""}`;

    syncAllBgStages(next);

    if (prevSongKey !== null && songKey !== prevSongKey) {
      triggerContentTransition("song");
    } else if (prevSlideKey !== null && slideKey !== prevSlideKey) {
      triggerContentTransition("slide");
    }

    prevSongKey = songKey;
    prevSlideKey = slideKey;
  }

  function startMediaObserver() {
    const obs = new MutationObserver(() => {
      mountMissingBgStages();
      suppressNativeVideos();
      replaceDefaultLogoWord();
      applyAspectRatio(liveAspect);
      applySpeedToVideos(liveSpeed);
      updateSlidePositionBadge();
    });
    obs.observe(document.documentElement, { childList: true, subtree: true });
    document.addEventListener(
      "loadedmetadata",
      (e) => {
        if (e.target && e.target.tagName === "VIDEO") {
          if (e.target.closest(".display-canvas.sg-has-bg-stage") && !e.target.classList.contains("sg-bg-layer")) {
            try { e.target.pause(); } catch {}
          } else if (e.target.classList.contains("sg-bg-layer")) {
            applySpeedToVideos(liveSpeed);
          }
        }
      },
      true
    );
  }

  // ---------------------------------------------------------------------------
  // Backend API Commands
  // ---------------------------------------------------------------------------

  async function sendCmd(command, payload) {
    const res = await fetch("/api/v1/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: "operator", command, payload }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || "Command failed");
    }
    return res.json();
  }

  async function refreshStateAndBgs() {
    try {
      const [stRes, bgRes] = await Promise.all([
        fetch("/api/v1/state"),
        fetch("/api/v1/backgrounds"),
      ]);
      if (bgRes.ok) {
        const bgData = await bgRes.json();
        if (Array.isArray(bgData.items)) bgItems = bgData.items;
      }
      if (stRes.ok) {
        const next = await stRes.json();
        lastState = next;
        if (typeof next.display_bg_speed === "number") applySpeedToVideos(next.display_bg_speed);
        if (next.display_aspect_ratio) applyAspectRatio(next.display_aspect_ratio);
        if (next.display_text_color_override !== undefined) applyTextColor(next.display_text_color_override);
        handleStateTransitions(next);
      }
    } catch {}
  }

  function connectStateWs() {
    const path = (window.location.pathname || "").toLowerCase();
    if (path.startsWith("/remote")) return;
    const role =
      path.startsWith("/display") || path.startsWith("/stage") || path.startsWith("/lower-third")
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
          lastState = msg;
          if (typeof msg.display_bg_speed === "number") applySpeedToVideos(msg.display_bg_speed);
          if (msg.display_aspect_ratio) applyAspectRatio(msg.display_aspect_ratio);
          if (msg.display_text_color_override !== undefined) applyTextColor(msg.display_text_color_override);
          handleStateTransitions(msg);
          if (!isInteracting) {
            renderDeck();
          }
          updateSlidePositionBadge();
        }
      } catch {}
    };
    ws.onclose = () => setTimeout(connectStateWs, 2500);
  }

  function showToast(msg, isErr) {
    statusText = msg || "";
    statusErr = Boolean(isErr);
    if (toastEl) { toastEl.remove(); toastEl = null; }
    if (!msg) return;
    const t = makeEl("div", "sg-status-toast" + (isErr ? " is-err" : ""), msg);
    document.body.appendChild(t);
    toastEl = t;
    setTimeout(() => {
      if (toastEl === t) { t.remove(); toastEl = null; statusText = ""; }
    }, 3000);
  }

  function currentBgKind() {
    return detectMediaKind((lastState && lastState.display_bg) || "");
  }

  async function switchToKind(kind) {
    const list = bgItems.filter((b) => b.kind === kind);
    if (kind === "photo" && list.length === 0) {
      showToast("No photos yet — pick one to upload.", false);
      if (photoInputEl) photoInputEl.click();
      return;
    }
    if (list.length === 0) {
      showToast(`No ${kind} backgrounds found.`, true);
      return;
    }
    const curUrl = (lastState && lastState.display_bg) || "";
    const target = list.find((b) => b.url === curUrl) || list[0];
    try {
      await sendCmd("set_display_style", { display_bg_mode: "normal", display_bg: target.url });
      await sendCmd("set_display_state", { state: "active" });
      await refreshStateAndBgs();
      renderDeck(true);
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function stepBg(delta) {
    const kind = currentBgKind();
    const pool = kind === "video" || kind === "photo" ? bgItems.filter((b) => b.kind === kind) : bgItems;
    if (!pool.length) return;
    const curUrl = (lastState && lastState.display_bg) || "";
    const idx = pool.findIndex((b) => b.url === curUrl);
    const nextIdx = idx < 0 ? 0 : (idx + delta + pool.length) % pool.length;
    try {
      await sendCmd("set_display_style", { display_bg_mode: "normal", display_bg: pool[nextIdx].url });
      await sendCmd("set_display_state", { state: "active" });
      await refreshStateAndBgs();
      renderDeck(true);
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function shuffleBg() {
    try {
      const exclude = encodeURIComponent((lastState && lastState.display_bg) || "");
      const res = await fetch(`/api/v1/backgrounds/random?exclude=${exclude}`);
      if (!res.ok) throw new Error("No backgrounds available.");
      const item = await res.json();
      await sendCmd("set_display_style", { display_bg_mode: "normal", display_bg: item.url });
      await sendCmd("set_display_state", { state: "active" });
      await refreshStateAndBgs();
      renderDeck(true);
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function setVideoSpeed(val) {
    const clamped = Math.round(Math.max(0.25, Math.min(2.0, Number(val) || 1.0)) * 100) / 100;
    applySpeedToVideos(clamped);
    if (lastState) lastState.display_bg_speed = clamped;
    renderDock(true);
    try {
      await sendCmd("set_display_style", { display_bg_speed: clamped });
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function setAspectRatio(ratio) {
    applyAspectRatio(ratio);
    if (lastState) lastState.display_aspect_ratio = ratio;
    renderDock(true);
    if (activePopKey === "ratio") openMicroPop("ratio");
    try {
      await sendCmd("set_display_style", { display_aspect_ratio: ratio });
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function setTextColor(color) {
    applyTextColor(color);
    if (lastState) lastState.display_text_color_override = color;
    renderDock(true);
    if (activePopKey === "color") openMicroPop("color");
    try {
      await sendCmd("set_display_style", { display_text_color_override: color });
    } catch (e) {
      showToast(e.message, true);
    }
  }

  async function uploadLogoFile(file) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    showToast("Uploading logo…", false);
    try {
      const res = await fetch("/api/v1/display/logo", { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.detail || "Logo upload failed.");
      await refreshStateAndBgs();
      renderDeck(true);
      if (activePopKey === "media") openMicroPop("media");
      showToast("Logo uploaded & synced.", false);
    } catch (e) {
      showToast(e.message || "Logo upload failed.", true);
    }
  }

  async function uploadPhotoBgFile(file) {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    showToast("Optimizing photo…", false);
    try {
      const res = await fetch("/api/v1/backgrounds/upload-photo", { method: "POST", body: fd });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.detail || "Photo upload failed.");
      await refreshStateAndBgs();
      renderDeck(true);
      showToast("Photo background active.", false);
    } catch (e) {
      showToast(e.message || "Photo upload failed.", true);
    }
  }

  async function removeLogo() {
    try {
      const res = await fetch("/api/v1/display/logo", { method: "DELETE" });
      if (!res.ok) throw new Error("Could not remove logo.");
      await refreshStateAndBgs();
      renderDeck(true);
      if (activePopKey === "media") openMicroPop("media");
      showToast("Logo removed.", false);
    } catch (e) {
      showToast(e.message, true);
    }
  }

  // ---------------------------------------------------------------------------
  // ZONE 2 — 4-Key Tactile Program Bus (Live · Logo · Blank · QR)
  // ---------------------------------------------------------------------------
  function renderProgramBus(force) {
    if (!busEl) return;
    const st = lastState || {};
    const dispState = st.display_state || "active";
    const bgMode = st.display_bg_mode || "normal";
    const hasLogo = Boolean(st.display_logo);
    const activeKey =
      dispState === "blank" || bgMode === "blank"
        ? "blank"
        : dispState === "logo"
        ? "logo"
        : dispState === "pairing"
        ? "qr"
        : "live";
    const sig = `${activeKey}|${hasLogo ? 1 : 0}`;
    if (!force && sig === lastBusSig) return;
    lastBusSig = sig;

    busEl.innerHTML = "";
    [
      {
        key: "live",
        label: "Live",
        icon: ICONS.live,
        onClick: async () => {
          await sendCmd("set_display_style", { display_bg_mode: "normal" });
          await sendCmd("set_display_state", { state: "active" });
          await refreshStateAndBgs();
          renderProgramBus(true);
        },
      },
      {
        key: "logo",
        label: "Logo",
        icon: ICONS.logo,
        onClick: async () => {
          await sendCmd("set_display_state", { state: "logo" });
          await refreshStateAndBgs();
          renderProgramBus(true);
          if (!hasLogo) {
            openMicroPop("media");
            showToast("Upload a church logo to show it on screen.", false);
          }
        },
      },
      {
        key: "blank",
        label: "Blank",
        icon: ICONS.blank,
        onClick: async () => {
          await sendCmd("set_display_state", { state: "blank" });
          await refreshStateAndBgs();
          renderProgramBus(true);
        },
      },
      {
        key: "qr",
        label: "QR",
        icon: ICONS.qr,
        onClick: async () => {
          await sendCmd("set_display_state", { state: "pairing" });
          await refreshStateAndBgs();
          renderProgramBus(true);
        },
      },
    ].forEach((item) => {
      const btn = makeEl("button", "sg-bus-key" + (activeKey === item.key ? " is-active" : ""));
      btn.type = "button";
      btn.dataset.bus = item.key;
      btn.setAttribute("aria-pressed", String(activeKey === item.key));
      btn.innerHTML = item.icon;
      btn.appendChild(makeEl("span", "", item.label));
      btn.addEventListener("click", item.onClick);
      busEl.appendChild(btn);
    });
  }

  // ---------------------------------------------------------------------------
  // ZONE 3B — Live Miniature Backdrop Preview Card
  // ---------------------------------------------------------------------------
  function renderBgCard(force) {
    if (!bgCardEl) return;
    const st = lastState || {};
    const bgUrl = st.display_bg || "";
    const kind = detectMediaKind(bgUrl);
    const sig = `${bgUrl}|${kind}`;
    if (!force && sig === lastCardSig) return;
    lastCardSig = sig;

    bgCardEl.innerHTML = "";

    // Miniature paused frame preview (zero looping GPU cost!)
    if (kind === "photo" && bgUrl) {
      const img = document.createElement("img");
      img.className = "sg-bg-card-media";
      img.src = bgUrl;
      img.alt = "";
      bgCardEl.appendChild(img);
    } else if (kind === "video" && bgUrl) {
      const vid = document.createElement("video");
      vid.className = "sg-bg-card-media";
      vid.muted = true;
      vid.playsInline = true;
      vid.preload = "metadata";
      vid.src = bgUrl.includes("#") ? bgUrl : `${bgUrl}#t=1.2`;
      bgCardEl.appendChild(vid);
    }

    const top = makeEl("div", "sg-bg-card-top");
    top.appendChild(makeEl("span", "sg-bg-tag", "BACKDROP"));
    const kindPill = makeEl("button", "sg-kind-pill", kind === "photo" ? "Photo" : "Video");
    kindPill.type = "button";
    kindPill.title = "Switch between Video and Photo backgrounds";
    kindPill.addEventListener("click", () => switchToKind(kind === "photo" ? "video" : "photo"));
    top.appendChild(kindPill);
    bgCardEl.appendChild(top);

    const bar = makeEl("div", "sg-bg-card-bar");
    const prev = makeEl("button", "sg-glass-btn", "‹");
    prev.type = "button";
    prev.title = "Previous background";
    prev.setAttribute("aria-label", "Previous background");
    prev.addEventListener("click", () => stepBg(-1));

    const shuf = makeEl("button", "sg-glass-btn", "⇄");
    shuf.type = "button";
    shuf.title = "Random background";
    shuf.setAttribute("aria-label", "Random background");
    shuf.addEventListener("click", shuffleBg);

    const next = makeEl("button", "sg-glass-btn", "›");
    next.type = "button";
    next.title = "Next background (smooth crossfade)";
    next.setAttribute("aria-label", "Next background");
    next.addEventListener("click", () => stepBg(1));

    bar.appendChild(prev);
    bar.appendChild(shuf);
    bar.appendChild(next);
    bgCardEl.appendChild(bar);
  }

  // ---------------------------------------------------------------------------
  // ZONE 4 — Tactile Instrument Dock + Focused Micro-Popovers
  // ---------------------------------------------------------------------------
  function closeMicroPop() {
    if (popEl) { popEl.remove(); popEl = null; }
    activePopKey = "";
    renderDock(true);
  }

  function positionMicroPop() {
    if (!popEl || !dockEl) return;
    const dRect = dockEl.getBoundingClientRect();
    const popW = Math.round(Math.max(244, Math.min(dRect.width, window.innerWidth - 24)));
    popEl.style.width = `${popW}px`;
    const popH = popEl.offsetHeight || 120;
    const left = Math.min(window.innerWidth - popW - 12, Math.max(12, dRect.left));
    const top = Math.max(12, dRect.top - popH - 8);
    popEl.style.left = `${Math.round(left)}px`;
    popEl.style.top = `${Math.round(top)}px`;
  }

  function openMicroPop(key) {
    if (activePopKey === key && popEl && key !== "ratio" && key !== "color" && key !== "media" && key !== "speed") {
      closeMicroPop();
      return;
    }
    if (popEl) { popEl.remove(); popEl = null; }
    activePopKey = key;

    const st = lastState || {};
    const speed = typeof st.display_bg_speed === "number" ? st.display_bg_speed : liveSpeed;
    const aspect = ASPECT_RATIOS.includes(st.display_aspect_ratio) ? st.display_aspect_ratio : liveAspect;
    const textColor = typeof st.display_text_color_override === "string" ? st.display_text_color_override : liveTextColor;
    const hasLogo = Boolean(st.display_logo);

    const pop = makeEl("div", "sg-micro-pop");
    pop.setAttribute("role", "dialog");

    if (key === "ratio") {
      pop.setAttribute("aria-label", "Output Aspect Ratio");
      const h = makeEl("div", "sg-pop-head");
      h.appendChild(makeEl("span", "sg-pop-title", "Output Ratio"));
      h.appendChild(makeEl("span", "sg-pop-val", aspect));
      pop.appendChild(h);
      const track = makeEl("div", "sg-track sg-track-5");
      ASPECT_RATIOS.forEach((ar) => {
        const b = makeEl("button", "sg-seg-btn" + (aspect === ar ? " is-active" : ""), ar);
        b.type = "button";
        b.addEventListener("click", () => setAspectRatio(ar));
        track.appendChild(b);
      });
      pop.appendChild(track);
    } else if (key === "speed") {
      pop.setAttribute("aria-label", "Background Video Speed");
      const h = makeEl("div", "sg-pop-head");
      h.appendChild(makeEl("span", "sg-pop-title", "Video Speed"));
      const valEl = makeEl("span", "sg-pop-val", formatSpeed(speed));
      h.appendChild(valEl);
      pop.appendChild(h);

      const range = makeEl("input", "sg-slider");
      range.type = "range";
      range.min = "0.25";
      range.max = "2.0";
      range.step = "0.05";
      range.value = String(speed);
      range.setAttribute("aria-label", "Background video speed");
      range.addEventListener("pointerdown", () => { isInteracting = true; });
      range.addEventListener("pointerup", () => { isInteracting = false; });
      range.addEventListener("input", (e) => {
        const v = Number(e.target.value);
        valEl.textContent = formatSpeed(v);
        applySpeedToVideos(v);
        const dockSpeed = dockEl && dockEl.querySelector('[data-dock="speed"] span');
        if (dockSpeed) dockSpeed.textContent = formatSpeed(v);
      });
      range.addEventListener("change", (e) => {
        isInteracting = false;
        setVideoSpeed(Number(e.target.value));
      });
      pop.appendChild(range);

      const presets = makeEl("div", "sg-track sg-track-4");
      SPEED_PRESETS.forEach((pv) => {
        const pb = makeEl("button", "sg-seg-btn" + (Math.abs(speed - pv) < 0.03 ? " is-active" : ""), `${pv}×`);
        pb.type = "button";
        pb.addEventListener("click", async () => {
          await setVideoSpeed(pv);
          openMicroPop("speed");
        });
        presets.appendChild(pb);
      });
      pop.appendChild(presets);
    } else if (key === "color") {
      pop.setAttribute("aria-label", "Lyric Text Color");
      const h = makeEl("div", "sg-pop-head");
      h.appendChild(makeEl("span", "sg-pop-title", "Text Color"));
      h.appendChild(makeEl("span", "sg-pop-val", textColor ? textColor.toUpperCase() : "Auto"));
      pop.appendChild(h);

      const row = makeEl("div", "sg-color-row");
      const autoBtn = makeEl("button", "sg-auto-chip" + (!textColor ? " is-active" : ""), "Auto");
      autoBtn.type = "button";
      autoBtn.addEventListener("click", () => setTextColor(""));
      row.appendChild(autoBtn);

      COLOR_SWATCHES.forEach((sw) => {
        const sb = makeEl("button", "sg-swatch" + (textColor.toUpperCase() === sw.hex ? " is-active" : ""));
        sb.type = "button";
        sb.style.background = sw.hex;
        sb.title = sw.label;
        sb.setAttribute("aria-label", `Set text color to ${sw.label}`);
        sb.addEventListener("click", () => setTextColor(sw.hex));
        row.appendChild(sb);
      });

      const picker = document.createElement("input");
      picker.type = "color";
      picker.className = "sg-picker";
      picker.value = /^#[0-9a-fA-F]{6}$/.test(textColor) ? textColor : "#ffffff";
      picker.title = "Custom color";
      picker.addEventListener("focus", () => { isInteracting = true; });
      picker.addEventListener("blur", () => { isInteracting = false; });
      picker.addEventListener("input", (e) => applyTextColor(e.target.value));
      picker.addEventListener("change", (e) => {
        isInteracting = false;
        setTextColor(e.target.value);
      });
      row.appendChild(picker);
      pop.appendChild(row);
    } else if (key === "media") {
      pop.setAttribute("aria-label", "Church Logo and Photo Upload");
      const h = makeEl("div", "sg-pop-head");
      h.appendChild(makeEl("span", "sg-pop-title", "Church Logo"));
      pop.appendChild(h);
      const lrow = makeEl("div", "sg-logo-row");
      if (hasLogo) {
        const thumb = makeEl("div", "sg-logo-thumb");
        const img = document.createElement("img");
        img.src = st.display_logo;
        img.alt = "Church logo preview";
        thumb.appendChild(img);
        lrow.appendChild(thumb);
      }
      const upLogoBtn = makeEl("button", "sg-btn", hasLogo ? "Change" : "Upload Logo");
      upLogoBtn.type = "button";
      upLogoBtn.style.flex = "1";
      upLogoBtn.addEventListener("click", () => logoInputEl && logoInputEl.click());
      lrow.appendChild(upLogoBtn);
      if (hasLogo) {
        const rmBtn = makeEl("button", "sg-btn is-danger", "Remove");
        rmBtn.type = "button";
        rmBtn.addEventListener("click", removeLogo);
        lrow.appendChild(rmBtn);
      }
      pop.appendChild(lrow);
      pop.appendChild(makeEl("div", "sg-pop-div"));
      const phBtn = makeEl("button", "sg-btn", "+ Upload Photo Background");
      phBtn.type = "button";
      phBtn.style.width = "100%";
      phBtn.addEventListener("click", () => photoInputEl && photoInputEl.click());
      pop.appendChild(phBtn);
    }

    document.body.appendChild(pop);
    popEl = pop;
    renderDock(true);
    const anchor = dockEl && dockEl.querySelector(`[data-dock="${key}"]`);
    positionMicroPop(anchor);
  }

  function toggleMicroPop(key) {
    if (activePopKey === key) closeMicroPop();
    else openMicroPop(key);
  }

  function renderDock(force) {
    if (!dockEl) return;
    const st = lastState || {};
    const speed = typeof st.display_bg_speed === "number" ? st.display_bg_speed : liveSpeed;
    const aspect = ASPECT_RATIOS.includes(st.display_aspect_ratio) ? st.display_aspect_ratio : liveAspect;
    const textColor = typeof st.display_text_color_override === "string" ? st.display_text_color_override : liveTextColor;
    const logoUrl = st.display_logo || "";
    const theme = window.SangeethamTheme ? window.SangeethamTheme.get() : "dark";
    const sig = `${aspect}|${speed}|${textColor}|${logoUrl}|${theme}|${activePopKey}`;
    if (!force && sig === lastDockSig) return;
    lastDockSig = sig;

    dockEl.innerHTML = "";

    // 1. Ratio
    const ratioBtn = makeEl("button", "sg-dock-btn" + (activePopKey === "ratio" ? " is-open" : ""));
    ratioBtn.type = "button";
    ratioBtn.dataset.dock = "ratio";
    ratioBtn.title = "Output aspect ratio";
    ratioBtn.appendChild(makeEl("span", "", aspect));
    ratioBtn.appendChild(makeEl("span", "sg-dock-sub", "RATIO"));
    ratioBtn.addEventListener("click", () => toggleMicroPop("ratio"));
    dockEl.appendChild(ratioBtn);

    // 2. Speed
    const speedBtn = makeEl("button", "sg-dock-btn" + (activePopKey === "speed" ? " is-open" : ""));
    speedBtn.type = "button";
    speedBtn.dataset.dock = "speed";
    speedBtn.title = "Background video speed";
    speedBtn.appendChild(makeEl("span", "", formatSpeed(speed)));
    speedBtn.appendChild(makeEl("span", "sg-dock-sub", "SPEED"));
    speedBtn.addEventListener("click", () => toggleMicroPop("speed"));
    dockEl.appendChild(speedBtn);

    // 3. Text color dot
    const colBtn = makeEl("button", "sg-dock-btn" + (activePopKey === "color" ? " is-open" : ""));
    colBtn.type = "button";
    colBtn.dataset.dock = "color";
    colBtn.title = "Lyric text color";
    const dot = makeEl("span", "sg-dock-dot" + (!textColor ? " is-auto" : ""));
    if (textColor) dot.style.background = textColor;
    colBtn.appendChild(dot);
    colBtn.appendChild(makeEl("span", "sg-dock-sub", "INK"));
    colBtn.addEventListener("click", () => toggleMicroPop("color"));
    dockEl.appendChild(colBtn);

    // 4. Logo / +Pic
    const mediaBtn = makeEl("button", "sg-dock-btn" + (activePopKey === "media" ? " is-open" : ""));
    mediaBtn.type = "button";
    mediaBtn.dataset.dock = "media";
    mediaBtn.title = "Church logo & photo background upload";
    if (logoUrl) {
      const thumb = document.createElement("img");
      thumb.className = "sg-dock-thumb";
      thumb.src = logoUrl;
      thumb.alt = "";
      mediaBtn.appendChild(thumb);
    } else {
      mediaBtn.innerHTML = ICONS.image;
    }
    mediaBtn.appendChild(makeEl("span", "sg-dock-sub", "LOGO"));
    mediaBtn.addEventListener("click", () => toggleMicroPop("media"));
    dockEl.appendChild(mediaBtn);

    // 5. Instant Dark / Light toggle
    const themeBtn = makeEl("button", "sg-dock-btn");
    themeBtn.type = "button";
    themeBtn.dataset.dock = "theme";
    themeBtn.title = theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode";
    themeBtn.setAttribute("aria-label", themeBtn.title);
    themeBtn.innerHTML = theme === "dark" ? ICONS.sun : ICONS.moon;
    themeBtn.appendChild(makeEl("span", "sg-dock-sub", theme === "dark" ? "LIGHT" : "DARK"));
    themeBtn.addEventListener("click", () => {
      if (window.SangeethamTheme) window.SangeethamTheme.set(theme === "dark" ? "light" : "dark");
      renderDock(true);
    });
    dockEl.appendChild(themeBtn);
  }

  function renderDeck(force) {
    renderProgramBus(force);
    renderBgCard(force);
    renderDock(force);
  }

  // ---------------------------------------------------------------------------
  // Slides Panel "Edit Lyrics" Button + Modal
  // ---------------------------------------------------------------------------
  function closeEditLyricsModal() {
    const bd = document.getElementById("sg-edit-lyrics-backdrop");
    if (bd) bd.remove();
  }

  async function openEditLyricsModal() {
    const activeSong = lastState && lastState.active_song;
    if (!activeSong || !activeSong.id) {
      showToast("Select a song first to edit its lyrics.", true);
      return;
    }
    const songId = activeSong.id;
    const prevSec = activeSong.section_id || null;
    const prevLine = typeof activeSong.line_index === "number" ? activeSong.line_index : 0;

    let initialText = "";
    try {
      const res = await fetch(`/api/v1/songs/${encodeURIComponent(songId)}/format`);
      if (!res.ok) throw new Error("Could not load song lyrics.");
      const data = await res.json();
      initialText = data.text || "";
    } catch (e) {
      showToast(e.message || "Could not load lyrics.", true);
      return;
    }

    closeEditLyricsModal();
    const bd = makeEl("div");
    bd.id = "sg-edit-lyrics-backdrop";
    bd.setAttribute("role", "dialog");
    bd.setAttribute("aria-modal", "true");
    bd.setAttribute("aria-label", "Edit Lyrics");
    bd.addEventListener("click", (e) => {
      if (e.target === bd) closeEditLyricsModal();
    });

    const card = makeEl("div");
    card.id = "sg-edit-lyrics-card";

    const head = makeEl("div", "sg-el-head");
    const titles = makeEl("div");
    titles.appendChild(makeEl("div", "sg-el-title", "Edit Lyrics"));
    titles.appendChild(
      makeEl(
        "div",
        "sg-el-sub",
        `${activeSong.title || "Song"} — Keep section headers like [Verse 1] / [Chorus]. Changes update slides live.`
      )
    );
    const closeBtn = makeEl("button", "sg-el-close", "×");
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "Close");
    closeBtn.addEventListener("click", closeEditLyricsModal);
    head.appendChild(titles);
    head.appendChild(closeBtn);

    const ta = document.createElement("textarea");
    ta.className = "sg-el-textarea";
    ta.value = initialText;
    ta.spellcheck = false;

    const foot = makeEl("div", "sg-el-foot");
    const cancelBtn = makeEl("button", "sg-btn sg-modal-cancel", "Cancel");
    cancelBtn.type = "button";
    cancelBtn.addEventListener("click", closeEditLyricsModal);

    const saveBtn = makeEl("button", "sg-btn sg-modal-ok", "Save Lyrics");
    saveBtn.type = "button";
    saveBtn.style.background = "var(--accent)";
    saveBtn.style.borderColor = "var(--accent)";
    saveBtn.style.color = "#ffffff";
    saveBtn.addEventListener("click", async () => {
      const txt = ta.value.trim();
      if (!txt) {
        showToast("Lyrics cannot be empty.", true);
        return;
      }
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving…";
      try {
        const res = await fetch(`/api/v1/songs/${encodeURIComponent(songId)}/format`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: txt, fallback_title: activeSong.title || "Untitled Song" }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || !out.ok) throw new Error(out.detail || "Save failed.");
        // Re-select song to push fresh sections & lyrics to Operator + HDMI Display
        await sendCmd("jump_to_song", { song_id: songId });
        if (prevSec) {
          sendCmd("jump_to_line", { section_id: prevSec, line_index: prevLine }).catch(() => {});
        }
        await refreshStateAndBgs();
        closeEditLyricsModal();
        showToast("Lyrics saved & updated live.", false);
      } catch (e) {
        saveBtn.disabled = false;
        saveBtn.textContent = "Save Lyrics";
        showToast(e.message || "Could not save lyrics.", true);
      }
    });

    foot.appendChild(cancelBtn);
    foot.appendChild(saveBtn);
    card.appendChild(head);
    card.appendChild(ta);
    card.appendChild(foot);
    bd.appendChild(card);
    document.body.appendChild(bd);
    setTimeout(() => ta.focus(), 40);
  }

  function mountEditLyricsButton() {
    const path = (window.location.pathname || "").toLowerCase();
    if (
      path.startsWith("/display") ||
      path.startsWith("/remote") ||
      path.startsWith("/stage") ||
      path.startsWith("/lower-third")
    ) {
      return;
    }
    const panel = document.querySelector('[data-tour="panel-slides"]');
    if (!panel) return;
    const head = panel.querySelector("header.dw-panel-head, .dw-panel-head");
    if (!head || head.querySelector(".sg-edit-lyrics-btn")) return;

    const btn = makeEl("button", "sg-edit-lyrics-btn", "Edit Lyrics");
    btn.type = "button";
    btn.title = "Edit the current song's lyrics and slides";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      openEditLyricsModal();
    });
    const lastChild = head.lastElementChild;
    // Never reparent React's own child (e.g. SPAN.tabular) — doing so crashes
    // ReactDOM removeChild when switching to the Bible tab.
    if (lastChild && !lastChild.classList.contains("dw-panel-head-left")) {
      head.insertBefore(btn, lastChild);
    } else {
      head.appendChild(btn);
    }
  }

  function tryMount() {
    mountEditLyricsButton();
    const path = (window.location.pathname || "").toLowerCase();
    if (
      path.startsWith("/display") ||
      path.startsWith("/remote") ||
      path.startsWith("/stage") ||
      path.startsWith("/lower-third")
    ) {
      return;
    }
    if (document.getElementById("sg-program-bus")) return;
    const ctrlBody =
      document.querySelector('[data-tour="panel-controls"] .dw-ctrl-clean') ||
      [...document.querySelectorAll(".dw-ctrl-clean")].find((el) => el.querySelector(".dw-ctrl-step"));
    if (!ctrlBody) return;

    // Remove legacy nodes if hot-reloading over older script
    ["sg-media-box", "sg-screen-bar", "sg-ctrl-theme-foot"].forEach((id) => {
      const old = document.getElementById(id);
      if (old) old.remove();
    });

    // Hidden file inputs kept on body so popovers can trigger them reliably
    photoInputEl = document.createElement("input");
    photoInputEl.type = "file";
    photoInputEl.accept = "image/*";
    photoInputEl.style.display = "none";
    photoInputEl.addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (f) uploadPhotoBgFile(f);
      e.target.value = "";
    });

    logoInputEl = document.createElement("input");
    logoInputEl.type = "file";
    logoInputEl.accept = "image/*";
    logoInputEl.style.display = "none";
    logoInputEl.addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      if (f) uploadLogoFile(f);
      e.target.value = "";
    });
    document.body.appendChild(photoInputEl);
    document.body.appendChild(logoInputEl);

    busEl = makeEl("div");
    busEl.id = "sg-program-bus";
    ctrlBody.appendChild(busEl);

    voiceBgEl = makeEl("div");
    voiceBgEl.id = "sg-voice-tile-bg";
    voiceBgEl.setAttribute("aria-hidden", "true");
    ctrlBody.appendChild(voiceBgEl);

    bgCardEl = makeEl("div");
    bgCardEl.id = "sg-bg-card";
    ctrlBody.appendChild(bgCardEl);

    dockEl = makeEl("div");
    dockEl.id = "sg-dock";
    ctrlBody.appendChild(dockEl);

    renderDeck(true);
    updateSlidePositionBadge();
    refreshStateAndBgs().then(() => {
      renderDeck(true);
      updateSlidePositionBadge();
    });
  }

  function boot() {
    window.addEventListener("sg-theme-change", () => renderDock(true));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (document.getElementById("sg-edit-lyrics-backdrop")) closeEditLyricsModal();
        else if (activePopKey) closeMicroPop();
      }
    });
    document.addEventListener("pointerdown", (e) => {
      if (!activePopKey) return;
      if (popEl && popEl.contains(e.target)) return;
      if (dockEl && dockEl.contains(e.target)) return;
      closeMicroPop();
    });
    window.addEventListener("resize", () => {
      if (activePopKey && popEl) {
        const anchor = dockEl && dockEl.querySelector(`[data-dock="${activePopKey}"]`);
        positionMicroPop(anchor);
      }
    });
    startMediaObserver();
    mountMissingBgStages();
    refreshStateAndBgs().then(() => {
      mountMissingBgStages();
      tryMount();
      connectStateWs();
    });
    const mountObs = new MutationObserver(tryMount);
    mountObs.observe(document.documentElement, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();

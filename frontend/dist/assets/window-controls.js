(function () {
  const THEME_KEY = "sangeetham_theme_v1";

  function getTheme() {
    try {
      return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark";
    } catch {
      return "dark";
    }
  }

  function setTheme(next) {
    const mode = next === "light" ? "light" : "dark";
    try {
      localStorage.setItem(THEME_KEY, mode);
    } catch {}
    const path = (window.location.pathname || "").toLowerCase();
    if (!path.startsWith("/display") && !path.startsWith("/stage") && !path.startsWith("/lower-third")) {
      document.documentElement.dataset.theme = mode;
      const meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute("content", mode === "light" ? "#edf0f4" : "#101114");
    }
    window.dispatchEvent(new CustomEvent("sg-theme-change", { detail: { theme: mode } }));
    return mode;
  }

  function toggleTheme() {
    return setTheme(getTheme() === "light" ? "dark" : "light");
  }

  window.SangeethamTheme = { get: getTheme, set: setTheme, toggle: toggleTheme };

  function showModal({ title, message, confirmText = "OK", cancelText = null }) {
    return new Promise((resolve) => {
      const existing = document.getElementById("sg-modal-backdrop");
      if (existing) existing.remove();

      const backdrop = document.createElement("div");
      backdrop.id = "sg-modal-backdrop";
      backdrop.setAttribute("role", "dialog");
      backdrop.setAttribute("aria-modal", "true");
      backdrop.setAttribute("aria-labelledby", "sg-modal-title");

      const card = document.createElement("div");
      card.id = "sg-modal-card";

      const header = document.createElement("div");
      header.className = "sg-modal-header";
      const badge = document.createElement("img");
      badge.className = "sg-modal-badge-img";
      badge.src = "/assets/brand/brand-mark.png";
      badge.alt = "Sangeetham";
      const h = document.createElement("h3");
      h.id = "sg-modal-title";
      h.textContent = title;
      header.appendChild(badge);
      header.appendChild(h);

      const body = document.createElement("p");
      body.className = "sg-modal-body";
      body.textContent = message;

      const actions = document.createElement("div");
      actions.className = "sg-modal-actions";

      const close = (val) => {
        document.removeEventListener("keydown", onKey);
        backdrop.remove();
        resolve(val);
      };

      const onKey = (e) => {
        if (e.key === "Escape") close(false);
        if (e.key === "Enter") close(true);
      };

      if (cancelText) {
        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "sg-modal-btn sg-modal-cancel";
        cancelBtn.textContent = cancelText;
        cancelBtn.addEventListener("click", () => close(false));
        actions.appendChild(cancelBtn);
      }

      const okBtn = document.createElement("button");
      okBtn.type = "button";
      okBtn.className = "sg-modal-btn sg-modal-ok";
      okBtn.textContent = confirmText;
      okBtn.addEventListener("click", () => close(true));
      actions.appendChild(okBtn);

      card.appendChild(header);
      card.appendChild(body);
      card.appendChild(actions);
      backdrop.appendChild(card);
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) close(false);
      });
      document.addEventListener("keydown", onKey);
      document.body.appendChild(backdrop);
      okBtn.focus();
    });
  }

  function getTauriHandles() {
    const win =
      window.__TAURI__ &&
      window.__TAURI__.window &&
      typeof window.__TAURI__.window.getCurrentWindow === "function"
        ? window.__TAURI__.window.getCurrentWindow()
        : null;
    const invoke =
      window.__TAURI__ &&
      window.__TAURI__.core &&
      typeof window.__TAURI__.core.invoke === "function"
        ? window.__TAURI__.core.invoke
        : null;
    return { win, invoke };
  }

  async function doWinAction(method, fallbackCmd) {
    const { win, invoke } = getTauriHandles();
    if (invoke) {
      try {
        await invoke(fallbackCmd);
        return;
      } catch (err) {
        console.warn("Tauri command failed, trying window API:", fallbackCmd, err);
      }
    }
    if (win && typeof win[method] === "function") {
      try {
        await win[method]();
      } catch (err) {
        console.error("Tauri window action failed:", method, err);
      }
    }
  }

  function replaceNavbarLogoMark() {
    const brandBtn = document.querySelector("header.vs-menubar .vs-brand-mini");
    if (!brandBtn || brandBtn.dataset.sgBrandReplaced === "1") return;
    const firstSvg = brandBtn.querySelector("svg, .vs-brand-mark");
    const firstDiv = !firstSvg ? brandBtn.querySelector("div") : null;
    const target = firstSvg || firstDiv;
    if (!target) return;
    const img = document.createElement("img");
    img.src = "/assets/brand/brand-mark.png";
    img.alt = "Sangeetham";
    img.className = "sg-brand-img";
    target.replaceWith(img);
    brandBtn.dataset.sgBrandReplaced = "1";
  }

  async function runUpdateCheck() {
    try {
      const res = await fetch("/api/v1/updates/check");
      const data = await res.json();
      if (!data.ok) {
        await showModal({
          title: "Update Check",
          message: data.error || "Could not check for updates.",
        });
        return;
      }
      if (!data.update_available) {
        await showModal({
          title: "Sangeetham is Up to Date",
          message: "You are running the latest version (v" + data.current_version + ").",
        });
        return;
      }
      const ok = await showModal({
        title: "Update Available",
        message:
          "Version v" +
          data.latest_version +
          " is available (current: v" +
          data.current_version +
          ").\n\nDownload and install it now?",
        confirmText: "Download & Install",
        cancelText: "Later",
      });
      if (ok && data.asset_url) {
        const inst = await fetch("/api/v1/updates/install", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            asset_url: data.asset_url,
            asset_name: data.asset_name || "Sangeetham-Setup.exe",
          }),
        });
        const r = await inst.json();
        await showModal({
          title: r.ok ? "Installer Launched" : "Update Failed",
          message: r.message || r.error || "Installer started.",
        });
      } else if (ok && data.html_url) {
        window.open(data.html_url, "_blank");
      }
    } catch {
      await showModal({
        title: "Update Check",
        message: "Could not reach the update server. Check your internet connection.",
      });
    }
  }

  async function runCatalogDownload() {
    try {
      const st = await fetch("/api/v1/songs/catalog-status").then((r) => r.json());
      const ok = await showModal({
        title: "Download Song Catalog",
        message:
          "Songs currently in database: " +
          (st.song_count ?? 0) +
          "\n\nDownload and import the latest song catalog into your local database? Duplicates are skipped automatically.",
        confirmText: "Download & Import",
        cancelText: "Cancel",
      });
      if (!ok) return;
      const res = await fetch("/api/v1/songs/download-catalog", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        await showModal({
          title: "Song Catalog Updated",
          message:
            "Added: " +
            data.added +
            "\nDuplicates skipped: " +
            data.skipped_duplicates +
            "\nTotal songs in database: " +
            data.total_songs,
          confirmText: "Reload Library",
        });
        window.location.reload();
      } else {
        await showModal({
          title: "Download Failed",
          message:
            data.detail || data.error?.message || "Could not download the song catalog.",
        });
      }
    } catch {
      await showModal({
        title: "Download Failed",
        message: "Could not connect to the local Sangeetham backend.",
      });
    }
  }

  async function runUninstall() {
    const { invoke } = getTauriHandles();
    const ok = await showModal({
      title: "Uninstall Sangeetham",
      message:
        "This will close Sangeetham and open the Windows uninstaller.\n\nTip: Export your database backup first if you want to keep your songs and playlists.",
      confirmText: "Open Uninstaller",
      cancelText: "Cancel",
    });
    if (!ok) return;
    if (!invoke) {
      await showModal({
        title: "Uninstaller Unavailable",
        message: "Use Windows Settings → Apps → Installed apps → Sangeetham → Uninstall.",
      });
      return;
    }
    try {
      await invoke("launch_uninstaller");
    } catch (err) {
      await showModal({
        title: "Uninstaller Unavailable",
        message: String(
          err ||
            "Could not locate uninstall.exe. Use Windows Settings → Apps → Installed apps → Sangeetham → Uninstall."
        ),
      });
    }
  }

  function makeSettingsAction(label, onClick, isDanger) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "vss-tree-item sg-settings-action" + (isDanger ? " is-danger" : "");
    b.textContent = label;
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      onClick();
    });
    return b;
  }

  function mountSettingsActions() {
    const tree = document.querySelector(".vss-tree");
    if (!tree || tree.querySelector("#sg-settings-actions")) return;

    const { invoke } = getTauriHandles();
    const wrap = document.createElement("div");
    wrap.id = "sg-settings-actions";

    const grp = document.createElement("div");
    grp.className = "vss-tree-group";
    grp.textContent = "App & Maintenance";
    wrap.appendChild(grp);

    const themeBtn = makeSettingsAction(
      getTheme() === "light" ? "Switch to Dark Mode" : "Switch to Light Mode",
      () => {
        const next = toggleTheme();
        themeBtn.textContent = next === "light" ? "Switch to Dark Mode" : "Switch to Light Mode";
      }
    );
    window.addEventListener("sg-theme-change", (e) => {
      const m = e.detail && e.detail.theme;
      if (m) themeBtn.textContent = m === "light" ? "Switch to Dark Mode" : "Switch to Light Mode";
    });
    wrap.appendChild(themeBtn);

    wrap.appendChild(
      makeSettingsAction("Open Setup Wizard", () => {
        if (window.SangeethamSetupWizard && typeof window.SangeethamSetupWizard.open === "function") {
          window.SangeethamSetupWizard.open({ force: true });
        }
      })
    );
    wrap.appendChild(makeSettingsAction("Download Song Catalog", runCatalogDownload));
    wrap.appendChild(makeSettingsAction("Check for Updates", runUpdateCheck));

    if (invoke) {
      wrap.appendChild(makeSettingsAction("Uninstall Sangeetham", runUninstall, true));
    }

    tree.appendChild(wrap);
  }

  function wireFramelessTitlebarDrag() {
    const isInteractive = (el) =>
      Boolean(
        el &&
          el.closest &&
          el.closest("button, a, input, select, textarea, [role='menuitem'], #sangeetham-win-controls")
      );

    const attach = () => {
      const header = document.querySelector("header.vs-menubar");
      if (!header || header.dataset.sgDragWired === "1") return;
      header.dataset.sgDragWired = "1";
      header.setAttribute("data-tauri-drag-region", "");

      header.addEventListener("mousedown", (e) => {
        if (e.button === 0 && !isInteractive(e.target)) {
          doWinAction("startDragging", "window_start_dragging");
        }
      });
      header.addEventListener("dblclick", (e) => {
        if (!isInteractive(e.target)) {
          doWinAction("toggleMaximize", "window_toggle_maximize");
        }
      });
    };

    attach();
    const obs = new MutationObserver(attach);
    obs.observe(document.documentElement, { childList: true, subtree: true });
  }

  function initControls() {
    const path = (window.location.pathname || "").toLowerCase();
    if (path.startsWith("/display") || path.startsWith("/remote")) return;

    replaceNavbarLogoMark();
    mountSettingsActions();
    const obs = new MutationObserver(() => {
      replaceNavbarLogoMark();
      mountSettingsActions();
    });
    obs.observe(document.documentElement, { childList: true, subtree: true });

    const { win: tauriWin, invoke: tauriInvoke } = getTauriHandles();
    const inTauri = Boolean(tauriWin || tauriInvoke);
    document.body.classList.add(inTauri ? "sg-has-tauri-controls" : "sg-has-web-controls");

    if (!inTauri) return;
    if (document.getElementById("sangeetham-win-controls")) return;

    wireFramelessTitlebarDrag();

    const bar = document.createElement("div");
    bar.id = "sangeetham-win-controls";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", "Window controls");

    const makeBtn = (label, title, cls, onClick) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "sg-win-btn " + (cls || "");
      b.textContent = label;
      b.title = title;
      b.setAttribute("aria-label", title);
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        onClick();
      });
      return b;
    };

    bar.appendChild(
      makeBtn("—", "Minimize window", "", () => doWinAction("minimize", "window_minimize"))
    );
    bar.appendChild(
      makeBtn("□", "Maximize / Restore window", "", () =>
        doWinAction("toggleMaximize", "window_toggle_maximize")
      )
    );
    bar.appendChild(
      makeBtn("×", "Close window", "sg-close-btn", () => doWinAction("close", "window_close"))
    );

    document.body.appendChild(bar);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initControls);
  } else {
    initControls();
  }
})();

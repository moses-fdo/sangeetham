(function () {
  const DONE_KEY = "sangeetham_onboarding_done_v1";

  function safeGet(key, fallback) {
    try {
      const v = localStorage.getItem(key);
      return v === null ? fallback : v;
    } catch {
      return fallback;
    }
  }

  function safeSet(key, val) {
    try {
      localStorage.setItem(key, val);
    } catch {}
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function openOnboardingWizard(options) {
    const existing = document.getElementById("sg-wiz-backdrop");
    if (existing) existing.remove();

    const state = {
      stepId: "welcome",
      voiceChoice: "manual", // "sarvam" | "offline" | "manual"
      subView: null,         // null | "sarvam" | "offline"
      apiKey: "",
      apiStatus: null,       // null | { ok: bool, msg: string }
      savingKey: false,
      offlineModel: "small", // updated from real PC specs
      offlineSpecs: null,
      offlineCatalog: [],
      offlineDlMsg: null,
      offlineShowPicker: false,
      devices: [],
      deviceIndex: null,
      micStatus: "idle",     // "idle" | "testing" | "ok" | "silent" | "loud"
      micLevel: 0,
      screenAnswer: null,    // null | "yes" | "no"
      pairing: null,
      searchQuery: "",
      searchSongs: [],
      searchBible: [],
      searchTimer: null,
      practiceSlide: 0,
      practiceBlank: false,
      micStream: null,
      micRaf: null,
    };

    const SAMPLE_SLIDES = [
      "உம்மைத் துதிப்பேன் கர்த்தாதி கர்த்தரே",
      "என்றென்றும் உம்மை உயர்த்திடுவேன்",
      "ஆராதனை ஆராதனை துதி ஆராதனை",
      "அல்லேலூயா அல்லேலூயா ஆமென்",
    ];

    const OFFLINE_MODELS = [
      { id: "tiny", name: "Small / Fast (tiny)", size: "~75 MB", spec: "Best for older laptops (4 GB RAM, CPU only)" },
      { id: "base", name: "Balanced Light (base)", size: "~145 MB", spec: "Good for 4–8 GB RAM, CPU only" },
      { id: "small", name: "Mid-range (small)", size: "~465 MB", spec: "Best for 8–16 GB RAM or 4 GB GPU" },
      { id: "large-v3-turbo", name: "High-end (large-v3-turbo)", size: "~1.6 GB", spec: "Best for 16+ GB RAM & RTX 3060+ GPU" },
    ];

    // Auto-pick best offline model heuristic from browser hints
    (function autoPickModel() {
      const mem = navigator.deviceMemory || 8;
      const cores = navigator.hardwareConcurrency || 4;
      if (mem <= 4 || cores <= 2) state.offlineModel = "base";
      else if (mem >= 16 && cores >= 8) state.offlineModel = "large-v3-turbo";
      else state.offlineModel = "small";
    })();

    function getStepOrder() {
      if (state.voiceChoice === "manual") {
        return ["welcome", "voice", "screen", "service", "remote", "practice"];
      }
      return ["welcome", "voice", "mic", "screen", "service", "remote", "practice"];
    }

    function stopMicMonitor() {
      if (state.micRaf) {
        cancelAnimationFrame(state.micRaf);
        state.micRaf = null;
      }
      if (state.micStream) {
        state.micStream.getTracks().forEach((t) => {
          try { t.stop(); } catch {}
        });
        state.micStream = null;
      }
    }

    function closeWizard(markDone) {
      stopMicMonitor();
      if (markDone) safeSet(DONE_KEY, "1");
      backdrop.classList.add("is-closing");
      setTimeout(() => backdrop.remove(), 160);
    }

    // Fetch real PC specs & recommended offline model from backend
    fetch("/api/v1/offline/models")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && d.ok && d.specs) {
          state.offlineSpecs = d.specs;
          state.offlineModel = d.specs.recommended_model || state.offlineModel;
          if (Array.isArray(d.models)) state.offlineCatalog = d.models;
          if (state.subView === "offline") render();
        }
      })
      .catch(() => {});

    // Preload devices & pairing info
    fetch("/api/v1/audio/devices")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d && Array.isArray(d.devices)) state.devices = d.devices;
      })
      .catch(() => {});

    fetch("/api/v1/pairing")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          state.pairing = d;
          if (state.stepId === "remote" || state.stepId === "screen") render();
        }
      })
      .catch(() => {});

    const backdrop = el("div", "");
    backdrop.id = "sg-wiz-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-label", "Sangeetham setup guide");

    const card = el("div", "");
    card.id = "sg-wiz-card";
    backdrop.appendChild(card);

    function goNext() {
      stopMicMonitor();
      state.subView = null;
      const order = getStepOrder();
      const idx = order.indexOf(state.stepId);
      if (idx >= 0 && idx < order.length - 1) {
        state.stepId = order[idx + 1];
        render();
      } else {
        closeWizard(true);
      }
    }

    function goBack() {
      stopMicMonitor();
      if (state.subView) {
        state.subView = null;
        render();
        return;
      }
      const order = getStepOrder();
      const idx = order.indexOf(state.stepId);
      if (idx > 0) {
        state.stepId = order[idx - 1];
        render();
      }
    }

    function startMicTest() {
      stopMicMonitor();
      state.micStatus = "testing";
      state.micLevel = 0;
      render();
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        state.micStatus = "silent";
        render();
        return;
      }
      navigator.mediaDevices.getUserMedia({ audio: true })
        .then((stream) => {
          state.micStream = stream;
          const ctx = new (window.AudioContext || window.webkitAudioContext)();
          const src = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 256;
          src.connect(analyser);
          const buf = new Uint8Array(analyser.frequencyBinCount);
          let peak = 0;
          const startAt = performance.now();

          const tick = () => {
            analyser.getByteTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i++) {
              const v = (buf[i] - 128) / 128;
              sum += v * v;
            }
            const rms = Math.sqrt(sum / buf.length);
            const pct = Math.min(100, Math.round(rms * 320));
            state.micLevel = pct;
            if (pct > peak) peak = pct;
            const fill = card.querySelector(".sg-wiz-meter-fill");
            if (fill) fill.style.width = `${pct}%`;

            if (performance.now() - startAt >= 2600) {
              stopMicMonitor();
              try { ctx.close(); } catch {}
              if (peak >= 90) state.micStatus = "loud";
              else if (peak >= 12) state.micStatus = "ok";
              else state.micStatus = "silent";
              render();
              return;
            }
            state.micRaf = requestAnimationFrame(tick);
          };
          state.micRaf = requestAnimationFrame(tick);
        })
        .catch(() => {
          state.micStatus = "silent";
          render();
        });
    }

    function runPracticeSearch(q) {
      const trimmed = (q || "").trim();
      if (!trimmed) {
        state.searchSongs = [];
        state.searchBible = [];
        updatePracticeResults();
        return;
      }
      fetch(`/api/v1/search?q=${encodeURIComponent(trimmed)}&limit=4`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (!d) return;
          state.searchSongs = d.songs || [];
          state.searchBible = d.bible || [];
          updatePracticeResults();
        })
        .catch(() => {});
    }

    function updatePracticeResults() {
      const box = card.querySelector(".sg-wiz-search-results");
      if (!box) return;
      box.innerHTML = "";
      if (!state.searchQuery.trim()) return;
      if (!state.searchSongs.length && !state.searchBible.length) {
        box.appendChild(el("div", "sg-wiz-empty", "No matches found. Try another line or reference."));
        return;
      }
      state.searchSongs.slice(0, 2).forEach((s) => {
        const row = el("div", "sg-wiz-res-row");
        row.appendChild(el("span", "sg-wiz-res-tag", "Song"));
        const txt = el("div", "sg-wiz-res-text");
        txt.appendChild(el("strong", "", s.title));
        if (s.matched_line) txt.appendChild(el("div", "sg-wiz-res-sub", s.matched_line));
        row.appendChild(txt);
        box.appendChild(row);
      });
      state.searchBible.slice(0, 2).forEach((v) => {
        const row = el("div", "sg-wiz-res-row");
        row.appendChild(el("span", "sg-wiz-res-tag is-bible", "Bible"));
        const txt = el("div", "sg-wiz-res-text");
        txt.appendChild(el("strong", "", `${v.translation_code} ${v.book_name} ${v.chapter}:${v.verse}`));
        txt.appendChild(el("div", "sg-wiz-res-sub", v.text));
        row.appendChild(txt);
        box.appendChild(row);
      });
    }

    function renderHeader(order, stepNum) {
      const top = el("div", "sg-wiz-top");
      const brand = el("div", "sg-wiz-brand");
      brand.appendChild(el("span", "sg-wiz-logo", "S"));
      brand.appendChild(el("span", "sg-wiz-brand-title", "Sangeetham"));
      top.appendChild(brand);

      const meta = el("span", "sg-wiz-step-meta", `Step ${stepNum} of ${order.length}`);
      top.appendChild(meta);

      const helpLink = el("a", "sg-wiz-help-link", "Need help?");
      helpLink.href = "/tutorial";
      helpLink.target = "_blank";
      helpLink.rel = "noopener";
      top.appendChild(helpLink);
      card.appendChild(top);

      const prog = el("div", "sg-wiz-progress");
      order.forEach((id, i) => {
        const dot = el("span", "sg-wiz-dot" + (i < stepNum ? " is-active" : ""));
        prog.appendChild(dot);
      });
      card.appendChild(prog);
    }

    function renderBody(body) {
      // STEP 1: WELCOME
      if (state.stepId === "welcome") {
        body.appendChild(el("h2", "sg-wiz-h2", "Welcome to Sangeetham"));
        body.appendChild(el("p", "sg-wiz-sub", "Remember any line? That is enough to find it."));

        const feat = el("div", "sg-wiz-callout");
        const ul = el("ul", "sg-wiz-list");
        [
          ["Songs: ", "search by any line of the lyrics. You don't need the title."],
          ["Bible: ", "search by the words of the verse. You don't need the chapter or verse number."],
          ["Type in Tanglish ", "(Tamil written in English letters)."],
        ].forEach(([b, rest]) => {
          const li = el("li");
          li.appendChild(el("strong", "", b));
          li.appendChild(document.createTextNode(rest));
          ul.appendChild(li);
        });
        feat.appendChild(ul);
        body.appendChild(feat);

        body.appendChild(el("h3", "sg-wiz-h3", "How it works"));
        const steps = el("div", "sg-wiz-how");
        [
          ["1", "It listens.", "Someone sings or reads the Bible."],
          ["2", "It finds the words.", "Sangeetham looks for the matching song or verse."],
          ["3", "It shows them.", "The words appear on the big screen."],
        ].forEach(([n, t, d]) => {
          const s = el("div", "sg-wiz-how-item");
          s.appendChild(el("span", "sg-wiz-how-num", n));
          const col = el("div");
          col.appendChild(el("strong", "", t + " "));
          col.appendChild(document.createTextNode(d));
          s.appendChild(col);
          steps.appendChild(s);
        });
        body.appendChild(steps);

        body.appendChild(el("p", "sg-wiz-note", "It can make mistakes. You can always change the screen yourself."));
        body.appendChild(el("p", "sg-wiz-skip-note", "Skip for now? You can change slides yourself. To see this guide again, open Help → Setup Guide."));
        return;
      }

      // STEP 2: CHOOSE HOW SLIDES CHANGE
      if (state.stepId === "voice") {
        if (state.subView === "sarvam") {
          body.appendChild(el("h2", "sg-wiz-h2", "Add your Sarvam code"));
          const ol = el("ol", "sg-wiz-ol");
          ["Press Open Sarvam website and create an account.", "Find your API key and copy it.", "Come back here and press Paste."].forEach((txt) => {
            ol.appendChild(el("li", "", txt));
          });
          body.appendChild(ol);

          const openBtn = el("a", "sg-wiz-btn sg-wiz-btn-ghost", "Open Sarvam website");
          openBtn.href = "https://dashboard.sarvam.ai/";
          openBtn.target = "_blank";
          openBtn.rel = "noopener";
          openBtn.style.marginBottom = "12px";
          openBtn.style.display = "inline-flex";
          body.appendChild(openBtn);

          const row = el("div", "sg-wiz-input-row");
          const inp = el("input", "sg-wiz-input");
          inp.type = "password";
          inp.placeholder = "Paste your Sarvam API key…";
          inp.value = state.apiKey;
          inp.addEventListener("input", (e) => { state.apiKey = e.target.value; });

          const pasteBtn = el("button", "sg-wiz-btn", "Paste");
          pasteBtn.type = "button";
          pasteBtn.addEventListener("click", async () => {
            try {
              const clip = await navigator.clipboard.readText();
              if (clip) {
                state.apiKey = clip.trim();
                inp.value = state.apiKey;
              }
            } catch {}
          });

          const saveBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", state.savingKey ? "Checking…" : "Connect");
          saveBtn.type = "button";
          saveBtn.disabled = state.savingKey;
          saveBtn.addEventListener("click", async () => {
            const key = state.apiKey.trim();
            if (!key) {
              state.apiStatus = { ok: false, msg: "That code didn't work. Copy the whole code and try again." };
              render();
              return;
            }
            state.savingKey = true;
            render();
            try {
              const res = await fetch("/api/v1/audio/configure", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ api_key: key }),
              });
              if (res.ok) {
                state.voiceChoice = "sarvam";
                state.apiStatus = { ok: true, msg: "Connected." };
              } else {
                state.apiStatus = { ok: false, msg: "That code didn't work. Copy the whole code and try again." };
              }
            } catch {
              state.apiStatus = { ok: false, msg: "That code didn't work. Copy the whole code and try again." };
            } finally {
              state.savingKey = false;
              render();
            }
          });

          row.appendChild(inp);
          row.appendChild(pasteBtn);
          row.appendChild(saveBtn);
          body.appendChild(row);

          if (state.apiStatus) {
            body.appendChild(el("div", "sg-wiz-msg " + (state.apiStatus.ok ? "is-ok" : "is-err"), state.apiStatus.msg));
          }
          return;
        }

        if (state.subView === "offline") {
          const catalog = state.offlineCatalog.length ? state.offlineCatalog : OFFLINE_MODELS;
          const picked = catalog.find((m) => m.id === state.offlineModel) || catalog[2] || catalog[0];
          const specText = state.offlineSpecs
            ? ` (${state.offlineSpecs.ram_gb} GB RAM · ${state.offlineSpecs.cpu_cores} cores${state.offlineSpecs.has_cuda ? " · GPU ready" : " · CPU"})`
            : "";
          body.appendChild(el("h2", "sg-wiz-h2", "Download the listening file"));
          body.appendChild(
            el("p", "sg-wiz-sub", `We checked your computer${specText} and picked the right one for it: ${picked.size}. Keep the internet on until it finishes.`)
          );
          const pickBox = el("div", "sg-wiz-callout");
          pickBox.appendChild(el("strong", "", picked.name));
          pickBox.appendChild(el("div", "sg-wiz-muted", picked.spec));
          body.appendChild(pickBox);

          const dlBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Download");
          dlBtn.type = "button";
          dlBtn.addEventListener("click", async () => {
            state.voiceChoice = "offline";
            safeSet("sangeetham_offline_model_pref", state.offlineModel);
            state.offlineDlMsg = { ok: true, msg: `Starting download of ${picked.name}…` };
            render();
            try {
              const res = await fetch("/api/v1/offline/download", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ model_id: state.offlineModel }),
              });
              const d = await res.json().catch(() => ({}));
              if (!res.ok) {
                state.offlineDlMsg = { ok: false, msg: d.detail || "Could not start download." };
                render();
                return;
              }
              const poll = setInterval(async () => {
                try {
                  const sr = await fetch("/api/v1/offline/download/status");
                  const sd = await sr.json();
                  if (sd.status === "done") {
                    clearInterval(poll);
                    state.offlineDlMsg = { ok: true, msg: `Downloaded ${picked.name}! Ready for offline use.` };
                    render();
                  } else if (sd.status === "error") {
                    clearInterval(poll);
                    state.offlineDlMsg = { ok: false, msg: `Download failed: ${sd.error}` };
                    render();
                  }
                } catch {
                  clearInterval(poll);
                }
              }, 1500);
            } catch {
              state.offlineDlMsg = { ok: false, msg: "Could not reach backend to start download." };
              render();
            }
          });
          body.appendChild(dlBtn);

          const toggle = el("button", "sg-wiz-link-btn", state.offlineShowPicker ? "Hide model list" : "Choose a different one");
          toggle.type = "button";
          toggle.style.marginLeft = "12px";
          toggle.addEventListener("click", () => {
            state.offlineShowPicker = !state.offlineShowPicker;
            render();
          });
          body.appendChild(toggle);

          if (state.offlineDlMsg) {
            body.appendChild(el("div", "sg-wiz-msg " + (state.offlineDlMsg.ok ? "is-ok" : "is-err"), state.offlineDlMsg.msg));
          }

          if (state.offlineShowPicker) {
            const list = el("div", "sg-wiz-model-list");
            catalog.forEach((m) => {
              const b = el("button", "sg-wiz-model-row" + (m.id === state.offlineModel ? " is-selected" : ""));
              b.type = "button";
              const label = `${m.name} (${m.size})${m.recommended ? " — Recommended" : ""}`;
              b.appendChild(el("strong", "", label));
              b.appendChild(el("div", "sg-wiz-muted", m.spec));
              b.addEventListener("click", () => {
                state.offlineModel = m.id;
                render();
              });
              list.appendChild(b);
            });
            body.appendChild(list);
          }
          return;
        }

        body.appendChild(el("h2", "sg-wiz-h2", "Who should change the slides?"));
        body.appendChild(el("p", "sg-wiz-sub", "Pick one. You can change it later in Settings."));

        const grid = el("div", "sg-wiz-cards");

        // Card 1: Internet (Sarvam)
        const c1 = el("div", "sg-wiz-card" + (state.voiceChoice === "sarvam" ? " is-selected" : ""));
        const h1 = el("div", "sg-wiz-card-head");
        h1.appendChild(el("strong", "", "Listen using the internet"));
        h1.appendChild(el("span", "sg-wiz-badge", "Best results"));
        c1.appendChild(h1);
        c1.appendChild(el("p", "sg-wiz-card-p", "If you are willing to pay, this is the better choice. Sangeetham follows the singing or reading for you."));
        const u1 = el("ul", "sg-wiz-card-list");
        [
          "Good for Tamil, and Tamil mixed with English",
          "Needs internet",
          "Sends the service audio to a company called Sarvam AI",
          "Free to start, paid after the free amount is used",
          "One-time setup: you need a secret code (called an API key) from Sarvam",
        ].forEach((x) => u1.appendChild(el("li", "", x)));
        c1.appendChild(u1);
        const b1 = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Set this up");
        b1.type = "button";
        b1.addEventListener("click", () => {
          state.voiceChoice = "sarvam";
          state.subView = "sarvam";
          render();
        });
        c1.appendChild(b1);
        grid.appendChild(c1);

        // Card 2: Offline
        const c2 = el("div", "sg-wiz-card" + (state.voiceChoice === "offline" ? " is-selected" : ""));
        c2.appendChild(el("strong", "", "Listen without internet"));
        c2.appendChild(el("p", "sg-wiz-card-p", "Sangeetham follows along using only this computer."));
        const u2 = el("ul", "sg-wiz-card-list");
        [
          "Free",
          "Audio stays on this computer",
          "One large download first",
          "Bigger files usually hear better but need a stronger computer",
        ].forEach((x) => u2.appendChild(el("li", "", x)));
        c2.appendChild(u2);
        const b2 = el("button", "sg-wiz-btn", "Set this up");
        b2.type = "button";
        b2.addEventListener("click", () => {
          state.voiceChoice = "offline";
          state.subView = "offline";
          render();
        });
        c2.appendChild(b2);
        grid.appendChild(c2);

        // Card 3: Manual
        const c3 = el("div", "sg-wiz-card" + (state.voiceChoice === "manual" ? " is-selected" : ""));
        c3.appendChild(el("strong", "", "I'll change slides myself"));
        c3.appendChild(el("p", "sg-wiz-card-p", "Easy to set up: no account, no code, no download. You search, pick, and press a key or tap your phone for the next slide."));
        const b3 = el("button", "sg-wiz-btn", "Choose this");
        b3.type = "button";
        b3.addEventListener("click", () => {
          state.voiceChoice = "manual";
          goNext();
        });
        c3.appendChild(b3);
        grid.appendChild(c3);

        body.appendChild(grid);
        body.appendChild(el("p", "sg-wiz-note", 'Not sure? Choose "I\'ll change slides myself". You can turn listening on later.'));
        return;
      }

      // STEP 3: MICROPHONE
      if (state.stepId === "mic") {
        body.appendChild(el("h2", "sg-wiz-h2", "Can Sangeetham hear you?"));
        body.appendChild(el("p", "sg-wiz-sub", "Pick your microphone, then say a few words."));

        if (state.devices.length) {
          const sel = el("select", "sg-wiz-input");
          state.devices.forEach((d) => {
            const opt = el("option", "", d.name || `Input ${d.index}`);
            opt.value = String(d.index);
            if (state.deviceIndex === d.index) opt.selected = true;
            sel.appendChild(opt);
          });
          sel.addEventListener("change", (e) => {
            state.deviceIndex = Number(e.target.value);
            fetch("/api/v1/audio/configure", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ device_index: state.deviceIndex }),
            }).catch(() => {});
          });
          body.appendChild(sel);
        }

        body.appendChild(el("p", "sg-wiz-muted", "Using a sound mixer? Pick the input its cable is plugged into."));

        const meter = el("div", "sg-wiz-meter");
        const fill = el("div", "sg-wiz-meter-fill");
        fill.style.width = `${state.micLevel}%`;
        meter.appendChild(fill);
        body.appendChild(meter);

        const testBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", state.micStatus === "testing" ? "Listening…" : "Test microphone");
        testBtn.type = "button";
        testBtn.disabled = state.micStatus === "testing";
        testBtn.addEventListener("click", startMicTest);
        body.appendChild(testBtn);

        if (state.micStatus === "ok") body.appendChild(el("div", "sg-wiz-msg is-ok", "We can hear you."));
        if (state.micStatus === "silent") body.appendChild(el("div", "sg-wiz-msg is-err", "We can't hear anything. Is the microphone on and the cable plugged in?"));
        if (state.micStatus === "loud") body.appendChild(el("div", "sg-wiz-msg is-warn", "Too loud. Turn it down a little."));
        return;
      }

      // STEP 4: BIG SCREEN
      if (state.stepId === "screen") {
        body.appendChild(el("h2", "sg-wiz-h2", "Connect your big screen"));
        const ol = el("ol", "sg-wiz-ol");
        [
          "Plug the projector or TV cable into this computer.",
          "On Windows, hold the Windows key, press P, and choose Extend.",
          "Press Test screen. You should see sample words on the big screen only.",
        ].forEach((x) => ol.appendChild(el("li", "", x)));
        body.appendChild(ol);

        const btnRow = el("div", "sg-wiz-row");
        const testScreenBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Test screen");
        testScreenBtn.type = "button";
        testScreenBtn.addEventListener("click", () => {
          window.open("/display", "sangeetham_display_test", "noopener");
        });
        btnRow.appendChild(testScreenBtn);
        body.appendChild(btnRow);

        const q = el("div", "sg-wiz-row");
        q.style.marginTop = "14px";
        q.appendChild(el("span", "", "Can you see it?"));
        const yes = el("button", "sg-wiz-btn" + (state.screenAnswer === "yes" ? " sg-wiz-btn-primary" : ""), "Yes");
        yes.type = "button";
        yes.addEventListener("click", () => { state.screenAnswer = "yes"; render(); });
        const no = el("button", "sg-wiz-btn" + (state.screenAnswer === "no" ? " sg-wiz-btn-warn" : ""), "No, help me");
        no.type = "button";
        no.addEventListener("click", () => { state.screenAnswer = "no"; render(); });
        q.appendChild(yes);
        q.appendChild(no);
        body.appendChild(q);

        if (state.screenAnswer === "no") {
          body.appendChild(el("div", "sg-wiz-msg is-warn", "Make sure the HDMI cable is snug, press Win + P and pick Extend (not Duplicate), then click Test screen again."));
        }

        body.appendChild(el("p", "sg-wiz-note", "Tip: Stand at the back of the hall. If it is hard to read, make the text bigger or the background darker."));
        body.appendChild(el("p", "sg-wiz-muted", "You can change backgrounds in Settings."));
        const addr = (state.pairing && state.pairing.lan_ip) ? `http://${state.pairing.lan_ip}:${state.pairing.port || 8000}` : window.location.origin;
        body.appendChild(el("p", "sg-wiz-muted", `Using OBS? Add ${addr}/lower-third as a browser source.`));
        return;
      }

      // STEP 5: DURING THE SERVICE
      if (state.stepId === "service") {
        body.appendChild(el("h2", "sg-wiz-h2", "Two modes and a search box"));

        const tbl = el("table", "sg-wiz-table");
        tbl.innerHTML =
          `<thead><tr><th>When</th><th>Press</th><th>What happens</th></tr></thead>` +
          `<tbody>` +
          `<tr><td>Singing</td><td><strong>Song Mode</strong></td><td>It listens for songs</td></tr>` +
          `<tr><td>Bible reading</td><td><strong>Bible Mode</strong></td><td>It listens for Bible verses</td></tr>` +
          `<tr><td>You want something now</td><td><strong>Search</strong></td><td>Finds any song or verse, in either mode</td></tr>` +
          `</tbody>`;
        body.appendChild(tbl);

        body.appendChild(el("h3", "sg-wiz-h3", "Search by the words you remember"));
        body.appendChild(el("p", "sg-wiz-muted", "You do not need a song title or a verse number. Song titles and references like John 3:16 work too."));

        const exTbl = el("table", "sg-wiz-table");
        exTbl.innerHTML =
          `<thead><tr><th>You remember</th><th>Type this</th></tr></thead>` +
          `<tbody>` +
          `<tr><td>A line from a song</td><td><code>ummai thuthippen</code></td></tr>` +
          `<tr><td>Some words of a verse</td><td><code>karthar en meipparai irukkirar</code></td></tr>` +
          `</tbody>`;
        body.appendChild(exTbl);

        const sInput = el("input", "sg-wiz-input");
        sInput.type = "search";
        sInput.placeholder = "Practice: try typing ummai thuthippen or John 3:16…";
        sInput.value = state.searchQuery;
        sInput.addEventListener("input", (e) => {
          state.searchQuery = e.target.value;
          if (state.searchTimer) clearTimeout(state.searchTimer);
          state.searchTimer = setTimeout(() => runPracticeSearch(state.searchQuery), 160);
        });
        body.appendChild(sInput);
        body.appendChild(el("div", "sg-wiz-search-results"));
        updatePracticeResults();
        return;
      }

      // STEP 6: PHONE REMOTE
      if (state.stepId === "remote") {
        body.appendChild(el("h2", "sg-wiz-h2", "Use your phone as a remote"));
        const ol = el("ol", "sg-wiz-ol");
        [
          "Connect your phone to the same Wi-Fi as this computer.",
          "Open your phone camera and point it at the square code.",
          "Tap the link that appears.",
        ].forEach((x) => ol.appendChild(el("li", "", x)));
        body.appendChild(ol);

        const url = (state.pairing && state.pairing.remote_url) || `${window.location.origin}/remote`;
        const box = el("div", "sg-wiz-pair-box");
        const qr = el("img", "sg-wiz-qr");
        qr.alt = "Phone remote pairing QR code";
        qr.src = `https://api.qrserver.com/v1/create-qr-code/?size=160x160&data=${encodeURIComponent(url)}`;
        box.appendChild(qr);

        const info = el("div", "sg-wiz-pair-info");
        info.appendChild(el("strong", "", "Pairing link"));
        const codeEl = el("code", "sg-wiz-code", url);
        info.appendChild(codeEl);
        if (state.pairing && state.pairing.session_code) {
          info.appendChild(el("div", "sg-wiz-muted", `Pairing code: ${state.pairing.session_code}`));
        }
        box.appendChild(info);
        body.appendChild(box);

        body.appendChild(el("p", "sg-wiz-note", "Pastor Mode: Tap the Pastor tab on your phone for one big Record button and simple Previous / Next controls."));
        body.appendChild(el("p", "sg-wiz-muted", "Not working? Check the Wi-Fi name on both. Guest Wi-Fi may not work."));
        body.appendChild(el("p", "sg-wiz-muted", "Share this code only with your media team."));
        return;
      }

      // STEP 7: PRACTICE
      if (state.stepId === "practice") {
        body.appendChild(el("h2", "sg-wiz-h2", "Try it once"));
        body.appendChild(el("p", "sg-wiz-sub", "Use these keys on the sample song."));

        const stage = el("div", "sg-wiz-practice-stage" + (state.practiceBlank ? " is-blank" : ""));
        stage.textContent = state.practiceBlank ? "Screen blanked — press B to bring it back" : SAMPLE_SLIDES[state.practiceSlide];
        body.appendChild(stage);

        const controls = el("div", "sg-wiz-row");
        controls.style.marginBottom = "12px";
        const pBtn = el("button", "sg-wiz-btn", "← Previous");
        pBtn.type = "button";
        pBtn.addEventListener("click", () => {
          state.practiceBlank = false;
          state.practiceSlide = (state.practiceSlide - 1 + SAMPLE_SLIDES.length) % SAMPLE_SLIDES.length;
          render();
        });
        const nBtn = el("button", "sg-wiz-btn", "Next →");
        nBtn.type = "button";
        nBtn.addEventListener("click", () => {
          state.practiceBlank = false;
          state.practiceSlide = (state.practiceSlide + 1) % SAMPLE_SLIDES.length;
          render();
        });
        const bBtn = el("button", "sg-wiz-btn", state.practiceBlank ? "Show (B)" : "Blank (B)");
        bBtn.type = "button";
        bBtn.addEventListener("click", () => {
          state.practiceBlank = !state.practiceBlank;
          render();
        });
        controls.appendChild(pBtn);
        controls.appendChild(nBtn);
        controls.appendChild(bBtn);
        body.appendChild(controls);

        const tbl = el("table", "sg-wiz-table");
        tbl.innerHTML =
          `<thead><tr><th>Press</th><th>What happens</th></tr></thead>` +
          `<tbody>` +
          `<tr><td><strong>Right arrow or Space</strong></td><td>Next slide</td></tr>` +
          `<tr><td><strong>Left arrow</strong></td><td>Previous slide</td></tr>` +
          `<tr><td><strong>B</strong></td><td>Blank screen. Press B again to bring it back</td></tr>` +
          `<tr><td><strong>Ctrl and K together</strong></td><td>Search</td></tr>` +
          `</tbody>`;
        body.appendChild(tbl);

        body.appendChild(el("p", "sg-wiz-note", "If something goes wrong: Press B to hide the words, then search for the right one."));
      }
    }

    function renderFooter(order) {
      const footer = el("div", "sg-wiz-footer");
      const left = el("div", "sg-wiz-footer-left");

      if (state.stepId === "welcome") {
        const skipBtn = el("button", "sg-wiz-btn sg-wiz-btn-ghost", "Skip for now");
        skipBtn.type = "button";
        skipBtn.addEventListener("click", () => closeWizard(true));
        left.appendChild(skipBtn);
      } else {
        const backBtn = el("button", "sg-wiz-btn", "Back");
        backBtn.type = "button";
        backBtn.addEventListener("click", goBack);
        left.appendChild(backBtn);
      }
      footer.appendChild(left);

      const right = el("div", "sg-wiz-footer-right");
      if (state.stepId === "welcome") {
        const startBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Show me how to set it up");
        startBtn.type = "button";
        startBtn.addEventListener("click", goNext);
        right.appendChild(startBtn);
      } else if (state.stepId === "remote") {
        const skipR = el("button", "sg-wiz-btn sg-wiz-btn-ghost", "Skip");
        skipR.type = "button";
        skipR.addEventListener("click", goNext);
        right.appendChild(skipR);
        const contR = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Continue");
        contR.type = "button";
        contR.addEventListener("click", goNext);
        right.appendChild(contR);
      } else if (state.stepId === "practice") {
        const doneBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Start using Sangeetham");
        doneBtn.type = "button";
        doneBtn.addEventListener("click", () => closeWizard(true));
        right.appendChild(doneBtn);
      } else if (state.stepId !== "voice" || state.subView !== null) {
        const nextBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", "Continue");
        nextBtn.type = "button";
        nextBtn.addEventListener("click", goNext);
        right.appendChild(nextBtn);
      }
      footer.appendChild(right);
      card.appendChild(footer);
    }

    function render() {
      card.innerHTML = "";
      const order = getStepOrder();
      const stepNum = Math.max(1, order.indexOf(state.stepId) + 1);
      renderHeader(order, stepNum);
      const body = el("div", "sg-wiz-body");
      renderBody(body);
      card.appendChild(body);
      renderFooter(order);
    }

    // Keyboard support for Step 7 practice
    const onKey = (e) => {
      if (!document.body.contains(backdrop)) {
        document.removeEventListener("keydown", onKey);
        return;
      }
      if (state.stepId === "practice") {
        if (e.key === "ArrowRight" || e.key === " ") {
          e.preventDefault();
          state.practiceBlank = false;
          state.practiceSlide = (state.practiceSlide + 1) % SAMPLE_SLIDES.length;
          render();
        } else if (e.key === "ArrowLeft") {
          e.preventDefault();
          state.practiceBlank = false;
          state.practiceSlide = (state.practiceSlide - 1 + SAMPLE_SLIDES.length) % SAMPLE_SLIDES.length;
          render();
        } else if (e.key.toLowerCase() === "b") {
          e.preventDefault();
          state.practiceBlank = !state.practiceBlank;
          render();
        }
      }
    };
    document.addEventListener("keydown", onKey);

    render();
    document.body.appendChild(backdrop);
  }

  window.SangeethamSetupWizard = { open: openOnboardingWizard };

  function autoStart() {
    const path = (window.location.pathname || "").toLowerCase();
    if (path.startsWith("/display") || path.startsWith("/remote") || path.startsWith("/pairing") || path.startsWith("/stage") || path.startsWith("/lower-third")) {
      return;
    }
    if (safeGet(DONE_KEY, "") !== "1") {
      openOnboardingWizard({ force: false });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", autoStart);
  } else {
    autoStart();
  }
})();

(function () {
  const DONE_KEY = "sangeetham_onboarding_done_v1";
  const CHURCH_KEY = "sangeetham_church_name_v1";
  const APP_LANG_KEY = "sangeetham_app_lang";
  const TOTAL_STEPS = 6;

  const COPY = {
    en: {
      setupTitle: "Setup Wizard",
      skip: "Skip & use defaults",
      back: "← Back",
      next: "Next →",
      finish: "Save & Open Sangeetham",
      saving: "Saving…",
      s1Title: "Welcome — Language & Church",
      s1Sub: "Set up all major Sangeetham options in one quick pass. You can change any of these later.",
      uiLang: "Interface language",
      churchLabel: "Church / ministry name (optional)",
      churchHint: "Shown as a subtle badge next to the brand — Sangeetham always stays the software name.",
      churchPlaceholder: "e.g. Grace Tamil Church",
      s2Title: "Projection & Lyric Display",
      s2Sub: "Choose how songs and Bible verses appear on your projector or TV.",
      displayLang: "Projected lyrics language",
      linesPerSlide: "Lines per slide",
      fontFamily: "Display font",
      fontScale: "Text size",
      previewTa: "காலை ஒளி போல உமது கிருபை வந்தது",
      previewTg: "Kaalai oli pola umathu kirubai vanthathu",
      s3Title: "Backgrounds & Readability",
      s3Sub: "Control motion backgrounds, screen dimming, contrast, and projector safe margins.",
      bgMode: "Background mode",
      autoContrast: "Auto text contrast",
      autoContrastSub: "Automatically pick dark/light text over bright or dark backgrounds.",
      dimmer: "Background dimmer",
      safeMargin: "Projector safe margin",
      extraFolder: "Extra background folder path (optional)",
      extraFolderPlaceholder: "e.g. D:\\ChurchMedia\\Backgrounds",
      addFolder: "Add folder",
      s4Title: "Control Mode, Remote & Library",
      s4Sub: "Pick your slide control workflow, phone remote setup, privacy preference, and song library.",
      controlLevel: "Default control level",
      pairingLabel: "Mobile remote pairing (same Wi-Fi)",
      libraryLabel: "Song library",
      downloadCatalog: "Import / Update Catalog",
      analyticsLabel: "Local offline usage log (optional)",
      analyticsSub: "Disabled by default. Never leaves your computer.",
      s5Title: "Voice Tracking & Audio (Optional)",
      s5Sub: "Sangeetham works 100% offline in manual mode. Enable Sarvam AI only if you want live mic tracking.",
      voiceMode: "Voice tracking mode",
      modeManual: "Offline / Manual (Default)",
      modeManualSub: "Zero cost, no API key needed",
      modeSarvam: "Sarvam AI Live Tracking",
      modeSarvamSub: "Requires your own API key & Wi-Fi",
      micDevice: "Microphone input",
      speechLang: "Speech language",
      audioSource: "Default audio role",
      budgetCap: "Service budget cap (₹, 0 = unlimited)",
      sarvamKey: "Sarvam AI API key",
      sarvamKeyHint: "Stored only on this computer. Never sent to GitHub or exported in settings.",
      s6Title: "Review & Finish",
      s6Sub: "Everything looks good! Click below to apply your settings immediately across all screens.",
    },
    ta: {
      setupTitle: "அமைப்பு வழிகாட்டி",
      skip: "தவிர் (இயல்புநிலை)",
      back: "← பின்செல்",
      next: "அடுத்து →",
      finish: "சேமித்து Sangeetham திற",
      saving: "சேமிக்கிறது…",
      s1Title: "வரவேற்கிறோம் — மொழி & சபை",
      s1Sub: "முக்கிய Sangeetham அமைப்புகளை ஒரே இடத்தில் தேர்ந்தெடுக்கவும். எப்போது வேண்டுமானாலும் மாற்றலாம்.",
      uiLang: "இடைமுக மொழி",
      churchLabel: "சபை / ஊழியம் பெயர் (விருப்பம்)",
      churchHint: "இது சிறு அடையாளமாக மட்டுமே காட்டப்படும் — மென்பொருள் பெயர் எப்போதும் Sangeetham ஆகவே இருக்கும்.",
      churchPlaceholder: "எ.கா. கிருபை தமிழ் சபை",
      s2Title: "திரை & பாடல் வரிகள்",
      s2Sub: "புரொஜெக்டர் அல்லது டிவியில் பாடல் மற்றும் வேதாகம வரிகள் எவ்வாறு தோன்ற வேண்டும் என்பதை தேர்ந்தெடுக்கவும்.",
      displayLang: "திரை பாடல் மொழி",
      linesPerSlide: "ஒரு ஸ்லைடில் வரிகள்",
      fontFamily: "எழுத்துரு (Font)",
      fontScale: "எழுத்து அளவு",
      previewTa: "காலை ஒளி போல உமது கிருபை வந்தது",
      previewTg: "Kaalai oli pola umathu kirubai vanthathu",
      s3Title: "பின்னணி & தெளிவு",
      s3Sub: "வீடியோ பின்னணி, மங்கல் (dimmer), மாறுபாடு மற்றும் ஓர இடைவெளியை அமைக்கவும்.",
      bgMode: "பின்னணி முறை",
      autoContrast: "தானியங்கி எழுத்து மாறுபாடு",
      autoContrastSub: "பின்னணிக்கு ஏற்ப வெளிர்/அடர் எழுத்தை தானாகத் தேர்ந்தெடுக்கும்.",
      dimmer: "பின்னணி மங்கல் (Dimmer)",
      safeMargin: "ஓர இடைவெளி (Safe margin)",
      extraFolder: "கூடுதல் பின்னணி கோப்புறை (விருப்பம்)",
      extraFolderPlaceholder: "எ.கா. D:\\ChurchMedia\\Backgrounds",
      addFolder: "சேர்",
      s4Title: "கட்டுப்பாடு, ரிமோட் & நூலகம்",
      s4Sub: "ஸ்லைடு கட்டுப்பாட்டு முறை, தொலைபேசி ரிமோட், தனியுரிமை மற்றும் பாடல் நூலகத்தை அமைக்கவும்.",
      controlLevel: "இயல்புநிலை கட்டுப்பாட்டு முறை",
      pairingLabel: "தொலைபேசி ரிமோட் இணைப்பு (ஒரே Wi-Fi)",
      libraryLabel: "பாடல் நூலகம்",
      downloadCatalog: "பாடல் தொகுப்பை இறக்கு",
      analyticsLabel: "உள்ளூர் பயன்பாட்டு பதிவு (விருப்பம்)",
      analyticsSub: "இயல்பாக முடக்கப்பட்டுள்ளது. கணினியை விட்டு வெளியே போகாது.",
      s5Title: "குரல் கண்காணிப்பு & ஆடியோ (விருப்பம்)",
      s5Sub: "Sangeetham ஆஃப்லைனில் 100% வேலை செய்யும். நேரலை மைக் கண்காணிப்பு தேவைப்பட்டால் மட்டும் Sarvam AI இயக்கவும்.",
      voiceMode: "குரல் கண்காணிப்பு முறை",
      modeManual: "ஆஃப்லைன் / கைமுறை (இயல்புநிலை)",
      modeManualSub: "இலவசம், API சாவி தேவையில்லை",
      modeSarvam: "Sarvam AI நேரலை கண்காணிப்பு",
      modeSarvamSub: "உங்கள் API சாவி & Wi-Fi தேவை",
      micDevice: "மைக்ரோஃபோன்",
      speechLang: "பேச்சு மொழி",
      audioSource: "இயல்புநிலை ஆடியோ பங்கு",
      budgetCap: "செலவு வரம்பு (₹, 0 = வரம்பில்லை)",
      sarvamKey: "Sarvam AI API சாவி",
      sarvamKeyHint: "இந்தக் கணினியில் மட்டுமே சேமிக்கப்படும்.",
      s6Title: "சரிபார்த்து முடிக்கவும்",
      s6Sub: "அனைத்து அமைப்புகளையும் உடனே அனைத்து திரைகளிலும் பயன்படுத்த கீழே கிளிக் செய்யவும்.",
    },
  };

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

  async function safeJson(url, opts) {
    try {
      const r = await fetch(url, opts);
      if (!r.ok) return null;
      return await r.json();
    } catch {
      return null;
    }
  }

  function openOnboardingWizard(options) {
    const existing = document.getElementById("sg-wiz-backdrop");
    if (existing) existing.remove();

    const forceOpen = Boolean(options && options.force);
    const state = {
      step: 0,
      appLang: safeGet(APP_LANG_KEY, "en") === "ta" ? "ta" : "en",
      churchName: safeGet(CHURCH_KEY, ""),
      displayLang: "bilingual",
      linesPerSlide: 4,
      displayFont: "noto_tamil",
      displayFontScale: 1.0,
      displayBgMode: "normal",
      displayAutoContrast: true,
      displayDimmer: 0,
      displaySafeMargin: 4,
      extraFolder: "",
      folderStatus: "",
      folderErr: false,
      controlLevel: "manual",
      localAnalytics: false,
      voiceMode: "manual",
      deviceIndex: "",
      speechLang: "ta-IN",
      audioSource: "lead",
      budgetInr: "0",
      sarvamKey: "",
      catalogStatus: "",
      catalogErr: false,
      fonts: [],
      devices: [],
      songCount: null,
      pairing: null,
      saving: false,
      saveErr: "",
    };

    const backdrop = el("div");
    backdrop.id = "sg-wiz-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-label", "Sangeetham Setup Wizard");

    const card = el("div");
    card.id = "sg-wiz-card";
    backdrop.appendChild(card);

    // Preload current server state, fonts, devices, catalog, pairing
    Promise.all([
      safeJson("/api/v1/settings"),
      safeJson("/api/v1/state"),
      safeJson("/api/v1/fonts"),
      safeJson("/api/v1/audio/devices"),
      safeJson("/api/v1/songs/catalog-status"),
      safeJson("/api/v1/session/pairing"),
    ]).then(([settings, live, fonts, devices, catalog, pairing]) => {
      if (settings) {
        if (settings.display_lang) state.displayLang = settings.display_lang;
        if (settings.display_font) state.displayFont = settings.display_font;
        if (settings.display_font_scale) state.displayFontScale = Number(settings.display_font_scale) || 1.0;
        if (settings.display_bg_mode) state.displayBgMode = settings.display_bg_mode;
        if (settings.display_auto_contrast !== null && settings.display_auto_contrast !== undefined) {
          state.displayAutoContrast = settings.display_auto_contrast !== "0" && settings.display_auto_contrast !== "false";
        }
        if (settings.display_dimmer !== null && settings.display_dimmer !== undefined) {
          state.displayDimmer = Number(settings.display_dimmer) || 0;
        }
        if (settings.display_safe_margin !== null && settings.display_safe_margin !== undefined) {
          state.displaySafeMargin = Number(settings.display_safe_margin) || 4;
        }
        if (settings.sarvam_budget_inr) state.budgetInr = String(settings.sarvam_budget_inr);
        state.localAnalytics = String(settings.local_analytics_enabled || "false").toLowerCase() === "true";
      }
      if (live) {
        if (live.control_level) state.controlLevel = live.control_level;
        if (live.lines_per_slide) state.linesPerSlide = Number(live.lines_per_slide) || 4;
        if (live.audio_source) state.audioSource = live.audio_source;
        if (live.engine_status && live.engine_status.configured) state.voiceMode = "sarvam";
      }
      if (Array.isArray(fonts)) state.fonts = fonts;
      if (Array.isArray(devices)) state.devices = devices;
      if (catalog && typeof catalog.song_count === "number") state.songCount = catalog.song_count;
      if (pairing && pairing.session_code) state.pairing = pairing;
      render();
    });

    function close() {
      document.removeEventListener("keydown", onKey);
      backdrop.remove();
    }

    function onKey(e) {
      if (e.key === "Escape" && forceOpen) {
        close();
      }
    }
    document.addEventListener("keydown", onKey);

    function makeChips(items, current, onPick) {
      const wrap = el("div", "sg-wiz-chips");
      items.forEach((it) => {
        const b = el("button", "sg-wiz-chip" + (it.value === current ? " is-selected" : ""));
        b.type = "button";
        b.textContent = it.label;
        if (it.sub) b.appendChild(el("small", "", it.sub));
        b.addEventListener("click", () => {
          onPick(it.value);
          render();
        });
        wrap.appendChild(b);
      });
      return wrap;
    }

    function makeToggle(title, sub, isOn, onToggle) {
      const box = el("div", "sg-wiz-toggle");
      const left = el("div");
      left.appendChild(el("div", "sg-wiz-toggle-text", title));
      if (sub) left.appendChild(el("div", "sg-wiz-toggle-sub", sub));
      const sw = el("button", "sg-wiz-switch" + (isOn ? " is-on" : ""));
      sw.type = "button";
      sw.setAttribute("role", "switch");
      sw.setAttribute("aria-checked", isOn ? "true" : "false");
      sw.addEventListener("click", () => {
        onToggle(!isOn);
        render();
      });
      box.appendChild(left);
      box.appendChild(sw);
      return box;
    }

    function updateChurchBadge(name) {
      const brandBtn = document.querySelector("header.vs-menubar .vs-brand-mini");
      if (!brandBtn) return;
      let tag = brandBtn.querySelector(".sg-church-tag");
      const cleaned = (name || "").trim();
      if (!cleaned) {
        if (tag) tag.remove();
        return;
      }
      if (!tag) {
        tag = el("span", "sg-church-tag");
        brandBtn.appendChild(tag);
      }
      tag.textContent = cleaned;
      tag.title = cleaned;
    }

    async function saveAll(skip) {
      if (state.saving) return;
      if (skip) {
        safeSet(DONE_KEY, "1");
        close();
        return;
      }
      state.saving = true;
      state.saveErr = "";
      render();

      try {
        safeSet(APP_LANG_KEY, state.appLang);
        safeSet(CHURCH_KEY, state.churchName.trim());
        safeSet(DONE_KEY, "1");

        const settingsPayload = {
          display_lang: state.displayLang,
          display_font: state.displayFont,
          display_font_scale: String(state.displayFontScale),
          display_bg_mode: state.displayBgMode,
          display_auto_contrast: state.displayAutoContrast ? "1" : "0",
          display_dimmer: String(state.displayDimmer),
          display_safe_margin: String(state.displaySafeMargin),
          local_analytics_enabled: state.localAnalytics ? "true" : "false",
          sarvam_budget_inr: String(Math.max(0, Number(state.budgetInr) || 0)),
        };
        if (state.voiceMode === "sarvam" && state.sarvamKey.trim()) {
          settingsPayload.sarvam_api_key = state.sarvamKey.trim();
        }

        const r1 = await fetch("/api/v1/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(settingsPayload),
        });
        if (!r1.ok) throw new Error("Failed to save display settings.");

        await Promise.all([
          fetch("/api/v1/command", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ role: "operator", command: "set_control_level", payload: { level: state.controlLevel } }),
          }),
          fetch("/api/v1/command", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ role: "operator", command: "set_lines_per_slide", payload: { lines_per_slide: state.linesPerSlide } }),
          }),
          fetch("/api/v1/audio/routing", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              active_source: state.audioSource,
              language_code: state.speechLang,
              device_index: state.deviceIndex === "" ? null : Number(state.deviceIndex),
              budget_inr: Math.max(0, Number(state.budgetInr) || 0),
              ...(state.voiceMode === "sarvam" && state.sarvamKey.trim()
                ? { api_key: state.sarvamKey.trim() }
                : {}),
            }),
          }),
        ]);

        updateChurchBadge(state.churchName);
        close();
        if (forceOpen) window.location.reload();
      } catch (err) {
        state.saving = false;
        state.saveErr = String((err && err.message) || "Could not save settings.");
        render();
      }
    }

    function render() {
      const t = COPY[state.appLang];
      card.innerHTML = "";

      // Header
      const top = el("div", "sg-wiz-top");
      const brand = el("div", "sg-wiz-brand");
      const logoImg = document.createElement("img");
      logoImg.src = "/assets/brand/brand-mark.png";
      logoImg.alt = "Sangeetham";
      logoImg.className = "sg-modal-badge-img";
      brand.appendChild(logoImg);
      brand.appendChild(el("span", "sg-wiz-brand-title", "Sangeetham — " + t.setupTitle));
      top.appendChild(brand);
      top.appendChild(el("span", "sg-wiz-step-meta", `${state.step + 1} / ${TOTAL_STEPS}`));
      card.appendChild(top);

      // Progress bar
      const prog = el("div", "sg-wiz-progress");
      for (let i = 0; i < TOTAL_STEPS; i++) {
        const dot = el(
          "div",
          "sg-wiz-dot" + (i < state.step ? " is-done" : i === state.step ? " is-active" : "")
        );
        prog.appendChild(dot);
      }
      card.appendChild(prog);

      // Body
      const body = el("div", "sg-wiz-body");

      if (state.step === 0) {
        body.appendChild(el("h2", "sg-wiz-title", t.s1Title));
        body.appendChild(el("p", "sg-wiz-sub", t.s1Sub));

        const f1 = el("div", "sg-wiz-field");
        f1.appendChild(el("label", "sg-wiz-label", t.uiLang));
        f1.appendChild(
          makeChips(
            [
              { value: "en", label: "English" },
              { value: "ta", label: "தமிழ்" },
            ],
            state.appLang,
            (v) => (state.appLang = v)
          )
        );
        body.appendChild(f1);

        const f2 = el("div", "sg-wiz-field");
        f2.appendChild(el("label", "sg-wiz-label", t.churchLabel));
        const input = el("input", "sg-wiz-input");
        input.type = "text";
        input.placeholder = t.churchPlaceholder;
        input.value = state.churchName;
        input.addEventListener("input", (e) => (state.churchName = e.target.value));
        f2.appendChild(input);
        f2.appendChild(el("div", "sg-wiz-hint", t.churchHint));
        body.appendChild(f2);
      } else if (state.step === 1) {
        body.appendChild(el("h2", "sg-wiz-title", t.s2Title));
        body.appendChild(el("p", "sg-wiz-sub", t.s2Sub));

        const f1 = el("div", "sg-wiz-field");
        f1.appendChild(el("label", "sg-wiz-label", t.displayLang));
        f1.appendChild(
          makeChips(
            [
              { value: "ta", label: "தமிழ்", sub: "Tamil only" },
              { value: "tanglish", label: "Tanglish", sub: "Latin script" },
              { value: "bilingual", label: "Bilingual", sub: "Tamil + Tanglish" },
            ],
            state.displayLang,
            (v) => (state.displayLang = v)
          )
        );
        body.appendChild(f1);

        const row = el("div", "sg-wiz-row");
        const fLines = el("div", "sg-wiz-field");
        fLines.appendChild(el("label", "sg-wiz-label", t.linesPerSlide));
        fLines.appendChild(
          makeChips(
            [
              { value: 2, label: "2 lines" },
              { value: 4, label: "4 lines" },
            ],
            state.linesPerSlide,
            (v) => (state.linesPerSlide = v)
          )
        );
        row.appendChild(fLines);

        const fFont = el("div", "sg-wiz-field");
        fFont.appendChild(el("label", "sg-wiz-label", t.fontFamily));
        const sel = el("select", "sg-wiz-select");
        [
          { id: "noto_tamil", name: "Noto Sans Tamil (Default)" },
          { id: "sans", name: "System Sans" },
          { id: "serif", name: "Serif" },
          { id: "mono", name: "Monospace" },
          ...state.fonts.slice(0, 60),
        ].forEach((font) => {
          const opt = el("option", "", font.name);
          opt.value = font.id;
          if (font.id === state.displayFont) opt.selected = true;
          sel.appendChild(opt);
        });
        sel.addEventListener("change", (e) => {
          state.displayFont = e.target.value;
          render();
        });
        fFont.appendChild(sel);
        row.appendChild(fFont);
        body.appendChild(row);

        const fScale = el("div", "sg-wiz-field");
        const scaleVal = Math.round(state.displayFontScale * 100);
        const sLbl = el("label", "sg-wiz-label");
        sLbl.appendChild(el("span", "", t.fontScale));
        const sOut = el("span", "", `${scaleVal}%`);
        sLbl.appendChild(sOut);
        fScale.appendChild(sLbl);
        const range = el("input", "sg-wiz-range");
        range.type = "range";
        range.min = "65";
        range.max = "150";
        range.step = "5";
        range.value = String(scaleVal);
        range.addEventListener("input", (e) => {
          state.displayFontScale = Number(e.target.value) / 100;
          sOut.textContent = `${e.target.value}%`;
          const pTxt = body.querySelector(".sg-wiz-preview-text");
          if (pTxt) pTxt.style.fontSize = `${Math.round(18 * state.displayFontScale)}px`;
        });
        fScale.appendChild(range);
        body.appendChild(fScale);

        const prev = el("div", "sg-wiz-preview");
        prev.style.padding = `${state.displaySafeMargin}%`;
        const dim = el("div", "sg-wiz-preview-dim");
        dim.style.opacity = String(state.displayDimmer / 100);
        prev.appendChild(dim);
        const pTxt = el("div", "sg-wiz-preview-text");
        pTxt.style.fontSize = `${Math.round(18 * state.displayFontScale)}px`;
        if (state.displayLang === "tanglish") {
          pTxt.textContent = t.previewTg;
        } else if (state.displayLang === "ta") {
          pTxt.textContent = t.previewTa;
        } else {
          pTxt.appendChild(el("div", "", t.previewTa));
          pTxt.appendChild(el("div", "sg-wiz-preview-sub", t.previewTg));
        }
        prev.appendChild(pTxt);
        body.appendChild(prev);
      } else if (state.step === 2) {
        body.appendChild(el("h2", "sg-wiz-title", t.s3Title));
        body.appendChild(el("p", "sg-wiz-sub", t.s3Sub));

        const fBg = el("div", "sg-wiz-field");
        fBg.appendChild(el("label", "sg-wiz-label", t.bgMode));
        fBg.appendChild(
          makeChips(
            [
              { value: "normal", label: "Normal", sub: "Selected background" },
              { value: "random", label: "Random", sub: "New loop per song" },
              { value: "blank", label: "Blank", sub: "Pure black screen" },
            ],
            state.displayBgMode,
            (v) => (state.displayBgMode = v)
          )
        );
        body.appendChild(fBg);

        const fAc = el("div", "sg-wiz-field");
        fAc.appendChild(
          makeToggle(t.autoContrast, t.autoContrastSub, state.displayAutoContrast, (v) => (state.displayAutoContrast = v))
        );
        body.appendChild(fAc);

        const row = el("div", "sg-wiz-row");
        const fDim = el("div", "sg-wiz-field");
        const dLbl = el("label", "sg-wiz-label");
        dLbl.appendChild(el("span", "", t.dimmer));
        const dOut = el("span", "", `${state.displayDimmer}%`);
        dLbl.appendChild(dOut);
        fDim.appendChild(dLbl);
        const dRange = el("input", "sg-wiz-range");
        dRange.type = "range";
        dRange.min = "0";
        dRange.max = "80";
        dRange.step = "5";
        dRange.value = String(state.displayDimmer);
        dRange.addEventListener("input", (e) => {
          state.displayDimmer = Number(e.target.value);
          dOut.textContent = `${e.target.value}%`;
        });
        fDim.appendChild(dRange);
        row.appendChild(fDim);

        const fMar = el("div", "sg-wiz-field");
        const mLbl = el("label", "sg-wiz-label");
        mLbl.appendChild(el("span", "", t.safeMargin));
        const mOut = el("span", "", `${state.displaySafeMargin}%`);
        mLbl.appendChild(mOut);
        fMar.appendChild(mLbl);
        const mRange = el("input", "sg-wiz-range");
        mRange.type = "range";
        mRange.min = "0";
        mRange.max = "12";
        mRange.step = "1";
        mRange.value = String(state.displaySafeMargin);
        mRange.addEventListener("input", (e) => {
          state.displaySafeMargin = Number(e.target.value);
          mOut.textContent = `${e.target.value}%`;
        });
        fMar.appendChild(mRange);
        row.appendChild(fMar);
        body.appendChild(row);

        const fFolder = el("div", "sg-wiz-field");
        fFolder.appendChild(el("label", "sg-wiz-label", t.extraFolder));
        const inline = el("div", "sg-wiz-inline-row");
        const inp = el("input", "sg-wiz-input");
        inp.type = "text";
        inp.placeholder = t.extraFolderPlaceholder;
        inp.value = state.extraFolder;
        inp.addEventListener("input", (e) => (state.extraFolder = e.target.value));
        const addBtn = el("button", "sg-wiz-btn", t.addFolder);
        addBtn.type = "button";
        addBtn.addEventListener("click", async () => {
          const p = state.extraFolder.trim();
          if (!p) return;
          const res = await fetch("/api/v1/backgrounds/folders", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: p, kind: "auto" }),
          });
          const data = await res.json().catch(() => ({}));
          if (res.ok && data.ok) {
            state.folderErr = false;
            state.folderStatus = `Added: ${p}`;
            state.extraFolder = "";
          } else {
            state.folderErr = true;
            state.folderStatus = data.detail || "Could not add folder.";
          }
          render();
        });
        inline.appendChild(inp);
        inline.appendChild(addBtn);
        fFolder.appendChild(inline);
        if (state.folderStatus) {
          fFolder.appendChild(el("div", "sg-wiz-status" + (state.folderErr ? " is-err" : ""), state.folderStatus));
        }
        body.appendChild(fFolder);
      } else if (state.step === 3) {
        body.appendChild(el("h2", "sg-wiz-title", t.s4Title));
        body.appendChild(el("p", "sg-wiz-sub", t.s4Sub));

        const fCtrl = el("div", "sg-wiz-field");
        fCtrl.appendChild(el("label", "sg-wiz-label", t.controlLevel));
        fCtrl.appendChild(
          makeChips(
            [
              { value: "manual", label: "Manual", sub: "Full operator control" },
              { value: "semi_auto", label: "Semi-Auto", sub: "Approve suggestions" },
              { value: "auto", label: "Auto", sub: "Hands-free tracking" },
            ],
            state.controlLevel,
            (v) => (state.controlLevel = v)
          )
        );
        body.appendChild(fCtrl);

        const fLib = el("div", "sg-wiz-field");
        fLib.appendChild(el("label", "sg-wiz-label", t.libraryLabel));
        const libBox = el("div", "sg-wiz-toggle");
        const libInfo = el("div");
        libInfo.appendChild(
          el(
            "div",
            "sg-wiz-toggle-text",
            state.songCount !== null ? `${state.songCount.toLocaleString()} songs in database` : "Checking library…"
          )
        );
        libInfo.appendChild(el("div", "sg-wiz-toggle-sub", "Duplicates are skipped automatically."));
        const catBtn = el("button", "sg-wiz-btn", t.downloadCatalog);
        catBtn.type = "button";
        catBtn.addEventListener("click", async () => {
          catBtn.disabled = true;
          const r = await fetch("/api/v1/songs/download-catalog", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({}),
          });
          const data = await r.json().catch(() => ({}));
          if (r.ok && data.ok) {
            state.songCount = data.total_songs;
            state.catalogErr = false;
            state.catalogStatus = `Added ${data.added} songs (${data.skipped_duplicates} duplicates skipped).`;
          } else {
            state.catalogErr = true;
            state.catalogStatus = data.detail || "No external catalog configured.";
          }
          render();
        });
        libBox.appendChild(libInfo);
        libBox.appendChild(catBtn);
        fLib.appendChild(libBox);
        if (state.catalogStatus) {
          fLib.appendChild(el("div", "sg-wiz-status" + (state.catalogErr ? " is-err" : ""), state.catalogStatus));
        }
        body.appendChild(fLib);

        if (state.pairing) {
          const fPair = el("div", "sg-wiz-field");
          fPair.appendChild(el("label", "sg-wiz-label", t.pairingLabel));
          const pBox = el("div", "sg-wiz-toggle");
          const pInfo = el("div");
          pInfo.appendChild(el("div", "sg-wiz-toggle-text", `Code: ${state.pairing.session_code}`));
          pInfo.appendChild(el("div", "sg-wiz-toggle-sub", state.pairing.remote_url));
          pBox.appendChild(pInfo);
          fPair.appendChild(pBox);
          body.appendChild(fPair);
        }

        const fAn = el("div", "sg-wiz-field");
        fAn.appendChild(
          makeToggle(t.analyticsLabel, t.analyticsSub, state.localAnalytics, (v) => (state.localAnalytics = v))
        );
        body.appendChild(fAn);
      } else if (state.step === 4) {
        body.appendChild(el("h2", "sg-wiz-title", t.s5Title));
        body.appendChild(el("p", "sg-wiz-sub", t.s5Sub));

        const fVm = el("div", "sg-wiz-field");
        fVm.appendChild(el("label", "sg-wiz-label", t.voiceMode));
        fVm.appendChild(
          makeChips(
            [
              { value: "manual", label: t.modeManual, sub: t.modeManualSub },
              { value: "sarvam", label: t.modeSarvam, sub: t.modeSarvamSub },
            ],
            state.voiceMode,
            (v) => (state.voiceMode = v)
          )
        );
        body.appendChild(fVm);

        const row = el("div", "sg-wiz-row");
        const fMic = el("div", "sg-wiz-field");
        fMic.appendChild(el("label", "sg-wiz-label", t.micDevice));
        const mSel = el("select", "sg-wiz-select");
        const defOpt = el("option", "", "System default microphone");
        defOpt.value = "";
        mSel.appendChild(defOpt);
        state.devices.forEach((d) => {
          const opt = el("option", "", d.name);
          opt.value = String(d.id);
          if (String(d.id) === state.deviceIndex) opt.selected = true;
          mSel.appendChild(opt);
        });
        mSel.addEventListener("change", (e) => (state.deviceIndex = e.target.value));
        fMic.appendChild(mSel);
        row.appendChild(fMic);

        const fRole = el("div", "sg-wiz-field");
        fRole.appendChild(el("label", "sg-wiz-label", t.audioSource));
        const rSel = el("select", "sg-wiz-select");
        [
          { v: "lead", n: "Lead Singer" },
          { v: "backup", n: "Backup Vocal" },
          { v: "pastor", n: "Pastor / Scripture" },
        ].forEach((r) => {
          const opt = el("option", "", r.n);
          opt.value = r.v;
          if (r.v === state.audioSource) opt.selected = true;
          rSel.appendChild(opt);
        });
        rSel.addEventListener("change", (e) => (state.audioSource = e.target.value));
        fRole.appendChild(rSel);
        row.appendChild(fRole);
        body.appendChild(row);

        if (state.voiceMode === "sarvam") {
          const row2 = el("div", "sg-wiz-row");
          const fLang = el("div", "sg-wiz-field");
          fLang.appendChild(el("label", "sg-wiz-label", t.speechLang));
          const lSel = el("select", "sg-wiz-select");
          [
            { v: "ta-IN", n: "Tamil (ta-IN)" },
            { v: "en-IN", n: "English India (en-IN)" },
            { v: "unknown", n: "Auto-detect" },
          ].forEach((l) => {
            const opt = el("option", "", l.n);
            opt.value = l.v;
            if (l.v === state.speechLang) opt.selected = true;
            lSel.appendChild(opt);
          });
          lSel.addEventListener("change", (e) => (state.speechLang = e.target.value));
          fLang.appendChild(lSel);
          row2.appendChild(fLang);

          const fBud = el("div", "sg-wiz-field");
          fBud.appendChild(el("label", "sg-wiz-label", t.budgetCap));
          const bInp = el("input", "sg-wiz-input");
          bInp.type = "number";
          bInp.min = "0";
          bInp.step = "10";
          bInp.value = state.budgetInr;
          bInp.addEventListener("input", (e) => (state.budgetInr = e.target.value));
          fBud.appendChild(bInp);
          row2.appendChild(fBud);
          body.appendChild(row2);

          const fKey = el("div", "sg-wiz-field");
          fKey.appendChild(el("label", "sg-wiz-label", t.sarvamKey));
          const kInp = el("input", "sg-wiz-input");
          kInp.type = "password";
          kInp.placeholder = "Paste key to update (leave empty to keep existing)";
          kInp.value = state.sarvamKey;
          kInp.addEventListener("input", (e) => (state.sarvamKey = e.target.value));
          fKey.appendChild(kInp);
          fKey.appendChild(el("div", "sg-wiz-hint", t.sarvamKeyHint));
          body.appendChild(fKey);
        }
      } else {
        body.appendChild(el("h2", "sg-wiz-title", t.s6Title));
        body.appendChild(el("p", "sg-wiz-sub", t.s6Sub));

        const dispLabels = { ta: "Tamil only", tanglish: "Tanglish", bilingual: "Bilingual" };
        const bgLabels = { normal: "Normal", random: "Random", blank: "Blank" };
        const ctrlLabels = { manual: "Manual", semi_auto: "Semi-Auto", auto: "Auto" };
        const builtinFonts = { noto_tamil: "Noto Sans Tamil", sans: "System Sans", serif: "Serif", mono: "Monospace" };
        const matchedPack = state.fonts.find((f) => f.id === state.displayFont);
        const fontLabel = builtinFonts[state.displayFont] || (matchedPack && matchedPack.name) || state.displayFont;

        const summary = el("div", "sg-wiz-summary");
        [
          ["UI Language", state.appLang === "ta" ? "தமிழ்" : "English"],
          ["Church Badge", state.churchName.trim() || "(none)"],
          ["Display Language", dispLabels[state.displayLang] || state.displayLang],
          ["Lines / Slide", `${state.linesPerSlide} lines`],
          ["Font / Scale", `${fontLabel} (${Math.round(state.displayFontScale * 100)}%)`],
          ["Background", `${bgLabels[state.displayBgMode] || state.displayBgMode} · Dim ${state.displayDimmer}% · Margin ${state.displaySafeMargin}%`],
          ["Control Level", ctrlLabels[state.controlLevel] || state.controlLevel],
          ["Voice Tracking", state.voiceMode === "sarvam" ? `Sarvam AI (${state.speechLang})` : "Offline / Manual"],
          ["Local Usage Log", state.localAnalytics ? "Enabled (offline)" : "Disabled"],
          ["Auto Contrast", state.displayAutoContrast ? "On" : "Off"],
        ].forEach(([k, v]) => {
          const item = el("div", "sg-wiz-sum-item");
          item.appendChild(el("div", "sg-wiz-sum-k", k));
          item.appendChild(el("div", "sg-wiz-sum-v", v));
          summary.appendChild(item);
        });
        body.appendChild(summary);
        if (state.saveErr) {
          body.appendChild(el("div", "sg-wiz-status is-err", state.saveErr));
        }
      }

      card.appendChild(body);

      // Footer
      const footer = el("div", "sg-wiz-footer");
      const skipBtn = el("button", "sg-wiz-btn sg-wiz-btn-ghost", t.skip);
      skipBtn.type = "button";
      skipBtn.addEventListener("click", () => saveAll(true));
      footer.appendChild(skipBtn);

      const right = el("div", "sg-wiz-footer-right");
      if (state.step > 0) {
        const backBtn = el("button", "sg-wiz-btn", t.back);
        backBtn.type = "button";
        backBtn.addEventListener("click", () => {
          state.step -= 1;
          render();
        });
        right.appendChild(backBtn);
      }

      if (state.step < TOTAL_STEPS - 1) {
        const nextBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", t.next);
        nextBtn.type = "button";
        nextBtn.addEventListener("click", () => {
          state.step += 1;
          render();
        });
        right.appendChild(nextBtn);
      } else {
        const doneBtn = el("button", "sg-wiz-btn sg-wiz-btn-primary", state.saving ? t.saving : t.finish);
        doneBtn.type = "button";
        doneBtn.disabled = state.saving;
        doneBtn.addEventListener("click", () => saveAll(false));
        right.appendChild(doneBtn);
      }

      footer.appendChild(right);
      card.appendChild(footer);
    }

    render();
    document.body.appendChild(backdrop);
  }

  window.SangeethamSetupWizard = { open: openOnboardingWizard };

  function autoStart() {
    const path = (window.location.pathname || "").toLowerCase();
    if (path.startsWith("/display") || path.startsWith("/remote") || path.startsWith("/pairing")) {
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

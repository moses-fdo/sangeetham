"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import Image from "next/image";
import { useMemo, useRef, useState } from "react";
import { LatestDownloadLink } from "./LatestDownloadLink";

type WidgetMode = "song" | "bible" | "standby";

type LibraryItem = {
  id: string;
  mode: "song" | "bible";
  title: string;
  sub: string;
  keywords: string;
  slides: { label: string; text: string }[];
};

const MODES: WidgetMode[] = ["song", "bible", "standby"];

const LIBRARY: LibraryItem[] = [
  {
    id: "light-of-grace",
    mode: "song",
    title: "கிருபையின் ஒளி",
    sub: "Matches “kirubai”, “kaalai”",
    keywords: "kirubai kirubaiyin oli kaalai light of grace morning கிருபை காலை",
    slides: [
      {
        label: "Verse 1",
        text: "காலை ஒளி போல உமது\nகிருபை வந்தது\nஇருள் நீங்கி என் உள்ளம் பாடுகிறது",
      },
      {
        label: "Chorus",
        text: "அல்லேலூயா துதி பாடுவேன்\nஎன்றென்றும் உம்மைப்\nபோற்றுவேன்",
      },
      {
        label: "Verse 2",
        text: "புயலின் நடுவிலும் அமைதி தருவீர்\nஎன் பாதையை நித்தம் நடத்துவீர்\nஉம் அன்பில் நிலைத்து நிற்பேன்",
      },
    ],
  },
  {
    id: "john-3-16",
    mode: "bible",
    title: "யோவான் 3:16",
    sub: "John 3:16 · found by words",
    keywords: "loved the world gave his son eternal life தேவன் அன்புகூர்ந்தார்",
    slides: [
      {
        label: "Tamil",
        text: "தேவன், தம்முடைய ஒரேபேறான குமாரனை விசுவாசிக்கிறவன் எவனோ அவன் கெட்டுப்போகாமல் நித்தியஜீவனை அடையும்படிக்கு, அவரைத் தந்தருளி, இவ்வளவாய் உலகத்தில் அன்புகூர்ந்தார்.",
      },
      {
        label: "English",
        text: "For God so loved the world that he gave his one and only Son, that whoever believes in him shall not perish but have eternal life.",
      },
    ],
  },
  {
    id: "psalm-23",
    mode: "bible",
    title: "சங்கீதம் 23:1–2",
    sub: "Psalm 23 · matches “meyppar”, “shepherd”",
    keywords: "shepherd meyppar green pastures quiet waters கர்த்தர் மேய்ப்பர்",
    slides: [
      {
        label: "Tamil",
        text: "கர்த்தர் என் மேய்ப்பராயிருக்கிறார்;\nநான் தாழ்ச்சியடையேன்.\nஅவர் என்னைப் புல்லுள்ள இடங்களில் மேய்த்து,\nஅமர்ந்த தண்ணீர்கள் அண்டையில் என்னைக் கொண்டுபோய் விடுகிறார்.",
      },
      {
        label: "English",
        text: "The Lord is my shepherd, I lack nothing.\nHe makes me lie down in green pastures,\nhe leads me beside quiet waters.",
      },
    ],
  },
];

const STANDBY_LIST = [
  "சங்கீதம் 23:1–2 — Psalm 23",
  "யோவான் 3:16 — John 3:16",
  "ஏசாயா 41:10 — Isaiah 41:10",
];

const EASE_OUT = [0.2, 0, 0, 1] as const;

export function HeroStage() {
  const reduced = useReducedMotion();
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<WidgetMode>("song");
  const [selectedId, setSelectedId] = useState(LIBRARY[0].id);
  const [slideIdx, setSlideIdx] = useState(0);
  const [blanked, setBlanked] = useState(false);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return LIBRARY;
    return LIBRARY.filter((item) =>
      `${item.title} ${item.sub} ${item.keywords}`.toLowerCase().includes(q)
    );
  }, [query]);

  const activeItem =
    matches.find((m) => m.id === selectedId) || matches[0] || LIBRARY[0];
  const slide = activeItem.slides[slideIdx] || activeItem.slides[0];

  const handleMode = (next: WidgetMode) => {
    setMode(next);
    setBlanked(false);
    setSlideIdx(0);
    if (next === "song") setSelectedId("light-of-grace");
    if (next === "bible") setSelectedId("john-3-16");
  };

  const onTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    let nextIdx = -1;
    if (e.key === "ArrowRight") nextIdx = (idx + 1) % MODES.length;
    else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + MODES.length) % MODES.length;
    else if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = MODES.length - 1;
    if (nextIdx === -1) return;
    e.preventDefault();
    handleMode(MODES[nextIdx]);
    tabRefs.current[nextIdx]?.focus();
  };

  const stepSlide = (delta: number) => {
    if (mode === "standby") return;
    setBlanked(false);
    const len = activeItem.slides.length;
    setSlideIdx((prev) => (prev + delta + len) % len);
  };

  return (
    <section className="cal-dot-grid border-b border-border pb-20 pt-14 sm:pb-28 sm:pt-20">
      <div className="mx-auto w-full max-w-6xl px-5 sm:px-8">
        {/* Centered Cal.com-style hero heading */}
        <div className="hero-settle mx-auto max-w-3xl text-center">
          <div className="mb-5 inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3.5 py-1 text-[0.8125rem] font-medium text-body shadow-cal-card">
            <span
              className="h-2 w-2 shrink-0 rounded-full bg-teal"
              aria-hidden="true"
            />
            <span>Free &amp; open source · Windows 10 &amp; 11</span>
          </div>

          <h1 className="font-display text-[2.65rem] font-semibold leading-[1.06] tracking-[-0.03em] text-ink sm:text-[3.8rem] md:text-[4.25rem]">
            Find any Tamil song or verse,{" "}
            <span className="text-muted">instantly.</span>
          </h1>

          <p className="mx-auto mt-5 max-w-[50ch] text-lg leading-relaxed text-muted sm:text-[1.15rem]">
            Sangeetham (
            <span className="tamil-slide" lang="ta">
              சங்கீதம்
            </span>
            ) is calm, offline-ready presentation software for Tamil and
            bilingual churches. Type the words you remember—in Tamil, Tanglish,
            or English—and project them cleanly over HDMI.
          </p>

          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <LatestDownloadLink className="press-scale inline-flex min-h-[46px] items-center justify-center rounded-lg bg-ink px-6 text-[0.95rem] font-semibold text-onInvert shadow-cal-btn hover:bg-ink/90">
              Get Sangeetham
            </LatestDownloadLink>
            <LatestDownloadLink
              variant="lite"
              className="press-scale inline-flex min-h-[46px] items-center justify-center rounded-lg border border-borderStrong bg-surface px-5 text-[0.95rem] font-medium text-ink shadow-cal-card hover:bg-subtle"
            >
              Download Lite
            </LatestDownloadLink>
          </div>
          <p className="mt-4 text-xs text-muted sm:text-sm">
            <span className="font-medium text-ink tabular-nums">
              7,781 songs
            </span>{" "}
            · <span className="tabular-nums">372</span> Tamil fonts ·{" "}
            <span className="tabular-nums">31</span> looping backgrounds
          </p>
        </div>

        {/* Cal.com signature embedded interactive widget */}
        <div className="mx-auto mt-12 max-w-[980px] overflow-hidden rounded-2xl border border-border bg-surface shadow-cal-hero sm:mt-14">
          <div className="grid md:grid-cols-[310px_minmax(0,1fr)]">
            {/* Left pane: search & modes */}
            <div className="flex min-w-0 flex-col border-b border-border p-5 md:border-b-0 md:border-r">
              <div className="flex items-center gap-2.5">
                <Image
                  src="/assets/icon-64.png"
                  alt=""
                  width={26}
                  height={26}
                  className="shrink-0 rounded-md"
                />
                <span className="font-display text-base font-semibold text-ink">
                  Sangeetham
                </span>
                <span className="ml-auto shrink-0 rounded-full bg-teal-soft px-2 py-0.5 text-[0.7rem] font-semibold text-teal-deep">
                  Sample
                </span>
              </div>

              <div className="mt-4">
                <label htmlFor="hero-search" className="sr-only">
                  Search sample songs or Bible verses
                </label>
                <input
                  id="hero-search"
                  name="hero-search"
                  type="search"
                  value={query}
                  onChange={(e) => {
                    const next = e.target.value;
                    setQuery(next);
                    const q = next.trim().toLowerCase();
                    const found = LIBRARY.find((item) =>
                      `${item.title} ${item.sub} ${item.keywords}`
                        .toLowerCase()
                        .includes(q)
                    );
                    if (found) {
                      setSelectedId(found.id);
                      setMode(found.mode);
                      setSlideIdx(0);
                      setBlanked(false);
                    }
                  }}
                  placeholder="kirubai, meyppar…"
                  className="w-full rounded-lg border border-borderStrong bg-subtle px-3 py-2 text-base text-ink placeholder:text-muted focus:border-ink focus:bg-surface focus:outline-none sm:text-sm"
                />
              </div>

              {/* APG-compliant segmented mode tabs */}
              <div
                className="mt-3 grid grid-cols-3 gap-1 rounded-lg bg-subtle p-1"
                role="tablist"
                aria-label="Preview mode"
              >
                {MODES.map((m, idx) => {
                  const selected = mode === m;
                  return (
                    <button
                      key={m}
                      ref={(el) => {
                        tabRefs.current[idx] = el;
                      }}
                      id={`hero-tab-${m}`}
                      type="button"
                      role="tab"
                      aria-selected={selected}
                      aria-controls="hero-projector-panel"
                      tabIndex={selected ? 0 : -1}
                      onKeyDown={(e) => onTabKeyDown(e, idx)}
                      onClick={() => handleMode(m)}
                      className={`press-scale relative min-h-[32px] rounded-md py-1.5 text-xs font-semibold capitalize transition-colors ${
                        selected ? "text-ink" : "text-muted hover:text-ink"
                      }`}
                    >
                      {selected && (
                        <motion.span
                          layoutId="hero-mode-pill"
                          transition={{ type: "spring", duration: 0.35, bounce: 0 }}
                          className="absolute inset-0 rounded-md bg-pill shadow-cal-card"
                        />
                      )}
                      <span className="relative z-10">{m}</span>
                    </button>
                  );
                })}
              </div>

              {/* Matching sample list */}
              <div className="mt-4 flex flex-col gap-1">
                {matches.length === 0 ? (
                  <div className="rounded-lg bg-subtle px-3 py-3 text-xs text-muted">
                    <p>No sample match for “{query}”.</p>
                    <button
                      type="button"
                      onClick={() => setQuery("")}
                      className="mt-1.5 font-semibold text-teal-deep underline underline-offset-4 hover:text-ink"
                    >
                      Clear search
                    </button>
                  </div>
                ) : (
                  matches.map((item) => {
                    const active =
                      mode !== "standby" && item.id === activeItem.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => {
                          setSelectedId(item.id);
                          setMode(item.mode);
                          setSlideIdx(0);
                          setBlanked(false);
                        }}
                        className={`press-scale min-w-0 rounded-lg px-3 py-2 text-start transition-colors ${
                          active
                            ? "bg-ink text-onInvert"
                            : "text-ink hover:bg-subtle"
                        }`}
                      >
                        <span
                          lang="ta"
                          className="tamil-slide block text-sm font-semibold"
                        >
                          {item.title}
                        </span>
                        <span
                          className={`block text-[0.72rem] ${
                            active ? "text-onInvertMuted" : "text-muted"
                          }`}
                        >
                          {item.sub}
                        </span>
                      </button>
                    );
                  })
                )}
              </div>
            </div>

            {/* Right pane: crisp 16:9 black projector output */}
            <div className="flex min-w-0 flex-col bg-subtle/50 p-5">
              <div className="mb-3 flex items-center justify-between gap-2 text-xs text-muted">
                <span className="font-medium text-ink">Projector screen</span>
                <span className="tabular-nums">
                  {blanked
                    ? "Blanked"
                    : mode === "standby"
                      ? "Standby list"
                      : `${slide.label} · ${slideIdx + 1}/${activeItem.slides.length}`}
                </span>
              </div>

              <div
                id="hero-projector-panel"
                role="tabpanel"
                aria-labelledby={`hero-tab-${mode}`}
                className="flex aspect-video w-full flex-col items-center justify-center overflow-hidden rounded-xl bg-black px-6 py-8 text-center sm:px-10"
                aria-live="polite"
              >
                <AnimatePresence mode="wait" initial={false}>
                  {blanked ? (
                    <motion.span
                      key="blank"
                      initial={{ opacity: 0 }}
                      animate={{ opacity: 1 }}
                      exit={{ opacity: 0 }}
                      transition={{ duration: 0.15 }}
                      className="text-sm text-muted"
                    >
                      Screen blanked
                    </motion.span>
                  ) : mode === "standby" ? (
                    <motion.div
                      key="standby"
                      initial={reduced ? { opacity: 0 } : { opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
                      transition={{ duration: 0.22, ease: EASE_OUT }}
                      className="w-full max-w-sm text-start"
                    >
                      <p className="mb-3 text-xs font-semibold uppercase tracking-[0.05em] text-teal">
                        Verses already read
                      </p>
                      <ul className="space-y-2.5 border-t border-border pt-3">
                        {STANDBY_LIST.map((line) => (
                          <li
                            key={line}
                            lang="ta"
                            className="tamil-slide text-sm text-ink sm:text-base"
                          >
                            {line}
                          </li>
                        ))}
                      </ul>
                    </motion.div>
                  ) : (
                    <motion.div
                      key={`${activeItem.id}-${slideIdx}`}
                      initial={
                        reduced
                          ? { opacity: 0 }
                          : { opacity: 0, y: 6, filter: "blur(3px)" }
                      }
                      animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
                      exit={
                        reduced
                          ? { opacity: 0 }
                          : { opacity: 0, y: -4, filter: "blur(3px)" }
                      }
                      transition={{ duration: 0.22, ease: EASE_OUT }}
                    >
                      <p
                        lang="ta"
                        className={`tamil-slide whitespace-pre-line font-semibold text-ink ${
                          activeItem.mode === "bible"
                            ? "max-w-[34ch] text-base sm:text-xl"
                            : "text-lg sm:text-2xl md:text-[1.65rem]"
                        }`}
                      >
                        {slide.text}
                      </p>
                      <p
                        lang="ta"
                        className="tamil-slide mt-4 text-xs text-muted"
                      >
                        {activeItem.title} · {slide.label}
                      </p>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>

              <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={mode === "standby"}
                    onClick={() => stepSlide(-1)}
                    className="press-scale min-h-[34px] rounded-lg border border-border bg-surface px-3.5 py-1.5 text-xs font-semibold text-ink shadow-cal-card hover:bg-subtle disabled:opacity-40"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={mode === "standby"}
                    onClick={() => stepSlide(1)}
                    className="press-scale min-h-[34px] rounded-lg bg-ink px-3.5 py-1.5 text-xs font-semibold text-onInvert shadow-cal-btn hover:bg-ink/90 disabled:opacity-40"
                  >
                    Next slide
                  </button>
                </div>

                <button
                  type="button"
                  onClick={() => setBlanked((b) => !b)}
                  className="press-scale min-h-[34px] rounded-lg border border-border bg-surface px-3.5 py-1.5 text-xs font-medium text-body hover:text-ink"
                >
                  {blanked ? "Show screen" : "Blank screen"}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

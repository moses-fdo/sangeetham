"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useRef, useState } from "react";

type ModeKey = "song" | "bible" | "standby";

const MODES: {
  key: ModeKey;
  label: string;
  desc: string;
  lines: string[];
  standby?: string[];
  caption: string;
}[] = [
  {
    key: "song",
    label: "Song",
    desc: "Clean, high-contrast lyrics sized for the back row, with smooth transitions and optional looping video backgrounds.",
    lines: ["காலை ஒளி போல உமது", "கிருபை வந்தது"],
    caption: "கிருபையின் ஒளி — Sample slide",
  },
  {
    key: "bible",
    label: "Bible",
    desc: "Look up Tamil or English Scripture by reference or words, with chapter locking so the right verse stays on screen.",
    lines: ["கர்த்தர் என் மேய்ப்பராயிருக்கிறார்;", "நான் தாழ்ச்சியடையேன்."],
    caption: "சங்கீதம் 23:1",
  },
  {
    key: "standby",
    label: "Standby",
    desc: "Keep every verse already read visible during the sermon so latecomers and note-takers can easily catch up.",
    lines: [],
    standby: ["சங்கீதம் 23:1–3", "யோவான் 3:16", "ஏசாயா 41:10"],
    caption: "Recent readings list",
  },
];

export function ModesPreview() {
  const reduced = useReducedMotion();
  const [active, setActive] = useState<ModeKey>("song");
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const mode = MODES.find((m) => m.key === active) || MODES[0];

  const onKeyDown = (e: React.KeyboardEvent, idx: number) => {
    let next = -1;
    if (e.key === "ArrowRight") next = (idx + 1) % MODES.length;
    else if (e.key === "ArrowLeft") next = (idx - 1 + MODES.length) % MODES.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = MODES.length - 1;
    if (next === -1) return;
    e.preventDefault();
    setActive(MODES[next].key);
    tabRefs.current[next]?.focus();
  };

  return (
    <div className="flex h-full min-w-0 flex-col justify-between rounded-2xl border border-border bg-surface p-6 shadow-cal-card sm:p-7">
      <div>
        <h3 className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink">
          Three calm modes
        </h3>
        <p className="mt-2 text-sm leading-relaxed text-muted sm:text-[0.95rem]">
          {mode.desc}
        </p>

        <div
          className="mt-5 grid grid-cols-3 gap-1 rounded-xl bg-subtle p-1"
          role="tablist"
          aria-label="Service modes"
        >
          {MODES.map((m, idx) => {
            const selected = m.key === active;
            return (
              <button
                key={m.key}
                ref={(el) => {
                  tabRefs.current[idx] = el;
                }}
                id={`bento-mode-tab-${m.key}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls="bento-mode-panel"
                tabIndex={selected ? 0 : -1}
                onKeyDown={(e) => onKeyDown(e, idx)}
                onClick={() => setActive(m.key)}
                className={`press-scale relative min-h-[34px] rounded-lg py-1.5 text-xs font-semibold transition-colors ${
                  selected ? "text-ink" : "text-muted hover:text-ink"
                }`}
              >
                {selected && (
                  <motion.span
                    layoutId="bento-mode-pill"
                    transition={{ type: "spring", duration: 0.35, bounce: 0 }}
                    className="absolute inset-0 rounded-lg bg-pill shadow-cal-card"
                  />
                )}
                <span className="relative z-10">{m.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        id="bento-mode-panel"
        role="tabpanel"
        aria-labelledby={`bento-mode-tab-${active}`}
        className="mt-5 flex aspect-[16/10] w-full flex-col items-center justify-center rounded-xl bg-black px-5 py-6 text-center"
        aria-live="polite"
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={mode.key}
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 5 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
            transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
          >
            {mode.standby ? (
              <ul className="space-y-1.5 text-start">
                {mode.standby.map((v) => (
                  <li
                    key={v}
                    lang="ta"
                    className="tamil-slide text-base font-medium text-ink"
                  >
                    {v}
                  </li>
                ))}
              </ul>
            ) : (
              <p
                lang="ta"
                className="tamil-slide text-lg font-semibold text-ink sm:text-xl"
              >
                {mode.lines.map((line) => (
                  <span key={line} className="block">
                    {line}
                  </span>
                ))}
              </p>
            )}
            <p lang="ta" className="tamil-slide mt-3 text-[0.72rem] text-muted">
              {mode.caption}
            </p>
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}

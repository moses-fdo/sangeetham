"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useRef, useState } from "react";

const OPTIONS = [
  {
    id: "sarvam",
    label: "Sarvam AI",
    title: "Built for Tamil & Tanglish speech",
    desc: "Optional cloud listening that understands Tamil worship songs and preaching. Completely off until you add your own key and switch it on.",
    privacy: "Opt-in online API",
  },
  {
    id: "offline",
    label: "Offline model",
    title: "Voice listening that stays in the room",
    desc: "Keep audio processing local on your laptop with no internet required. Experimental offline alignment modules are built into the open-source app.",
    privacy: "Audio stays local",
  },
  {
    id: "api",
    label: "Any API",
    title: "Bring your preferred speech service",
    desc: "No vendor lock-in. Connect whatever speech-to-text API fits your church’s language, accuracy, and budget needs.",
    privacy: "Your own provider",
  },
  {
    id: "manual",
    label: "Manual",
    title: "Reliable click-to-advance control",
    desc: "No microphone needed. Advance verses from the laptop or paired phone remote—and step in by hand even while listening is on.",
    privacy: "No mic required",
  },
] as const;

export function AiChoiceCard() {
  const reduced = useReducedMotion();
  const [selected, setSelected] = useState<(typeof OPTIONS)[number]["id"]>("sarvam");
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const current = OPTIONS.find((o) => o.id === selected) || OPTIONS[0];

  const onKeyDown = (e: React.KeyboardEvent, idx: number) => {
    let next = -1;
    if (e.key === "ArrowRight") next = (idx + 1) % OPTIONS.length;
    else if (e.key === "ArrowLeft") next = (idx - 1 + OPTIONS.length) % OPTIONS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = OPTIONS.length - 1;
    if (next === -1) return;
    e.preventDefault();
    setSelected(OPTIONS[next].id);
    tabRefs.current[next]?.focus();
  };

  return (
    <div className="flex h-full min-w-0 flex-col justify-between rounded-2xl border border-border bg-surface p-6 shadow-cal-card sm:p-7">
      <div>
        <h3 className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink">
          Your choice of AI
        </h3>
        <p className="mt-2 text-sm leading-relaxed text-muted sm:text-[0.95rem]">
          Use Sarvam AI, an offline model, any provider through its API, or
          plain manual control.
        </p>

        <div
          className="mt-5 flex flex-wrap gap-1.5 rounded-xl bg-subtle p-1.5"
          role="tablist"
          aria-label="Live sync options"
        >
          {OPTIONS.map((opt, idx) => {
            const active = opt.id === selected;
            return (
              <button
                key={opt.id}
                ref={(el) => {
                  tabRefs.current[idx] = el;
                }}
                id={`ai-tab-${opt.id}`}
                type="button"
                role="tab"
                aria-selected={active}
                aria-controls="ai-panel"
                tabIndex={active ? 0 : -1}
                onKeyDown={(e) => onKeyDown(e, idx)}
                onClick={() => setSelected(opt.id)}
                className={`press-scale relative min-h-[34px] rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                  active ? "text-ink" : "text-muted hover:text-ink"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="ai-pill"
                    transition={{ type: "spring", duration: 0.35, bounce: 0 }}
                    className="absolute inset-0 rounded-lg bg-pill shadow-cal-card"
                  />
                )}
                <span className="relative z-10">{opt.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div
        id="ai-panel"
        role="tabpanel"
        aria-labelledby={`ai-tab-${selected}`}
        className="mt-5 min-h-[120px] rounded-xl border border-border bg-subtle p-4"
        aria-live="polite"
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={current.id}
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
            transition={{ duration: 0.18, ease: [0.2, 0, 0, 1] }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold text-ink">{current.title}</p>
              <span className="shrink-0 rounded-full bg-surface px-2.5 py-0.5 text-[0.7rem] font-medium text-muted shadow-cal-card">
                {current.privacy}
              </span>
            </div>
            <p className="mt-2 text-sm leading-relaxed text-body">
              {current.desc}
            </p>
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}

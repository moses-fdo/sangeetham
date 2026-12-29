"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useState } from "react";

type FaqItem = {
  id: string;
  question: string;
  answer: string;
};

const FAQS: FaqItem[] = [
  {
    id: "internet",
    question: "Do we need internet on Sunday morning?",
    answer:
      "No. Your song library, Bible verses, looping backgrounds, 372 Tamil fonts, and the Wi-Fi phone remote all work 100% offline. Internet is only needed if you choose to enable an online AI speech service or check for app updates.",
  },
  {
    id: "equipment",
    question: "What equipment do we need?",
    answer:
      "A Windows 10 or Windows 11 laptop and a projector or TV connected over HDMI. A local Wi-Fi router lets volunteers control slides from their phone (the installer sets up the Windows Firewall rule automatically). A microphone is completely optional.",
  },
  {
    id: "cost",
    question: "How much does Sangeetham cost?",
    answer:
      "Sangeetham is completely free and open source for churches. You can download it, use it every Sunday, and inspect the source code on GitHub. If you choose to connect an online AI provider using your own API key, any usage fees depend on that provider.",
  },
  {
    id: "import",
    question: "Can we bring in our existing church songs?",
    answer:
      "Yes. You can import PowerPoint (.pptx) decks and structured text files directly, and convert older Tamil encodings—including Bamini, LT-TM, TML_Gangai, shifted Unicode, and NadarSK—into clean modern Unicode.",
  },
  {
    id: "updates",
    question: "Will updating erase our songs, and should we pick Full or Lite?",
    answer:
      "Your local database, playlists, and settings stay safely on your laptop across upgrades. Pick the Full installer (~431 MB) for a first-time setup to get all 31 looping video backgrounds, 4 still backdrops, and 372 Tamil fonts. Pick Lite (~79 MB) for fast, checksum-verified updates once your media is already installed.",
  },
];

export function FaqAccordion() {
  const reduced = useReducedMotion();
  const [openId, setOpenId] = useState<string | null>(FAQS[0].id);

  return (
    <div className="divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface shadow-cal-card">
      {FAQS.map((item) => {
        const isOpen = openId === item.id;
        return (
          <div key={item.id}>
            <button
              type="button"
              aria-expanded={isOpen}
              aria-controls={`faq-panel-${item.id}`}
              onClick={() => setOpenId(isOpen ? null : item.id)}
              className="press-scale flex w-full items-center justify-between gap-6 px-6 py-5 text-left text-[1.05rem] font-semibold text-ink hover:bg-subtle/60 sm:px-7"
            >
              <span>{item.question}</span>
              <motion.span
                animate={{ rotate: isOpen ? 45 : 0 }}
                transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
                className="shrink-0 text-xl font-normal leading-none text-muted"
                aria-hidden="true"
              >
                +
              </motion.span>
            </button>

            <AnimatePresence initial={false}>
              {isOpen && (
                <motion.div
                  id={`faq-panel-${item.id}`}
                  initial={reduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
                  animate={
                    reduced ? { opacity: 1 } : { opacity: 1, height: "auto" }
                  }
                  exit={reduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
                  transition={{ duration: 0.22, ease: [0.2, 0, 0, 1] }}
                  className="overflow-hidden"
                >
                  <p className="max-w-[65ch] px-6 pb-6 text-[0.95rem] leading-relaxed text-body sm:px-7">
                    {item.answer}
                  </p>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        );
      })}
    </div>
  );
}

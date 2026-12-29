"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useMemo, useState } from "react";

type DemoEntry = {
  id: string;
  kind: "Song" | "Bible";
  title: string;
  hint: string;
  keywords: string;
  slide: string;
  caption: string;
};

const DEMO_ITEMS: DemoEntry[] = [
  {
    id: "light-of-grace",
    kind: "Song",
    title: "கிருபையின் ஒளி",
    hint: "Matches “kirubai”, “kaalai”, “oli”",
    keywords: "kirubai kirubaiyin oli kaalai light of grace morning இருள் கிருபை காலை",
    slide: "காலை ஒளி போல உமது\nகிருபை வந்தது\nஇருள் நீங்கி என் உள்ளம் பாடுகிறது",
    caption: "கிருபையின் ஒளி — Sample verse 1",
  },
  {
    id: "john-3-16",
    kind: "Bible",
    title: "யோவான் 3:16 (John 3:16)",
    hint: "No chapter or verse number needed",
    keywords: "loved the world gave his son eternal life anbugoorndhar தேவன் அன்புகூர்ந்தார்",
    slide:
      "தேவன், தம்முடைய ஒரேபேறான குமாரனை விசுவாசிக்கிறவன் எவனோ அவன் கெட்டுப்போகாமல் நித்தியஜீவனை அடையும்படிக்கு, அவரைத் தந்தருளி, இவ்வளவாய் உலகத்தில் அன்புகூர்ந்தார்.",
    caption: "யோவான் 3:16",
  },
  {
    id: "psalm-23",
    kind: "Bible",
    title: "சங்கீதம் 23:1–2 (Psalm 23)",
    hint: "Matches “shepherd”, “meyppar”",
    keywords: "shepherd lack nothing green pastures quiet waters meyppar கர்த்தர் மேய்ப்பர்",
    slide:
      "கர்த்தர் என் மேய்ப்பராயிருக்கிறார்;\nநான் தாழ்ச்சியடையேன்.\nஅவர் என்னைப் புல்லுள்ள இடங்களில் மேய்த்து,\nஅமர்ந்த தண்ணீர்கள் அண்டையில் என்னைக் கொண்டுபோய் விடுகிறார்.",
    caption: "சங்கீதம் 23:1–2",
  },
];

const QUICK = ["kirubai", "loved the world", "meyppar"];

export function SearchDemo() {
  const reduced = useReducedMotion();
  const [query, setQuery] = useState("loved the world");
  const [selectedId, setSelectedId] = useState("john-3-16");

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return DEMO_ITEMS;
    return DEMO_ITEMS.filter((item) =>
      `${item.title} ${item.keywords}`.toLowerCase().includes(q)
    );
  }, [query]);

  const active =
    matches.find((m) => m.id === selectedId) || matches[0] || DEMO_ITEMS[0];

  const apply = (val: string) => {
    setQuery(val);
    const q = val.trim().toLowerCase();
    const first = DEMO_ITEMS.find((item) =>
      `${item.title} ${item.keywords}`.toLowerCase().includes(q)
    );
    if (first) setSelectedId(first.id);
  };

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:items-center">
      <div className="min-w-0">
        <h3 className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink sm:text-[1.75rem]">
          Search by the words you remember—no verse numbers needed
        </h3>
        <p className="mt-2.5 text-[0.95rem] leading-relaxed text-muted">
          Type a partial line in Tamil, Tanglish, or English—even without a
          Tamil keyboard. Sangeetham searches across{" "}
          <span className="font-medium text-ink tabular-nums">7,781</span>{" "}
          cleaned, deduplicated songs and your Bible translations right on your
          laptop.
        </p>

        <div className="mt-5">
          <label htmlFor="bento-search" className="sr-only">
            Search sample songs or Bible verses
          </label>
          <input
            id="bento-search"
            name="bento-search"
            type="search"
            value={query}
            onChange={(e) => apply(e.target.value)}
            placeholder="kirubai, meyppar, loved the world…"
            className="w-full rounded-lg border border-borderStrong bg-subtle px-3.5 py-2.5 text-base text-ink placeholder:text-muted focus:border-ink focus:bg-surface focus:outline-none sm:text-sm"
          />
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <span className="me-1">Try:</span>
            {QUICK.map((term) => {
              const current = query.trim().toLowerCase() === term;
              return (
                <button
                  key={term}
                  type="button"
                  aria-pressed={current}
                  onClick={() => apply(term)}
                  className={`press-scale relative min-h-[30px] rounded-md border px-2.5 py-1 font-medium transition-colors ${
                    current
                      ? "border-ink bg-ink text-onInvert"
                      : "border-border bg-surface text-body hover:text-ink"
                  }`}
                >
                  {term}
                </button>
              );
            })}
          </div>
        </div>

        <div className="mt-4 divide-y divide-border overflow-hidden rounded-xl border border-border bg-surface">
          {matches.length === 0 ? (
            <div className="px-4 py-4 text-sm text-muted">
              <p>No sample match for “{query}”.</p>
              <button
                type="button"
                onClick={() => apply("")}
                className="mt-1.5 font-semibold text-teal-deep underline underline-offset-4 hover:text-ink"
              >
                Clear search
              </button>
            </div>
          ) : (
            matches.map((item) => {
              const isSelected = item.id === active.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => setSelectedId(item.id)}
                  className={`flex w-full min-w-0 items-center justify-between gap-3 px-4 py-3 text-start transition-colors ${
                    isSelected ? "bg-subtle" : "hover:bg-subtle/60"
                  }`}
                >
                  <div className="min-w-0">
                    <span
                      lang="ta"
                      className="tamil-slide block text-sm font-semibold text-ink"
                    >
                      {item.title}
                    </span>
                    <span className="block text-xs text-muted">{item.hint}</span>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[0.7rem] font-semibold ${
                      isSelected
                        ? "bg-ink text-onInvert"
                        : "bg-subtle text-muted"
                    }`}
                  >
                    {item.kind}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>

      <div
        className="flex aspect-video w-full min-w-0 flex-col items-center justify-center overflow-hidden rounded-xl bg-black px-6 py-8 text-center sm:px-10"
        aria-live="polite"
      >
        <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={active.id}
            initial={reduced ? { opacity: 0 } : { opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
            transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
          >
            <p
              lang="ta"
              className={`tamil-slide whitespace-pre-line font-semibold text-ink ${
                active.kind === "Bible"
                  ? "max-w-[34ch] text-base sm:text-xl"
                  : "text-xl sm:text-2xl"
              }`}
            >
              {active.slide}
            </p>
            <p lang="ta" className="tamil-slide mt-4 text-xs text-muted">
              {active.caption}
            </p>
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}

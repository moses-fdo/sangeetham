"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { LatestDownloadLink } from "./LatestDownloadLink";

const NAV_LINKS = [
  { href: "#search", label: "Search" },
  { href: "#setup", label: "Setup" },
  { href: "#modes", label: "Modes" },
  { href: "#about", label: "About" },
  { href: "#faq", label: "FAQ" },
];

export function SiteHeader() {
  const reduced = useReducedMotion();
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        toggleRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  return (
    <header className="sticky top-0 z-40 border-b border-border/80 bg-canvas/85 backdrop-blur-md">
      <div className="mx-auto flex h-[68px] w-full max-w-6xl items-center justify-between gap-4 px-5 sm:px-8">
        <a
          href="#top"
          className="press-scale flex min-w-0 shrink-0 items-center gap-2"
        >
          <Image
            src="/assets/icon-64.png"
            alt=""
            width={28}
            height={28}
            className="shrink-0 rounded-md"
          />
          <span className="font-display text-[1.2rem] font-semibold tracking-[-0.02em] text-ink">
            Sangeetham
          </span>
        </a>

        {/* Cal.com signature centered pill navigation */}
        <nav
          className="hidden items-center gap-1 rounded-full border border-border bg-surface px-1.5 py-1 shadow-cal-card md:flex"
          aria-label="Primary"
        >
          {NAV_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="rounded-full px-3.5 py-1.5 text-[0.875rem] font-medium text-body transition-colors hover:bg-subtle hover:text-ink"
            >
              {link.label}
            </a>
          ))}
        </nav>

        <div className="flex shrink-0 items-center gap-3">
          <a
            href="https://github.com/moses-fdo/sangeetham"
            target="_blank"
            rel="noopener noreferrer"
            className="hidden text-[0.875rem] font-medium text-body transition-colors hover:text-ink lg:inline-flex"
          >
            GitHub
          </a>
          <LatestDownloadLink className="press-scale hidden min-h-[38px] items-center justify-center rounded-lg bg-ink px-4 py-2 text-[0.875rem] font-semibold text-onInvert shadow-cal-btn hover:bg-ink/90 sm:inline-flex">
            Get Sangeetham
          </LatestDownloadLink>

          <button
            ref={toggleRef}
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            aria-controls="mobile-menu"
            aria-label={open ? "Close menu" : "Open menu"}
            className="press-scale inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-border bg-surface text-ink md:hidden"
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              aria-hidden="true"
            >
              {open ? (
                <>
                  <line x1="6" y1="6" x2="18" y2="18" />
                  <line x1="18" y1="6" x2="6" y2="18" />
                </>
              ) : (
                <>
                  <line x1="4" y1="7" x2="20" y2="7" />
                  <line x1="4" y1="12" x2="20" y2="12" />
                  <line x1="4" y1="17" x2="20" y2="17" />
                </>
              )}
            </svg>
          </button>
        </div>
      </div>

      <AnimatePresence>
        {open && (
          <motion.nav
            id="mobile-menu"
            aria-label="Mobile"
            initial={reduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
            animate={reduced ? { opacity: 1 } : { opacity: 1, height: "auto" }}
            exit={reduced ? { opacity: 0 } : { opacity: 0, height: 0 }}
            transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
            className="max-h-[calc(100dvh-68px)] overflow-y-auto overscroll-contain border-t border-border bg-surface md:hidden"
          >
            <div className="flex flex-col divide-y divide-border px-5 pb-5 pt-1">
              {NAV_LINKS.map((link) => (
                <a
                  key={link.href}
                  href={link.href}
                  onClick={() => setOpen(false)}
                  className="py-3 text-[0.95rem] font-medium text-ink"
                >
                  {link.label}
                </a>
              ))}
              <div className="pt-4">
                <LatestDownloadLink className="press-scale inline-flex min-h-[44px] w-full items-center justify-center rounded-lg bg-ink px-4 py-2.5 text-sm font-semibold text-onInvert">
                  Get Sangeetham
                </LatestDownloadLink>
              </div>
            </div>
          </motion.nav>
        )}
      </AnimatePresence>
    </header>
  );
}

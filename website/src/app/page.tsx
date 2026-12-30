import Image from "next/image";
import { AiChoiceCard } from "@/components/AiChoiceCard";
import { FaqAccordion } from "@/components/FaqAccordion";
import { HeroStage } from "@/components/HeroStage";
import { LatestDownloadLink } from "@/components/LatestDownloadLink";
import { ModesPreview } from "@/components/ModesPreview";
import { Reveal } from "@/components/Reveal";
import { SearchDemo } from "@/components/SearchDemo";
import { SiteHeader } from "@/components/SiteHeader";

export default function HomePage() {
  return (
    <div id="top" className="min-h-screen bg-canvas text-ink">
      <SiteHeader />

      <main id="main">
        {/* 1. CAL.COM-STYLE CENTERED HERO + LIVE INTERACTIVE WIDGET */}
        <HeroStage />

        {/* 2. VERIFIED REPOSITORY FACTS STRIP */}
        <section className="border-b border-border bg-surface py-8">
          <div className="mx-auto grid w-full max-w-6xl grid-cols-2 gap-6 px-5 sm:grid-cols-4 sm:px-8">
            <div>
              <p className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink tabular-nums sm:text-3xl">
                7,781
              </p>
              <p className="mt-0.5 text-sm text-muted">
                Deduplicated Tamil &amp; bilingual songs
              </p>
            </div>
            <div>
              <p className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink tabular-nums sm:text-3xl">
                177,381
              </p>
              <p className="mt-0.5 text-sm text-muted">
                Searchable lyric lines offline
              </p>
            </div>
            <div>
              <p className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink tabular-nums sm:text-3xl">
                372
              </p>
              <p className="mt-0.5 text-sm text-muted">
                Tamil fonts bundled in Full
              </p>
            </div>
            <div>
              <p className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink tabular-nums sm:text-3xl">
                31
              </p>
              <p className="mt-0.5 text-sm text-muted">
                Looping video backgrounds included
              </p>
            </div>
          </div>
        </section>

        {/* 3. CAL.COM 3-STEP SETUP CARD */}
        <section id="setup" className="py-20 sm:py-24">
          <div className="mx-auto w-full max-w-6xl px-5 sm:px-8">
            <Reveal className="mx-auto max-w-2xl text-center">
              <div className="mb-3 inline-flex rounded-full border border-border bg-surface px-3 py-1 text-xs font-medium text-muted shadow-cal-card">
                Setup
              </div>
              <h2 className="font-display text-3xl font-semibold leading-[1.12] tracking-[-0.03em] text-ink sm:text-[2.6rem]">
                From download to live projection in minutes
              </h2>
              <p className="mt-3 text-base text-muted sm:text-lg">
                First launch greets you in English or{" "}
                <span className="tamil-slide" lang="ta">தமிழ்</span>, so any
                volunteer can prepare Sunday morning without waiting on an IT
                person.
              </p>
            </Reveal>

            <Reveal delay={0.06} className="mt-12">
              <ol className="grid divide-y divide-border overflow-hidden rounded-2xl border border-border bg-surface shadow-cal-card md:grid-cols-3 md:divide-x md:divide-y-0">
                <li className="flex flex-col justify-between p-7">
                  <div>
                    <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-subtle text-xs font-semibold text-ink tabular-nums">
                      01
                    </span>
                    <h3 className="mt-4 font-display text-xl font-semibold tracking-[-0.015em] text-ink">
                      Mic check (optional)
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-muted">
                      Choose a room mic if you want Sangeetham to follow along
                      with singing or preaching, or skip it and advance slides
                      by hand.
                    </p>
                  </div>
                  <div className="mt-6 rounded-xl border border-border bg-subtle px-4 py-3 text-xs font-medium text-body">
                    Voice following is always optional
                  </div>
                </li>

                <li className="flex flex-col justify-between p-7">
                  <div>
                    <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-subtle text-xs font-semibold text-ink tabular-nums">
                      02
                    </span>
                    <h3 className="mt-4 font-display text-xl font-semibold tracking-[-0.015em] text-ink">
                      Connect your projector
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-muted">
                      Plug in HDMI. Sangeetham detects the second screen and
                      opens the clean lyric view fullscreen with no menus or
                      cursor.
                    </p>
                  </div>
                  <div className="mt-6 rounded-xl border border-border bg-subtle px-4 py-3 text-xs font-medium text-body">
                    Automatic fullscreen HDMI output
                  </div>
                </li>

                <li className="flex flex-col justify-between p-7">
                  <div>
                    <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-subtle text-xs font-semibold text-ink tabular-nums">
                      03
                    </span>
                    <h3 className="mt-4 font-display text-xl font-semibold tracking-[-0.015em] text-ink">
                      Pick a mode &amp; begin
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-muted">
                      Switch between Song, Bible, Standby, Logo, or Blank—and
                      lock the active song or chapter so nothing changes by
                      accident.
                    </p>
                  </div>
                  <div className="mt-6 flex gap-1.5 rounded-xl border border-border bg-subtle p-1.5 text-xs font-semibold">
                    <span className="flex-1 rounded-md bg-ink py-1.5 text-center text-onInvert">
                      Song
                    </span>
                    <span className="flex-1 rounded-md py-1.5 text-center text-muted">
                      Bible
                    </span>
                    <span className="flex-1 rounded-md py-1.5 text-center text-muted">
                      Standby
                    </span>
                  </div>
                </li>
              </ol>
            </Reveal>
          </div>
        </section>

        {/* 4. CAL.COM BENTO GRID (Search, Modes, Phone Remote, AI Choice, Desktop Booth) */}
        <section id="modes" className="pb-20 sm:pb-24">
          <div className="mx-auto w-full max-w-6xl px-5 sm:px-8">
            <Reveal className="mx-auto max-w-2xl text-center">
              <h2 className="font-display text-3xl font-semibold leading-[1.12] tracking-[-0.03em] text-ink sm:text-[2.6rem]">
                Everything a church media desk actually needs
              </h2>
              <p className="mt-3 text-base text-muted sm:text-lg">
                Fast bilingual search, PowerPoint import, clean fonts, and phone
                control—all running locally without a subscription.
              </p>
            </Reveal>

            <div className="mt-12 grid gap-5 lg:grid-cols-2">
              {/* Wide Bento Card: Interactive Tanglish Search Demo */}
              <Reveal
                className="rounded-2xl border border-border bg-surface p-6 shadow-cal-card sm:p-8 lg:col-span-2"
              >
                <div id="search" className="scroll-mt-24">
                  <SearchDemo />
                </div>
              </Reveal>

              {/* Bento Card: Three Calm Modes */}
              <Reveal delay={0.04}>
                <ModesPreview />
              </Reveal>

              {/* Bento Card: Your Choice of AI */}
              <Reveal delay={0.08}>
                <AiChoiceCard />
              </Reveal>

              {/* Bento Card: Phone Remote (Both Live Screens) */}
              <Reveal
                delay={0.04}
                className="overflow-hidden rounded-2xl border border-border bg-surface p-6 shadow-cal-card sm:p-8 lg:col-span-2"
              >
                <div className="grid gap-8 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:items-center">
                  <div className="min-w-0">
                    <h3 className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink sm:text-[1.75rem]">
                      Search &amp; control from any phone
                    </h3>
                    <p className="mt-3 text-[0.95rem] leading-relaxed text-muted">
                      No app install required. Open the remote link on church
                      Wi-Fi, switch between Song Mode and Bible Mode, tap
                      Record for live voice following, browse every slide with
                      clear <span className="font-medium text-ink">ON AIR</span>{" "}
                      highlighting, or change backgrounds from anywhere in the
                      room.
                    </p>
                    <p className="mt-4 text-sm text-muted">
                      Left: Live remote controls · Right: Full slide deck view
                    </p>
                  </div>

                  <div className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-subtle p-3 sm:gap-5 sm:p-5">
                    <figure className="min-w-0">
                      <Image
                        src="/assets/remote-live.webp"
                        alt="Sangeetham mobile remote showing Song Mode, Bible Mode, Record button, and Prev/Next slide controls"
                        width={640}
                        height={1235}
                        className="shot-outline mx-auto h-auto w-full max-w-[260px] rounded-[20px]"
                      />
                    </figure>
                    <figure className="min-w-0">
                      <Image
                        src="/assets/remote-slides.webp"
                        alt="Sangeetham mobile remote slides deck with Slides, BG, and Display tabs and ON AIR chorus highlight"
                        width={640}
                        height={1233}
                        className="shot-outline mx-auto h-auto w-full max-w-[260px] rounded-[20px]"
                      />
                    </figure>
                  </div>
                </div>
              </Reveal>

              {/* Bento Card: Real Desktop Booth (Full-Width Showcase) */}
              <Reveal
                delay={0.08}
                className="overflow-hidden rounded-2xl border border-border bg-surface p-6 shadow-cal-card sm:p-8 lg:col-span-2"
              >
                <div className="max-w-2xl">
                  <h3 className="font-display text-2xl font-semibold tracking-[-0.02em] text-ink sm:text-[1.75rem]">
                    One calm window for the volunteer
                  </h3>
                  <p className="mt-2.5 text-[0.95rem] leading-relaxed text-muted">
                    All{" "}
                    <span className="font-medium text-ink tabular-nums">
                      7,781
                    </span>{" "}
                    songs (
                    <span className="tabular-nums">7,414</span> Tamil and{" "}
                    <span className="tabular-nums">367</span> English),{" "}
                    <span className="tabular-nums">35</span> looping video and
                    photo backgrounds, live output, slide editing,{" "}
                    <span className="font-medium text-ink">TA + EN</span>{" "}
                    toggle, Lock, and band notes stay side by side in one clean
                    workspace.
                  </p>
                </div>
                <div className="mt-6 overflow-hidden rounded-xl border border-border bg-subtle p-2 sm:p-3">
                  <Image
                    src="/assets/operator-desk-v2.webp"
                    alt="Sangeetham desktop booth showing 7,781 songs, golden bokeh video background behind Tamil lyrics, slide deck, looping backgrounds, and stage controls"
                    width={1600}
                    height={900}
                    className="shot-outline w-full rounded-lg"
                  />
                </div>
              </Reveal>
            </div>
          </div>
        </section>

        {/* 5. ABOUT THE MAKER */}
        <section id="about" className="border-t border-border bg-surface py-20 sm:py-24">
          <div className="mx-auto w-full max-w-4xl px-5 sm:px-8">
            <Reveal className="rounded-2xl border border-border bg-canvas p-7 sm:p-10">
              <div className="grid gap-6 md:grid-cols-[minmax(0,0.55fr)_minmax(0,1fr)] md:items-start">
                <h2 className="font-display text-3xl font-semibold leading-[1.12] tracking-[-0.03em] text-ink">
                  Built by Moses Fernando
                </h2>
                <div>
                  <p className="text-lg leading-relaxed text-ink">
                    Sangeetham is an independent, open-source project by{" "}
                    <strong>Moses Fernando</strong>, a full-stack developer and
                    AI/ML engineer based in India.
                  </p>
                  <p className="mt-3 text-[0.95rem] leading-relaxed text-body">
                    Every release—from cleaning and deduplicating 7,781 Tamil
                    songs to bundling readable fonts and hardening local Wi-Fi
                    pairing—is built with one goal: giving churches software
                    that simply works on Sunday morning.
                  </p>
                  <div className="mt-6 flex flex-wrap gap-3">
                    <a
                      href="https://mosesfdo.vercel.app"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="press-scale rounded-lg bg-ink px-4 py-2 text-sm font-semibold text-onInvert hover:bg-ink/90"
                    >
                      Visit mosesfdo.vercel.app
                    </a>
                    <a
                      href="https://github.com/moses-fdo/sangeetham"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="press-scale rounded-lg border border-borderStrong bg-surface px-4 py-2 text-sm font-medium text-ink hover:bg-subtle"
                    >
                      View on GitHub
                    </a>
                  </div>
                </div>
              </div>
            </Reveal>
          </div>
        </section>

        {/* 6. FAQ */}
        <section id="faq" className="border-t border-border py-20 sm:py-24">
          <div className="mx-auto w-full max-w-4xl px-5 sm:px-8">
            <Reveal className="mb-10 text-center">
              <h2 className="font-display text-3xl font-semibold leading-[1.12] tracking-[-0.03em] text-ink sm:text-[2.4rem]">
                Frequently asked questions
              </h2>
            </Reveal>
            <Reveal delay={0.05}>
              <FaqAccordion />
            </Reveal>
          </div>
        </section>

        {/* 7. CAL.COM SIGNATURE CLOSING CTA CARD */}
        <section className="px-5 pb-16 sm:px-8 sm:pb-20">
          <Reveal className="mx-auto max-w-6xl overflow-hidden rounded-3xl border border-border bg-surface px-6 py-16 text-center text-white shadow-cal-hero sm:px-12 sm:py-20">
            <Image
              src="/assets/icon-192.png"
              alt=""
              width={56}
              height={56}
              className="mx-auto mb-6 rounded-2xl"
            />
            <h2 className="mx-auto max-w-2xl font-display text-3xl font-semibold leading-[1.08] tracking-[-0.03em] text-white sm:text-5xl">
              Calmer worship slides for every Sunday.
            </h2>
            <p className="mx-auto mt-4 max-w-lg text-base text-muted sm:text-lg">
              Choose the Full installer (~431 MB) for all videos, photos, and
              Tamil fonts—or Lite (~79 MB) for quick updates.
            </p>
            <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
              <LatestDownloadLink className="press-scale inline-flex min-h-[46px] items-center justify-center rounded-lg bg-ink px-6 text-[0.95rem] font-semibold text-onInvert hover:bg-ink/90">
                Get Sangeetham
              </LatestDownloadLink>
              <LatestDownloadLink
                variant="lite"
                className="press-scale inline-flex min-h-[46px] items-center justify-center rounded-lg border border-borderStrong bg-subtle px-5 text-[0.95rem] font-medium text-ink hover:border-ink/40"
              >
                Download Lite
              </LatestDownloadLink>
            </div>
          </Reveal>
        </section>
      </main>

      {/* 8. CAL.COM DEEP DARK 4-COLUMN FOOTER */}
      <footer className="border-t border-border bg-dark pb-12 pt-14 text-white">
        <div className="mx-auto grid w-full max-w-6xl gap-10 px-5 sm:grid-cols-2 sm:px-8 lg:grid-cols-4">
          <div className="sm:col-span-2 lg:col-span-1">
            <Image
              src="/assets/logo-dark.png"
              alt="Sangeetham"
              width={175}
              height={68}
              className="h-auto w-[175px]"
            />
            <p className="mt-3 max-w-xs text-sm leading-relaxed text-white/60">
              Free, open-source Tamil lyrics and Bible projection software for
              Windows. Offline-first, privacy-respecting, and built for real
              church services.
            </p>
          </div>

          <div className="flex flex-col gap-2.5 text-sm">
            <p className="font-semibold text-white">Product</p>
            <a href="#search" className="text-white/65 hover:text-white">
              Search demo
            </a>
            <a href="#setup" className="text-white/65 hover:text-white">
              Setup
            </a>
            <a href="#modes" className="text-white/65 hover:text-white">
              Modes &amp; features
            </a>
            <a href="#faq" className="text-white/65 hover:text-white">
              FAQ
            </a>
          </div>

          <div className="flex flex-col gap-2.5 text-sm">
            <p className="font-semibold text-white">Download</p>
            <LatestDownloadLink className="text-white/65 hover:text-white">
              Get Sangeetham (Full)
            </LatestDownloadLink>
            <LatestDownloadLink
              variant="lite"
              className="text-white/65 hover:text-white"
            >
              Download Lite
            </LatestDownloadLink>
            <a
              href="https://github.com/moses-fdo/sangeetham/releases/latest"
              target="_blank"
              rel="noopener noreferrer"
              className="text-body hover:text-ink"
            >
              Read release notes on GitHub
            </a>
          </div>

          <div className="flex flex-col gap-2.5 text-sm">
            <p className="font-semibold text-ink">Contact</p>
            <a
              href="mailto:dmosesfernando@gmail.com"
              className="break-all text-body hover:text-ink"
            >
              dmosesfernando@gmail.com
            </a>
            <a
              href="https://mosesfdo.vercel.app"
              target="_blank"
              rel="noopener noreferrer"
              className="text-body hover:text-ink"
            >
              mosesfdo.vercel.app
            </a>
            <a
              href="https://github.com/moses-fdo/sangeetham"
              target="_blank"
              rel="noopener noreferrer"
              className="text-body hover:text-ink"
            >
              View source on GitHub
            </a>
          </div>
        </div>

        <div className="mx-auto mt-12 w-full max-w-6xl border-t border-white/10 px-5 pt-6 text-xs text-white/50 sm:px-8">
          <p>
            Open-source software by{" "}
            <a
              href="https://mosesfdo.vercel.app"
              target="_blank"
              rel="noopener noreferrer"
              className="text-white/80 underline underline-offset-4 hover:text-white"
            >
              Moses Fernando
            </a>
            . Churches remain responsible for copyright and licensing
            permissions on any song lyrics, Bible translations, or media they
            use or redistribute.
          </p>
        </div>
      </footer>
    </div>
  );
}

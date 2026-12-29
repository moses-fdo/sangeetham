"use client";

import { useEffect, useState } from "react";

const FALLBACK_FULL =
  "https://github.com/moses-fdo/sangeetham/releases/download/v1.2.0/Sangeetham-Setup-v1.2.0-Full.exe";
const FALLBACK_LITE =
  "https://github.com/moses-fdo/sangeetham/releases/download/v1.2.0/Sangeetham-Setup-v1.2.0-Lite.exe";

type ReleaseLinks = {
  full: string;
  lite: string;
};

let cachedLinks: ReleaseLinks | null = null;
let inflight: Promise<ReleaseLinks> | null = null;

function fetchLatestLinks(): Promise<ReleaseLinks> {
  if (cachedLinks) return Promise.resolve(cachedLinks);
  if (inflight) return inflight;

  inflight = fetch(
    "https://api.github.com/repos/moses-fdo/sangeetham/releases/latest",
    { headers: { Accept: "application/vnd.github+json" } }
  )
    .then(async (res) => {
      if (!res.ok) return { full: FALLBACK_FULL, lite: FALLBACK_LITE };
      const data = await res.json();
      const assets: Array<{ name?: string; browser_download_url?: string }> =
        Array.isArray(data?.assets) ? data.assets : [];

      const full = assets.find((a) =>
        a.name?.toLowerCase().endsWith("-full.exe")
      )?.browser_download_url;
      const lite = assets.find((a) =>
        a.name?.toLowerCase().endsWith("-lite.exe")
      )?.browser_download_url;

      cachedLinks = {
        full: full || FALLBACK_FULL,
        lite: lite || FALLBACK_LITE,
      };
      return cachedLinks;
    })
    .catch(() => ({ full: FALLBACK_FULL, lite: FALLBACK_LITE }));

  return inflight;
}

type Props = {
  variant?: "full" | "lite";
  className?: string;
  children: React.ReactNode;
};

export function LatestDownloadLink({
  variant = "full",
  className = "",
  children,
}: Props) {
  const [href, setHref] = useState(
    variant === "lite" ? FALLBACK_LITE : FALLBACK_FULL
  );

  useEffect(() => {
    let active = true;
    fetchLatestLinks().then((links) => {
      if (active) setHref(variant === "lite" ? links.lite : links.full);
    });
    return () => {
      active = false;
    };
  }, [variant]);

  return (
    <a href={href} className={className}>
      {children}
    </a>
  );
}

import type { Metadata, Viewport } from "next";
import { Inter, Noto_Sans_Tamil } from "next/font/google";
import { MotionShell } from "@/components/MotionShell";
import { ScrollProgressBar } from "@/components/ScrollProgressBar";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-inter",
  display: "swap",
});

const notoTamil = Noto_Sans_Tamil({
  subsets: ["tamil"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-tamil",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL("https://github.com/moses-fdo/sangeetham"),
  title: "Sangeetham (சங்கீதம்) — Tamil Worship Lyrics & Bible Projection",
  description:
    "Free, open-source church presentation software for Windows. Search 7,781 Tamil songs and Bible verses in Tanglish or English, project cleanly over HDMI, and control slides from any phone on church Wi-Fi.",
  icons: {
    icon: "/assets/icon-64.png",
    apple: "/assets/icon-192.png",
  },
  openGraph: {
    title: "Sangeetham (சங்கீதம்) — Tamil Worship Lyrics & Bible Projection",
    description:
      "Search 7,781 Tamil songs and Bible verses by the words you remember—even in Tanglish. Built for pastors, worship teams, and church volunteers.",
    images: ["/assets/operator-desk-v2.webp"],
  },
};

export const viewport: Viewport = {
  themeColor: "#0a0a0a",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${inter.variable} ${notoTamil.variable}`}>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="preconnect"
          href="https://fonts.gstatic.com"
          crossOrigin="anonymous"
        />
        <link
          href="https://fonts.googleapis.com/css2?family=Cal+Sans&display=swap"
          rel="stylesheet"
        />
      </head>
      <body className="font-sans bg-canvas text-ink antialiased selection:bg-teal selection:text-onInvert">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:bg-ink focus:px-4 focus:py-2 focus:font-semibold focus:text-onInvert"
        >
          Skip to content
        </a>
        <MotionShell>
          <ScrollProgressBar />
          {children}
        </MotionShell>
      </body>
    </html>
  );
}

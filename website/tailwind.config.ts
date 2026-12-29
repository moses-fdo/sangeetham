import type { Config } from "tailwindcss";

const config: Config = {
  future: {
    // Wrap all hover: utilities in @media (hover: hover) and (pointer: fine) (better-ui)
    hoverOnlyWhenSupported: true,
  },
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Cal.com architectural dark-mode monochrome palette + Sangeetham teal accent
        canvas: "#0a0a0a",
        surface: "#121212",
        subtle: "#1b1b1c",
        pill: "#2a2a2e",
        ink: "#fafafa",
        body: "#c4c4c8",
        muted: "#9a9aa2",
        border: "#262629",
        borderStrong: "#63636b",
        dark: "#070707",
        darkCard: "#161618",
        onInvert: "#0a0a0a",
        onInvertMuted: "#3f3f46",
        teal: {
          DEFAULT: "#62aba0",
          deep: "#7fc4b9",
          soft: "rgba(98, 171, 160, 0.14)",
        },
      },
      fontFamily: {
        display: [
          '"Cal Sans"',
          "var(--font-inter)",
          "var(--font-tamil)",
          "system-ui",
          "sans-serif",
        ],
        sans: ["var(--font-inter)", "var(--font-tamil)", "system-ui", "sans-serif"],
        tamil: ["var(--font-tamil)", "var(--font-inter)", "sans-serif"],
      },
      boxShadow: {
        "cal-card":
          "0 0 0 1px rgba(255, 255, 255, 0.04), 0 1px 2px rgba(0, 0, 0, 0.4)",
        "cal-hero":
          "0 0 0 1px rgba(255, 255, 255, 0.07), 0 28px 70px -20px rgba(0, 0, 0, 0.85), 0 4px 16px rgba(0, 0, 0, 0.45)",
        "cal-btn":
          "0 1px 2px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.25)",
      },
    },
  },
  plugins: [],
};

export default config;

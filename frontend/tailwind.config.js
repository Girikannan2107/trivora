/** @type {import('tailwindcss').Config} */
// Palette shared with Sentra: warm grey page, near-black header, charcoal sidebar, navy primary, amber accent.
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        page: "#F0EFEB",
        top: "#18181B",
        side: "#222226",
        side2: "#2E2E33",
        ink: "#111827",
        muted: "#6B7280",
        faint: "#9CA3AF",
        line: "#E5E7EB",
        line2: "#D1D5DB",
        brand: "#1E3A5F",
        brand2: "#16305A",
        lav: "#EFF6FF",
        amber: "#CD881A",
        good: "#15803D",
        goodbg: "#F0FDF4",
        warn: "#B45309",
        warnbg: "#FFFBEB",
        crit: "#B91C1C",
        critbg: "#FEF2F2",
        violet: "#6D4BD8",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "Noto Sans", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      boxShadow: { card: "0 1px 2px rgba(17,24,39,.04)" },
    },
  },
  plugins: [],
};

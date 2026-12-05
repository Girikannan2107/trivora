/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        page: "#F8FAFC",
        side: "#111827",
        side2: "#1F2937",
        ink: "#0F172A",
        muted: "#64748B",
        faint: "#94A3B8",
        line: "#E2E8F0",
        line2: "#CBD5E1",
        brand: "#4355E0",
        brand2: "#3445C8",
        lav: "#EEF0FF",
        good: "#0F7A4F",
        goodbg: "#E7F6EF",
        warn: "#B45309",
        warnbg: "#FEF3E2",
        crit: "#C2362B",
        critbg: "#FDECEA",
        violet: "#6D4BD8",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      boxShadow: { card: "0 1px 2px rgba(15,23,42,.04), 0 1px 3px rgba(15,23,42,.06)" },
    },
  },
  plugins: [],
};

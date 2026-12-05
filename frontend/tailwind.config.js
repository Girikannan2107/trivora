/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        page: "#efefeb",
        ink: "#1c1c1c",
        muted: "#73736d",
        faint: "#a3a39c",
        line: "#e2e2dc",
        line2: "#cfcfc8",
        bar: "#1e1e1e",
        bar2: "#2a2a2a",
        navy: "#1f3a5f",
        navy2: "#162c49",
        crit: "#d92d20",
        amber: "#d97706",
        good: "#15803d",
        accent: "#f59e0b",
        violet: "#6d28d9",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};

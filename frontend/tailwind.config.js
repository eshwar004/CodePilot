/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1e293b",
        muted: "#64748b",
        line: "#e2e8f0",
        canvas: "#f8fafc",
        primary: "#475569",
      },
      boxShadow: { panel: "0 1px 2px rgb(15 23 42 / 0.04)" },
    },
  },
  plugins: [],
};

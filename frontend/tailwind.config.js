/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: { 50: "#FDEEF0", 100: "#FAD5DA", 500: "#E23B4E", 600: "#C81E3A", 700: "#A3122A", 900: "#5E0A18" },
        trust: { 50: "#E8F5F3", 600: "#0F766E", 700: "#0B5C56" },
        hope: "#F2A541",
        ink: "#0B0B10",
        surface: { DEFAULT: "#F5F3F1", 2: "#E9E6E3" },
        line: "#E4E1DD",
        muted: "#5F5E66",
        ok: "#15803D", warn: "#B45309", bad: "#B91C1C", emergency: "#DC2626",
      },
      fontFamily: {
        sans: ["Onest", "Noto Sans Bengali", "system-ui", "sans-serif"],
        bn: ["Noto Sans Bengali", "Hind Siliguri", "Onest", "system-ui", "sans-serif"],
      },
      borderRadius: { card: "1.5rem", "card-sm": "1rem", control: "0.75rem" },
      maxWidth: { shell: "80rem" },
    },
  },
  plugins: [],
};

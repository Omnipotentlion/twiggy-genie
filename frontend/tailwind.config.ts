import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#FAF8F5",
        surface: "#FFFFFF",
        ink: "#18181B",
        muted: "#52525B",
        border: "#E6E2DC",
        accent: "#E04F16",
        "accent-hover": "#C2410C",
        "accent-soft": "#FFF5F0",
        veg: "#15803D",
        "veg-soft": "#DCFCE7",
        nonveg: "#B91C1C",
        star: "#D97706",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "sans-serif"],
        heading: ["var(--font-plus-jakarta)", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;

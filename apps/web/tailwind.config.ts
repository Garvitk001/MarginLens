import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "IBM Plex Sans", "Inter", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "JetBrains Mono", "ui-monospace", "monospace"],
      },
      colors: {
        canvas: "#FAFAFA",
        surface: "#FFFFFF",
        ink: {
          primary: "#18181B",
          secondary: "#52525B",
          muted: "#71717A",
        },
        border: {
          hairline: "#E4E4E7",
        },
      },
    },
  },
  plugins: [],
};

export default config;

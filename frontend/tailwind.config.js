/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        forest: {
          900: "#1B4332",
          800: "#24553F",
          700: "#2D6A4F",
          600: "#40916C",
          100: "#D8F3DC",
          50: "#F2FAF4",
        },
        canvas: "#F7F8F5",
      },
    },
  },
  plugins: [],
};

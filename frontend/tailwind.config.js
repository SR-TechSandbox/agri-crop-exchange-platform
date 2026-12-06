/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          900: "#4C1D95",
          700: "#6D28D9",
          600: "#7C3AED",
          300: "#C4B5FD",
          200: "#DDD6FE",
          100: "#EDE9FE",
          50: "#F5F3FF",
        },
        canvas: "#F8FAFC",
      },
    },
  },
  plugins: [],
};

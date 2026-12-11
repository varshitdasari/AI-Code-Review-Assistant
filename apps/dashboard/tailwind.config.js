/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#0b1020',
        panel: '#111a2e',
        elevated: '#17223a',
        line: '#26334d',
        muted: '#94a3b8',
        brand: '#8b7cff',
        mint: '#56d6b0',
      },
      boxShadow: {
        glow: '0 0 0 1px rgba(139,124,255,.15), 0 18px 50px rgba(0,0,0,.2)',
      },
    },
  },
  plugins: [],
};

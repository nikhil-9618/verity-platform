/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: {
          950: '#060A12',
          900: '#0A101D',
          850: '#0D1526',
          800: '#111B2F',
          700: '#1A2740',
          600: '#273753',
        },
        signal: {
          cyan: '#22D3EE',
          teal: '#2DD4BF',
          amber: '#FBBF24',
          rose: '#FB7185',
          lime: '#A3E635',
        },
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      boxShadow: {
        panel: '0 1px 0 0 rgba(255,255,255,0.03) inset, 0 18px 50px -30px rgba(0,0,0,0.9)',
        glow: '0 0 0 1px rgba(34,211,238,0.25), 0 0 28px -8px rgba(34,211,238,0.35)',
      },
      backgroundImage: {
        grid: 'linear-gradient(rgba(148,163,184,0.055) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.055) 1px, transparent 1px)',
      },
    },
  },
  plugins: [],
};

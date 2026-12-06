// Light / dark theme. CSS handles the page; charts (SVG attributes) need real hex values, so they read them here.
import { createContext, useContext, useEffect, useState } from 'react'

// Validated pairs (dataviz validator): baseline blue + scenario orange, stepped per surface.
export const CHART = {
  dark: {
    baseline: '#338ced', scenario: '#e76624', grid: '#263049', axis: '#465070', ink: '#e8ecf5', ink2: '#9aa4bf',
    good: '#0aac23', critical: '#dc3c3d', dangerFill: 'rgba(220,60,61,0.14)', surface: '#141b2d',
  },
  light: {
    baseline: '#257de0', scenario: '#f47230', grid: '#e7e7e7', axis: '#c2c2c2', ink: '#191919', ink2: '#666666',
    good: '#0aac23', critical: '#dc3c3d', dangerFill: 'rgba(220,60,61,0.08)', surface: '#ffffff',
  },
}

export const ThemeContext = createContext({ mode: 'dark', c: CHART.dark, toggle: () => {} })
export const useTheme = () => useContext(ThemeContext)

export function useThemeState() {
  const [mode, setMode] = useState(() => localStorage.getItem('theme') || 'dark')
  useEffect(() => {
    document.documentElement.dataset.theme = mode
    localStorage.setItem('theme', mode)
  }, [mode])
  return { mode, c: CHART[mode], toggle: () => setMode((m) => (m === 'dark' ? 'light' : 'dark')) }
}

// Animate a number from `from` to `to` (easeOutCubic). Respects reduced-motion.
export function useCountUp(to, from = to, ms = 900) {
  const [v, setV] = useState(from)
  useEffect(() => {
    if (to == null || from == null || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) { setV(to); return }
    let raf
    const t0 = performance.now()
    const step = (t) => {
      const k = Math.min(1, (t - t0) / ms)
      setV(from + (to - from) * (1 - (1 - k) ** 3))
      if (k < 1) raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [to, from, ms])
  return v
}

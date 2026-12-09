import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, it, expect } from 'vitest'

// Daily English Essay 디자인 맞추기 (docs/design/essay-match-criteria.md).
// 기준값: daily-english-diary/frontend (App.tsx, layout/Header.tsx, stats/*, calendar/StreakWidget.tsx).
const read = (p: string) => readFileSync(resolve(process.cwd(), p), 'utf8')
const css = read('src/index.css')
const tw = read('tailwind.config.js')
const html = read('index.html')
const header = read('src/components/Header.tsx')
const chartCard = read('src/components/stats/ChartCard.tsx')
const tiles = read('src/components/stats/StatTiles.tsx')
const overview = read('src/components/stats/StatsOverview.tsx')
const heatmap = read('src/components/stats/Heatmap.tsx')
const deckTable = read('src/components/stats/DeckTable.tsx')
const linkPanel = read('src/components/LinkManagerPanel.tsx')

const lightBlock = css.match(/:root\s*\{([\s\S]*?)\n\}/)?.[1] ?? ''
const darkBlock = css.match(/@media \(prefers-color-scheme: dark\)\s*\{\s*:root\s*\{([\s\S]*?)\}/)?.[1] ?? ''

describe('essay match: neutral palette (P0)', () => {
  it('light tokens are the warm paper palette', () => {
    expect(lightBlock).toContain('--apple-bg: 252 251 249;')
    expect(lightBlock).toContain('--apple-card: 255 255 255;')
    expect(lightBlock).toContain('--apple-subtle: 239 238 233;')
    expect(lightBlock).toContain('--apple-border: 231 229 228;')
    expect(lightBlock).toContain('--apple-text: 55 53 47;')
    expect(lightBlock).toContain('--apple-secondary: 120 113 108;')
  })

  it('dark tokens are the essay charcoal palette', () => {
    expect(darkBlock).toContain('--apple-bg: 25 25 25;')
    expect(darkBlock).toContain('--apple-card: 32 32 32;')
    expect(darkBlock).toContain('--apple-border: 46 46 46;')
    expect(darkBlock).toContain('--apple-text: 230 230 230;')
    expect(darkBlock).toContain('--viz-surface: #202020;')
  })

  it('cards have no drop shadow (essay renders none)', () => {
    expect(lightBlock).toContain('--apple-shadow-card: none;')
    expect(darkBlock).toContain('--apple-shadow-card: none;')
  })
})

describe('essay match: serif typography (P0)', () => {
  it('defines and loads Lora as the serif family', () => {
    expect(tw).toMatch(/serif:\s*\[\s*['"]Lora['"]/)
    expect(html).toContain('family=Lora')
  })

  it('brand, card titles and big numbers are serif', () => {
    expect(header).toMatch(/<h1 className="[^"]*font-serif/)
    const ui = read('src/lib/ui.ts')
    expect(ui).toMatch(/cardTitle\s*=\s*'[^']*font-serif/)
    for (const src of [chartCard, heatmap, deckTable, linkPanel]) expect(src).toContain('cardTitle')
    expect(tiles).toContain('font-serif')
    expect(linkPanel).toMatch(/font-extrabold font-serif/)
  })
})

describe('essay match: card shell and controls (P1)', () => {
  it('cards are 16px radius with essay padding and a title divider', () => {
    expect(tw).toMatch(/'apple':\s*'16px'/)
    expect(existsSync(resolve(process.cwd(), 'src/lib/ui.ts'))).toBe(true)
    const ui = read('src/lib/ui.ts')
    expect(ui).toMatch(/cardShell\s*=\s*'[^']*p-6/)
    expect(ui).toMatch(/cardHeader\s*=\s*'[^']*border-b/)
    for (const src of [chartCard, heatmap, deckTable, linkPanel]) expect(src).toContain('cardShell')
  })

  it('stat tiles carry an accent colour and icon chip', () => {
    expect(tiles).toMatch(/accent/)
    expect(tiles).toMatch(/lucide-react/)
  })

  it('segmented controls use the essay track (filled, rounded-xl for in-content)', () => {
    expect(chartCard).not.toContain("'bg-apple-subtleHover text-apple-text'")
    expect(chartCard).toContain('segTrack')
    expect(header).not.toContain('bg-apple-borderStrong text-apple-text')
    expect(linkPanel).toContain('segTrack')
  })

  it('header status and actions are pills', () => {
    expect(header).toContain('rounded-full border border-blue-200 bg-blue-50')
    expect(header).not.toContain('rounded-apple-sm border border-apple-border bg-apple-subtle px-3 py-1.5')
    expect(header).toContain('bg-apple-bg/95')
  })

  it('vertical rhythm matches essay (24px) and no invalid spacing classes', () => {
    expect(overview).toContain('space-y-6')
    expect(overview).toContain('gap-6')
    expect(linkPanel).not.toContain('space-y-4.5')
  })
})

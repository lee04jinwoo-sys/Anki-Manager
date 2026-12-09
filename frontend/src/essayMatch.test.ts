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

  it('stat tiles carry an accent colour (icon chip removed by user request 2026-12-09)', () => {
    expect(tiles).toMatch(/accent/)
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
    expect(header).toContain('bg-[#faf9f6]/95') // refined in round 2 to the exact essay header tint
  })

  it('vertical rhythm matches essay (24px) and no invalid spacing classes', () => {
    expect(overview).toContain('space-y-6')
    expect(overview).toContain('gap-6')
    expect(linkPanel).not.toContain('space-y-4.5')
  })
})

describe('essay match: round 2 (heading ink, header, inputs, mono, chart grid)', () => {
  const ui = read('src/lib/ui.ts')
  const forecast = read('src/components/stats/ForecastChart.tsx')
  const retention = read('src/components/stats/RetentionChart.tsx')
  const growth = read('src/components/stats/DeckGrowthChart.tsx')

  it('headings and big numbers use the essay heading ink (stone-900 / #f0f0f0)', () => {
    expect(lightBlock).toContain('--apple-heading: 28 25 23;')
    expect(darkBlock).toContain('--apple-heading: 240 240 240;')
    expect(tw).toContain("heading: 'rgb(var(--apple-heading) / <alpha-value>)'")
    expect(ui).toMatch(/cardTitle\s*=\s*'[^']*text-apple-heading/)
    expect(tiles).toContain('text-apple-heading')
  })

  it('header is 56px with essay header tint', () => {
    expect(header).toContain('h-14')
    expect(header).toContain('bg-[#faf9f6]/95')
    expect(header).toContain('dark:bg-[#1c1c1c]/95')
    expect(header).not.toMatch(/<header className="[^"]*py-3/)
  })

  it('in-content segment track uses essay stone-100 / #252525', () => {
    expect(ui).toMatch(/segTrack\s*=\s*'[^']*bg-stone-100[^']*dark:bg-\[#252525\]/)
  })

  it('table numbers are sans tabular, not mono', () => {
    expect(deckTable).not.toContain('font-mono')
    expect(heatmap).not.toContain('font-mono')
    expect(linkPanel).not.toMatch(/text-right font-mono/)
  })

  it('inputs sit on the card surface like essay inputs', () => {
    expect(linkPanel).not.toContain('bg-apple-bg border border-apple-border focus:border-apple-blue')
    expect(linkPanel).not.toContain('border-apple-border bg-apple-bg px-2 py-1')
  })

  it('chart grid is dashed and axis text 11px', () => {
    for (const src of [forecast, retention, growth]) {
      expect(src).toMatch(/strokeDasharray=(\{[^}]*)?["']3 3["']/)
      expect(src).not.toContain('fontSize={10}')
    }
  })
})

describe('essay match: round 3 (one secondary button style, softer borders)', () => {
  const ui = read('src/lib/ui.ts')

  it('in-card secondary buttons share one outline style like essay calendar "today"', () => {
    expect(ui).toMatch(/ghostButton\s*=\s*'[^']*rounded-lg border border-apple-border[^']*font-semibold/)
    for (const src of [chartCard, heatmap]) expect(src).toContain('ghostButton')
    expect((linkPanel.match(/className=\{ghostButton\}/g) ?? []).length).toBeGreaterThanOrEqual(3)
    expect(linkPanel).not.toContain('rounded-full border border-apple-border bg-apple-card')
    expect(linkPanel).not.toContain('bg-apple-subtle hover:bg-apple-subtleHover rounded-apple-sm')
  })

  it('card border and title divider are softer like essay stone-200/80 and stone-100', () => {
    expect(ui).toMatch(/cardShell\s*=\s*'[^']*border-apple-border\/80/)
    expect(ui).toMatch(/cardHeader\s*=\s*'[^']*border-apple-border\/40/)
  })

  it('word table filter tabs use the shared segButton', () => {
    expect((linkPanel.match(/segButton\(filterMode === /g) ?? []).length).toBe(5)
  })

  it('header refresh icon is 16px in essay icon ink', () => {
    expect(header).toContain('h-4 w-4 ${isLoading')
    expect(header).toContain('text-stone-700 dark:text-stone-300')
  })

  it('leech action select has a custom chevron instead of the OS arrow', () => {
    expect(linkPanel).toContain('appearance-none')
    expect(linkPanel).toContain('ChevronDown')
  })
})

describe('no emoji in the header (user request 2026-12-09)', () => {
  it('logo and language tabs are plain text', () => {
    expect(header).not.toMatch(/\p{Extended_Pictographic}|\p{Regional_Indicator}/u)
  })
})

describe('no emoji in job notifications (user request 2026-12-09)', () => {
  it('JobDrawer strips a leading emoji from older server messages', async () => {
    const { stripLeadingEmoji } = await import('./lib/text')
    expect(stripLeadingEmoji('✅ 노트 정리가 완료되었습니다.')).toBe('노트 정리가 완료되었습니다.')
    expect(stripLeadingEmoji('⏹ [x] 작업이 취소되었습니다.')).toBe('[x] 작업이 취소되었습니다.')
    expect(stripLeadingEmoji('⚠️ 승격 실패')).toBe('승격 실패')
    expect(stripLeadingEmoji('[x] 작업 시작...')).toBe('[x] 작업 시작...')
    const drawer = read('src/components/JobDrawer.tsx')
    expect(drawer).toContain('stripLeadingEmoji(job.current_step)')
    expect(drawer).toContain('stripLeadingEmoji(log.message)')
  })
})

describe('no decorative icons (user request 2026-12-09)', () => {
  it('stat tiles have no icon chip', () => {
    expect(tiles).not.toMatch(/lucide-react|chip|icon/)
  })

  it('card titles are text only', () => {
    expect(chartCard).not.toMatch(/icon/)
    for (const f of ['ForecastChart', 'RetentionChart', 'DeckGrowthChart', 'Heatmap', 'DeckTable']) {
      const src = read(`src/components/stats/${f}.tsx`)
      expect(src, f).not.toMatch(/icon=\{|<(CalendarDays|Layers|CalendarClock|Target|BarChart3|TrendingUp)\b/)
    }
    expect(linkPanel).not.toMatch(/<Link2\b/)
  })
})

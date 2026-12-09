import { describe, expect, it } from 'vitest'
import { dailyDeltaSeries, forecastSeries, growthSeries } from './chartRange'

const days = Array.from({ length: 180 }, (_, i) => {
  const d = new Date(2026, 9, 10 + i)
  const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  return { date: iso, due: i + 1 }
})

describe('forecastSeries', () => {
  it('1개월 = 30 daily bars', () => {
    const s = forecastSeries(days, '1m')
    expect(s.length).toBe(30)
    expect(s[0]).toEqual({ start: '2026-10-10', end: '2026-10-10', due: 1 })
  })

  it('3개월 = 7-day sums for 91 days (13 bars)', () => {
    const s = forecastSeries(days, '3m')
    expect(s.length).toBe(13)
    expect(s[0]).toEqual({ start: '2026-10-10', end: '2026-10-16', due: 1 + 2 + 3 + 4 + 5 + 6 + 7 })
  })

  it('6개월 = all 180 days in weeks (last bar may be shorter)', () => {
    const s = forecastSeries(days, '6m')
    expect(s.length).toBe(26)
    expect(s.reduce((a, b) => a + b.due, 0)).toBe((180 * 181) / 2)
    expect(s[25]!.end).toBe(days[179]!.date)
  })
})

const months = Array.from({ length: 36 }, (_, i) => {
  const y = 2024 + Math.floor(i / 12)
  const m = (i % 12) + 1
  return {
    month: `${y}-${String(m).padStart(2, '0')}`,
    vocabulary: (i + 1) * 100,
    sentence: (i + 1) * 50,
    vocabulary_added: 100,
    sentence_added: 50,
  }
})

describe('growthSeries', () => {
  it('1y returns last 12 months', () => {
    const s = growthSeries(months, '1y')
    expect(s.length).toBe(12)
    expect(s[0]!.month).toBe('2026-01')
    expect(s[11]!.month).toBe('2026-12')
  })

  it('2y returns last 24 months', () => {
    const s = growthSeries(months, '2y')
    expect(s.length).toBe(24)
    expect(s[0]!.month).toBe('2025-01')
  })

  it('all returns full history', () => {
    const s = growthSeries(months, 'all')
    expect(s.length).toBe(36)
    expect(s[0]!.month).toBe('2024-01')
  })
})

const dailyDeltas = Array.from({ length: 180 }, (_, i) => ({
  date: `2026-01-${String((i % 28) + 1).padStart(2, '0')}`,
  vocabulary_delta: i % 3 === 0 ? -2 : 5,
  sentence_delta: 3,
  source: 'created' as const,
}))

describe('dailyDeltaSeries', () => {
  it('1m returns last 30 days, 3m returns last 90 days, 6m returns all 180 days', () => {
    expect(dailyDeltaSeries(dailyDeltas, '1m')).toHaveLength(30)
    expect(dailyDeltaSeries(dailyDeltas, '3m')).toHaveLength(90)
    expect(dailyDeltaSeries(dailyDeltas, '6m')).toHaveLength(180)
  })
})

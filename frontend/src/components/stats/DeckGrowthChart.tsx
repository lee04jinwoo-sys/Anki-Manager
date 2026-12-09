import React, { useState } from 'react'
import type { DeckGrowthPoint } from '../../types/stats'
import { ChartCard, LegendSwatch, RangeToggle, SimpleTable } from './ChartCard'
import { GROWTH_RANGES, growthSeries, type GrowthRange } from '../../lib/chartRange'
import { useTooltip } from './Tooltip'
import { useWidth } from './useWidth'

const H = 190
const PAD = { top: 14, right: 56, bottom: 24, left: 46 }

const shortMonth = (ym: string) => {
  const [y, m] = ym.split('-')
  return `${y!.slice(2)}.${m}`
}

const fullMonth = (ym: string) => {
  const [y, m] = ym.split('-').map(Number)
  return `${y}년 ${m}월`
}

const formatCount = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n % 1000 === 0 ? 0 : 1)}k` : String(n))

const SERIES = [
  { key: 'vocabulary' as const, addedKey: 'vocabulary_added' as const, label: 'Vocabulary', color: 'var(--viz-series-1)' },
  { key: 'sentence' as const, addedKey: 'sentence_added' as const, label: 'Sentence', color: 'var(--viz-series-2)' },
]

export const DeckGrowthChart: React.FC<{
  points: DeckGrowthPoint[]
  language?: 'en' | 'zh'
}> = ({ points: allPoints, language = 'en' }) => {
  const [range, setRange] = useState<GrowthRange>('all')
  const points = growthSeries(allPoints, range)
  const { ref, width } = useWidth<HTMLDivElement>()
  const { node: tip, show, hide } = useTooltip()
  const [hover, setHover] = useState<number | null>(null)
  const langLabel = language === 'zh' ? '중국어 덱' : '영어 덱'

  if (points.length === 0) {
    return null
  }

  const maxVal = Math.max(10, ...points.flatMap((p) => [p.vocabulary, p.sentence]))
  const step = maxVal >= 10000 ? 5000 : maxVal >= 2000 ? 1000 : maxVal >= 500 ? 250 : 100
  const hi = Math.ceil(maxVal / step) * step
  const ticks = [0, Math.round(hi / 2), hi]

  const innerW = Math.max(1, width - PAD.left - PAD.right)
  const innerH = H - PAD.top - PAD.bottom
  const x = (i: number) => PAD.left + (points.length === 1 ? innerW / 2 : (innerW * i) / (points.length - 1))
  const y = (v: number) => PAD.top + innerH - (v / hi) * innerH

  const linePath = (key: 'vocabulary' | 'sentence') =>
    points.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i)},${y(p[key])}`).join(' ')

  const last = points[points.length - 1]
  const endLabels = (() => {
    if (!last) return []
    const items = SERIES.map((s) => ({
      key: s.key,
      color: s.color,
      text: last[s.key].toLocaleString(),
      y: y(last[s.key]),
    })).sort((a, b) => a.y - b.y)
    for (let i = 1; i < items.length; i++) {
      if (items[i]!.y - items[i - 1]!.y < 13) items[i]!.y = items[i - 1]!.y + 13
    }
    return items
  })()

  const labelStep = Math.max(1, Math.ceil(points.length / 7))

  return (
    <ChartCard
      title="덱 크기 변화 추이"
      subtitle={`${langLabel} · 월별 누적 카드 수 (${shortMonth(points[0]!.month)}~${shortMonth(last!.month)} · 현재 덱 카드 생성일 기준)`}
      controls={<RangeToggle value={range} options={GROWTH_RANGES} onChange={setRange} />}
      legend={SERIES.map((s) => (
        <LegendSwatch key={s.key} color={s.color} label={s.label} line />
      ))}
      table={
        <SimpleTable
          head={['월', 'Vocabulary (누적)', 'Vocab 증가', 'Sentence (누적)', 'Sentence 증가']}
          rows={[...points]
            .reverse()
            .map((p) => [
              p.month,
              p.vocabulary.toLocaleString(),
              p.vocabulary_added > 0 ? `+${p.vocabulary_added.toLocaleString()}` : '0',
              p.sentence.toLocaleString(),
              p.sentence_added > 0 ? `+${p.sentence_added.toLocaleString()}` : '0',
            ])}
        />
      }
    >
      <div ref={ref} className="w-full">
        <svg width={width} height={H} role="img" aria-label="Vocabulary와 Sentence 덱 크기 변화 추이">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--viz-grid)" strokeWidth={1} />
              <text x={PAD.left - 8} y={y(t) + 3} textAnchor="end" fontSize={10} className="fill-apple-secondary">
                {formatCount(t)}
              </text>
            </g>
          ))}
          {hover !== null && (
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + innerH} stroke="var(--viz-neutral)" strokeWidth={1} />
          )}
          {SERIES.map((s) => (
            <g key={s.key}>
              <path
                d={linePath(s.key)}
                fill="none"
                stroke={s.color}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              {hover !== null && (
                <circle
                  cx={x(hover)}
                  cy={y(points[hover]![s.key])}
                  r={4}
                  fill={s.color}
                  stroke="var(--viz-surface)"
                  strokeWidth={2}
                />
              )}
            </g>
          ))}
          {endLabels.map((l) => (
            <text key={l.key} x={x(points.length - 1) + 6} y={l.y + 3} fontSize={10} className="fill-apple-text font-mono">
              {l.text}
            </text>
          ))}
          {points.map((p, i) => (
            <g key={p.month}>
              {((points.length - 1 - i) % labelStep === 0 || i === 0) && (
                <text x={x(i)} y={H - 6} textAnchor="middle" fontSize={10} className="fill-apple-secondary">
                  {shortMonth(p.month)}
                </text>
              )}
              <rect
                x={x(i) - innerW / Math.max(1, points.length - 1) / 2}
                y={PAD.top}
                width={innerW / Math.max(1, points.length - 1)}
                height={innerH}
                fill="transparent"
                onMouseMove={(e) => {
                  setHover(i)
                  show(
                    e,
                    <>
                      <div className="font-semibold">{fullMonth(p.month)}</div>
                      <div>
                        Vocabulary {p.vocabulary.toLocaleString()}장{' '}
                        <span className="text-apple-secondary">(+{p.vocabulary_added.toLocaleString()})</span>
                      </div>
                      <div>
                        Sentence {p.sentence.toLocaleString()}장{' '}
                        <span className="text-apple-secondary">(+{p.sentence_added.toLocaleString()})</span>
                      </div>
                    </>,
                  )
                }}
                onMouseLeave={() => {
                  setHover(null)
                  hide()
                }}
              />
            </g>
          ))}
        </svg>
      </div>
      {tip}
    </ChartCard>
  )
}

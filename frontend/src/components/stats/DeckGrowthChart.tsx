import React, { useState } from 'react'
import type { DeckGrowthDailyPoint, DeckGrowthPoint } from '../../types/stats'
import { ChartCard, LegendSwatch, RangeToggle, SimpleTable } from './ChartCard'
import {
  DAILY_DELTA_RANGES,
  GROWTH_RANGES,
  dailyDeltaSeries,
  growthSeries,
  type DailyDeltaRange,
  type GrowthRange,
} from '../../lib/chartRange'
import { useTooltip } from './Tooltip'
import { BarChart3, TrendingUp } from 'lucide-react'
import { useWidth } from './useWidth'

const H = 190
const PAD = { top: 14, right: 56, bottom: 24, left: 46 }
const BAR_PAD = { top: 14, right: 16, bottom: 24, left: 40 }

type ChartMode = 'cumulative' | 'daily'

const MODE_OPTIONS: { value: ChartMode; label: string }[] = [
  { value: 'cumulative', label: '누적 추이' },
  { value: 'daily', label: '일별 변화' },
]

const shortMonth = (ym: string) => {
  const [y, m] = ym.split('-')
  return `${y!.slice(2)}.${m}`
}

const fullMonth = (ym: string) => {
  const [y, m] = ym.split('-').map(Number)
  return `${y}년 ${m}월`
}

const shortDay = (iso: string) => {
  const [, m, d] = iso.split('-').map(Number)
  return `${m}/${d}`
}

const signed = (n: number) => (n > 0 ? `+${n.toLocaleString()}` : n.toLocaleString())

const formatCount = (n: number) => (Math.abs(n) >= 1000 ? `${(n / 1000).toFixed(n % 1000 === 0 ? 0 : 1)}k` : String(n))

const SERIES = [
  { key: 'vocabulary' as const, deltaKey: 'vocabulary_delta' as const, label: 'Vocabulary', color: 'var(--viz-series-1)' },
  { key: 'sentence' as const, deltaKey: 'sentence_delta' as const, label: 'Sentence', color: 'var(--viz-series-2)' },
]

export const DeckGrowthChart: React.FC<{
  points: DeckGrowthPoint[]
  daily?: DeckGrowthDailyPoint[]
  language?: 'en' | 'zh'
}> = ({ points: allPoints, daily: allDaily = [], language = 'en' }) => {
  const [mode, setMode] = useState<ChartMode>('cumulative')
  const [range, setRange] = useState<GrowthRange>('all')
  const [dailyRange, setDailyRange] = useState<DailyDeltaRange>('1m')
  const points = growthSeries(allPoints, range)
  const daily = dailyDeltaSeries(allDaily, dailyRange)
  const { ref, width } = useWidth<HTMLDivElement>()
  const { node: tip, show, hide } = useTooltip()
  const [hover, setHover] = useState<number | null>(null)
  const langLabel = language === 'zh' ? '중국어 덱' : '영어 덱'

  if (points.length === 0 && daily.length === 0) {
    return null
  }

  const effectiveMode: ChartMode = mode === 'cumulative' && points.length === 0 ? 'daily' : mode

  const controls = (
    <div className="flex flex-wrap items-center gap-1.5">
      <RangeToggle
        value={effectiveMode}
        options={MODE_OPTIONS}
        onChange={(next) => {
          setHover(null)
          hide()
          setMode(next)
        }}
      />
      {effectiveMode === 'cumulative' ? (
        <RangeToggle value={range} options={GROWTH_RANGES} onChange={setRange} />
      ) : (
        <RangeToggle value={dailyRange} options={DAILY_DELTA_RANGES} onChange={setDailyRange} />
      )}
    </div>
  )

  if (effectiveMode === 'daily') {
    const innerW = Math.max(1, width - BAR_PAD.left - BAR_PAD.right)
    const innerH = H - BAR_PAD.top - BAR_PAD.bottom
    const maxPos = Math.max(1, ...daily.flatMap((d) => [d.vocabulary_delta, d.sentence_delta, 0]))
    const minNeg = Math.min(0, ...daily.flatMap((d) => [d.vocabulary_delta, d.sentence_delta, 0]))
    const step = Math.max(maxPos, Math.abs(minNeg)) >= 100 ? 50 : Math.max(maxPos, Math.abs(minNeg)) >= 20 ? 10 : 5
    const hi = Math.ceil(maxPos / step) * step
    const lo = minNeg < 0 ? -Math.ceil(Math.abs(minNeg) / step) * step : 0
    const span = Math.max(1, hi - lo)
    const y = (v: number) => BAR_PAD.top + ((hi - v) / span) * innerH
    const zeroY = y(0)
    const ticks = lo < 0 ? [lo, 0, hi] : [0, Math.round(hi / 2), hi]

    const slotW = innerW / Math.max(1, daily.length)
    const pairGap = daily.length <= 45 ? 1 : 0
    const groupPad = Math.max(1, slotW * 0.16)
    const barW = Math.max(1, (slotW - groupPad - pairGap) / 2)
    const labelStep = Math.max(1, Math.ceil(daily.length / 7))
    const hasSnapshot = daily.some((d) => d.source === 'snapshot')

    return (
      <ChartCard
        title="일별 덱 순 변화"
        icon={<BarChart3 className="h-5 w-5 text-indigo-500 dark:text-indigo-400" />}
        subtitle={`${langLabel} · 최근 ${daily.length}일 일별 증감 (${hasSnapshot ? '스냅샷 기록일은 삭제 포함 순변화, 이전은 카드 생성 기준' : '카드 생성일 기준 · 오늘부터 스냅샷 누적 후 삭제 반영'})`}
        controls={controls}
        legend={SERIES.map((s) => (
          <LegendSwatch key={s.key} color={s.color} label={s.label} />
        ))}
        table={
          <SimpleTable
            head={['날짜', 'Vocabulary', 'Sentence', '합계', '기준']}
            rows={[...daily]
              .reverse()
              .map((d) => [
                d.date,
                signed(d.vocabulary_delta),
                signed(d.sentence_delta),
                signed(d.vocabulary_delta + d.sentence_delta),
                d.source === 'snapshot' ? '순변화' : '생성',
              ])}
          />
        }
      >
        <div ref={ref} className="w-full">
          <svg width={width} height={H} role="img" aria-label="일별 Vocabulary와 Sentence 덱 순 변화 막대 그래프">
            {ticks.map((t) => (
              <g key={t}>
                <line
                  x1={BAR_PAD.left}
                  x2={width - BAR_PAD.right}
                  y1={y(t)}
                  y2={y(t)}
                  stroke={t === 0 ? 'var(--viz-neutral)' : 'var(--viz-grid)'}
                  strokeDasharray={t === 0 ? undefined : '3 3'}
                  strokeWidth={1}
                />
                <text x={BAR_PAD.left - 8} y={y(t) + 3} textAnchor="end" fontSize={11} className="fill-apple-secondary">
                  {t > 0 ? `+${formatCount(t)}` : formatCount(t)}
                </text>
              </g>
            ))}
            {daily.map((d, i) => {
              const gx = BAR_PAD.left + i * slotW + groupPad / 2
              const active = hover === i
              return (
                <g key={d.date}>
                  {active && (
                    <rect
                      x={BAR_PAD.left + i * slotW}
                      y={BAR_PAD.top}
                      width={slotW}
                      height={innerH}
                      fill="var(--viz-grid)"
                      opacity={0.45}
                    />
                  )}
                  {SERIES.map((s, si) => {
                    const v = d[s.deltaKey]
                    if (v === 0) return null
                    const top = v > 0 ? y(v) : zeroY
                    const h = Math.max(1.5, Math.abs(y(v) - zeroY))
                    return (
                      <rect
                        key={s.key}
                        x={gx + si * (barW + pairGap)}
                        y={top}
                        width={barW}
                        height={h}
                        rx={barW >= 3 ? 1 : 0}
                        fill={s.color}
                        opacity={hover === null || active ? 0.92 : 0.45}
                      />
                    )
                  })}
                  {((daily.length - 1 - i) % labelStep === 0 || i === 0) && (
                    <text x={BAR_PAD.left + (i + 0.5) * slotW} y={H - 6} textAnchor="middle" fontSize={11} className="fill-apple-secondary">
                      {shortDay(d.date)}
                    </text>
                  )}
                  <rect
                    x={BAR_PAD.left + i * slotW}
                    y={BAR_PAD.top}
                    width={slotW}
                    height={innerH}
                    fill="transparent"
                    onMouseMove={(e) => {
                      setHover(i)
                      const total = d.vocabulary_delta + d.sentence_delta
                      show(
                        e,
                        <>
                          <div className="font-semibold">
                            {d.date}{' '}
                            <span className="font-normal text-apple-secondary">
                              ({d.source === 'snapshot' ? '스냅샷 순변화' : '생성 기준'})
                            </span>
                          </div>
                          <div>Vocabulary {signed(d.vocabulary_delta)}장</div>
                          <div>Sentence {signed(d.sentence_delta)}장</div>
                          <div className="border-t border-apple-border pt-0.5 text-apple-secondary">
                            합계 {signed(total)}장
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
              )
            })}
          </svg>
        </div>
        {tip}
      </ChartCard>
    )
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
      icon={<TrendingUp className="h-5 w-5 text-indigo-500 dark:text-indigo-400" />}
      subtitle={`${langLabel} · 월별 누적 카드 수 (${shortMonth(points[0]!.month)}~${shortMonth(last!.month)} · 현재 덱 카드 생성일 기준)`}
      controls={controls}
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
              <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--viz-grid)" strokeWidth={1} strokeDasharray="3 3" />
              <text x={PAD.left - 8} y={y(t) + 3} textAnchor="end" fontSize={11} className="fill-apple-secondary">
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
              {hover !== null && hover < points.length && (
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
            <text key={l.key} x={x(points.length - 1) + 6} y={l.y + 3} fontSize={11} className="fill-apple-text tabular-nums">
              {l.text}
            </text>
          ))}
          {points.map((p, i) => (
            <g key={p.month}>
              {((points.length - 1 - i) % labelStep === 0 || i === 0) && (
                <text x={x(i)} y={H - 6} textAnchor="middle" fontSize={11} className="fill-apple-secondary">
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

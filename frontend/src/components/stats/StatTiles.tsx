import React from 'react'
import { CalendarCheck, Clock, Flame, Target } from 'lucide-react'
import type { StatsOverview } from '../../types/stats'
import { statLabels } from '../../lib/statLabels'

const fmt = (n: number) => n.toLocaleString()

/** Essay StreakWidget colours: tinted border, coloured label, icon chip. Full strings so Tailwind keeps them. */
export const TILE_ACCENTS = {
  blue: {
    border: 'border-blue-200/70 dark:border-blue-900/40',
    label: 'text-blue-800 dark:text-blue-300',
    chip: 'bg-blue-50 text-blue-600 dark:bg-blue-950/60 dark:text-blue-400',
  },
  indigo: {
    border: 'border-indigo-200/70 dark:border-indigo-900/40',
    label: 'text-indigo-800 dark:text-indigo-300',
    chip: 'bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400',
  },
  emerald: {
    border: 'border-emerald-200/70 dark:border-emerald-900/40',
    label: 'text-emerald-800 dark:text-emerald-300',
    chip: 'bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400',
  },
  amber: {
    border: 'border-amber-200/70 dark:border-amber-900/40',
    label: 'text-amber-800 dark:text-amber-300',
    chip: 'bg-amber-50 text-amber-600 dark:bg-amber-950/60 dark:text-amber-400',
  },
  rose: {
    border: 'border-rose-200/70 dark:border-rose-900/40',
    label: 'text-rose-800 dark:text-rose-300',
    chip: 'bg-rose-50 text-rose-600 dark:bg-rose-950/60 dark:text-rose-400',
  },
} as const
export type TileAccent = keyof typeof TILE_ACCENTS

const Tile: React.FC<{
  label: string
  value: React.ReactNode
  sub: React.ReactNode
  accent: TileAccent
  icon: React.ReactNode
}> = ({ label, value, sub, accent, icon }) => {
  const a = TILE_ACCENTS[accent]
  return (
    <div className={`rounded-apple border bg-apple-card p-4 ${a.border}`}>
      <div className="flex items-start justify-between gap-2">
        <div className={`text-xs font-semibold ${a.label}`}>{label}</div>
        <div className={`rounded-lg p-1.5 ${a.chip}`}>{icon}</div>
      </div>
      <div className="mt-2 font-serif text-2xl font-extrabold tracking-tight text-apple-heading">{value}</div>
      <div className="mt-1 text-[11px] text-apple-secondary">{sub}</div>
    </div>
  )
}

export const StatTiles: React.FC<{ data: StatsOverview }> = ({ data }) => {
  const { today, habit, retention_30d: ret, desired_retention: target } = data
  const rate = ret.all.rate
  const gap = rate !== null && target !== null ? rate - target : null
  const labels = statLabels(data.lang)

  return (
    <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
      <Tile
        label={labels.todayReviews}
        accent="blue"
        icon={<CalendarCheck className="h-4 w-4" />}
        value={
          <>
            {fmt(today.reviews)}
            <span className="ml-1 font-sans text-xs font-normal text-apple-secondary">장 · {Math.round(today.minutes)}분</span>
          </>
        }
        sub={`30일 평균 ${fmt(Math.round(habit.avg_reviews_30d))}장 · ${Math.round(habit.avg_minutes_30d)}분`}
      />
      <Tile
        label={labels.dueRemaining}
        accent="indigo"
        icon={<Clock className="h-4 w-4" />}
        value={
          <>
            {fmt(today.due_remaining)}
            <span className="ml-1 font-sans text-xs font-normal text-apple-secondary">장</span>
          </>
        }
        sub={`내일 ${fmt(today.due_tomorrow)}장 · 신규 대기 ${fmt(today.new_available)}장`}
      />
      <Tile
        label={labels.retention30d}
        accent="emerald"
        icon={<Target className="h-4 w-4" />}
        value={rate === null ? '–' : `${rate.toFixed(1)}%`}
        sub={
          <>
            {gap !== null && (
              <span className={gap < 0 ? 'text-apple-orange' : ''}>
                {gap < 0 ? '▼' : '▲'} 목표 {target}%보다 {Math.abs(gap).toFixed(1)}%p {gap < 0 ? '낮음' : '높음'}
                {' · '}
              </span>
            )}
            성숙 {ret.mature.rate ?? '–'}% · 새싹 {ret.young.rate ?? '–'}%
          </>
        }
      />
      <Tile
        label={labels.streak}
        accent="amber"
        icon={<Flame className="h-4 w-4" />}
        value={
          <>
            {habit.current}
            <span className="ml-1 font-sans text-xs font-normal text-apple-secondary">일</span>
          </>
        }
        sub={`최장 ${habit.longest}일 · 최근 1년 중 ${habit.days_studied_365}일 공부`}
      />
    </div>
  )
}

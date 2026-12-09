import React from 'react'
import { Palette, RefreshCw, Wrench } from 'lucide-react'
import type { DashboardResponse } from '../types/dashboard'

interface HeaderProps {
  data: DashboardResponse | null
  isLoading: boolean
  activeLanguage: 'en' | 'zh'
  onLanguageChange: (lang: 'en' | 'zh') => void
  onRefresh: () => void
  onOpenMaintenance: () => void
  onOpenDesign: () => void
}

const ActionButton: React.FC<{
  icon: React.ReactNode
  label: string
  badge?: number
  onClick: () => void
  disabled?: boolean
  title?: string
}> = ({ icon, label, badge, onClick, disabled, title }) => (
  <button
    type="button"
    onClick={onClick}
    disabled={disabled}
    title={title}
    className="inline-flex items-center gap-1.5 rounded-full border border-apple-border bg-apple-card px-2.5 py-1 text-xs font-semibold text-apple-text transition-colors hover:border-apple-borderStrong hover:bg-apple-subtle disabled:opacity-40"
  >
    {icon}
    <span>{label}</span>
    {badge !== undefined && badge > 0 && (
      <span className="rounded-full bg-apple-blue px-1.5 text-[10px] font-semibold leading-4 text-white">{badge}</span>
    )}
  </button>
)

export const Header: React.FC<HeaderProps> = ({
  data,
  isLoading,
  activeLanguage,
  onLanguageChange,
  onRefresh,
  onOpenMaintenance,
  onOpenDesign,
}) => {
  const isConnected = data?.connected ?? false
  const needs = data?.maintenance?.total_needs_count ?? 0

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center border-b border-[#e9e8e4] bg-[#faf9f6]/95 px-6 backdrop-blur dark:border-[#2f2f2f] dark:bg-[#1c1c1c]/95">
      <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <span aria-hidden="true" className="text-xl">🗂️</span>
            <h1 className="font-serif text-lg font-semibold tracking-tight text-apple-text">Anki Manager</h1>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${
              isConnected
                ? 'rounded-full border border-blue-200 bg-blue-50 text-blue-800 dark:border-blue-800 dark:bg-blue-950/40 dark:text-blue-300'
                : 'border-red-200 bg-red-50 text-red-800 dark:border-red-800 dark:bg-red-950/40 dark:text-red-300'
            }`}
          >
            <span className={`inline-block h-2 w-2 rounded-full ${isConnected ? 'bg-blue-500' : 'animate-pulse bg-red-500'}`} />
            {isConnected ? 'Anki 연결됨' : 'Anki 연결 끊김'}
          </span>

          {/* Apple-style Language Segmented Switch */}
          <div className="ml-2 inline-flex items-center rounded-lg bg-apple-subtle p-0.5 text-xs font-medium">
            <button
              type="button"
              onClick={() => onLanguageChange('en')}
              className={`px-3 py-1.5 rounded-md transition-all ${
                activeLanguage === 'en'
                  ? 'bg-white text-apple-text font-semibold dark:bg-apple-borderStrong'
                  : 'text-apple-secondary hover:text-apple-text'
              }`}
            >
              🇺🇸 English
            </button>
            <button
              type="button"
              onClick={() => onLanguageChange('zh')}
              className={`px-3 py-1.5 rounded-md transition-all ${
                activeLanguage === 'zh'
                  ? 'bg-white text-apple-text font-semibold dark:bg-apple-borderStrong'
                  : 'text-apple-secondary hover:text-apple-text'
              }`}
            >
              🇨🇳 中文
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ActionButton
            icon={<Wrench className="h-3.5 w-3.5 text-apple-secondary" />}
            label="노트 정리"
            badge={needs}
            onClick={onOpenMaintenance}
            disabled={!isConnected}
            title={needs > 0 ? `오디오·뜻 누락 ${needs}개` : '빈 필드·오디오·덱 이동·중복 정리'}
          />
          <ActionButton
            icon={<Palette className="h-3.5 w-3.5 text-apple-secondary" />}
            label="디자인"
            onClick={onOpenDesign}
            disabled={!isConnected}
            title="카드 템플릿·CSS 백업/복원"
          />
          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            title="새로고침"
            className="rounded-lg border border-apple-borderStrong bg-apple-subtle p-1.5 text-stone-700 dark:text-stone-300 hover:bg-apple-subtleHover disabled:opacity-40"
          >
            <RefreshCw className={`h-4 w-4 ${isLoading ? 'animate-spin text-apple-blue' : ''}`} />
          </button>
        </div>
      </div>
    </header>
  )
}

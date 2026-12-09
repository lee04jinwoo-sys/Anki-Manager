// Shared class strings for the Daily English Essay look (docs/design/essay-match-criteria.md).

/** Top-level card: essay `rounded-2xl p-6` with a 1px border and no shadow. */
export const cardShell = 'rounded-apple border border-apple-border/80 bg-apple-card p-6'

/** Card title row: essay `pb-3 border-b` divider. */
export const cardHeader = 'mb-4 flex items-start justify-between gap-2 border-b border-apple-border/40 pb-3 dark:border-apple-border/70'

/** Card title: 16px bold sans (user prefers gothic over essay's Lora). */
export const cardTitle = 'flex items-center gap-2 text-base font-bold text-apple-heading'

/** In-content segmented track (essay CompareTabs / stats range). */
export const segTrack = 'inline-flex items-center gap-1 rounded-xl border border-stone-200/60 bg-stone-100 p-1 text-xs font-medium dark:border-[#333333] dark:bg-[#252525]'

export const segButton = (active: boolean) =>
  `rounded-lg px-3 py-1 transition-colors ${
    active ? 'bg-white text-apple-heading font-semibold dark:bg-[#333333]' : 'text-apple-secondary hover:text-apple-text'
  }`

/** In-card secondary action: essay calendar "오늘" button (outline, rounded-lg, 12px semibold). */
export const ghostButton =
  'inline-flex items-center gap-1.5 rounded-lg border border-apple-border px-2.5 py-1 text-xs font-semibold text-apple-secondary transition-colors hover:bg-apple-subtle hover:text-apple-text disabled:opacity-40'

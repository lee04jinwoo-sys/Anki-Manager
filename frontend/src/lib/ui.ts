// Shared class strings for the Daily English Essay look (docs/design/essay-match-criteria.md).

/** Top-level card: essay `rounded-2xl p-6` with a 1px border and no shadow. */
export const cardShell = 'rounded-apple border border-apple-border bg-apple-card p-6'

/** Card title row: essay `pb-3 border-b` divider. */
export const cardHeader = 'mb-4 flex items-start justify-between gap-2 border-b border-apple-border/70 pb-3'

/** Card title: essay Lora 16px bold. */
export const cardTitle = 'flex items-center gap-2 font-serif text-base font-bold text-apple-heading'

/** In-content segmented track (essay CompareTabs / stats range). */
export const segTrack = 'inline-flex items-center gap-1 rounded-xl border border-stone-200/60 bg-stone-100 p-1 text-xs font-medium dark:border-[#333333] dark:bg-[#252525]'

export const segButton = (active: boolean) =>
  `rounded-lg px-3 py-1 transition-colors ${
    active ? 'bg-white text-apple-heading font-semibold dark:bg-[#333333]' : 'text-apple-secondary hover:text-apple-text'
  }`

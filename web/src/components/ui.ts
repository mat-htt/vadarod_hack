// Общие классы кнопок и карточек — по токенам из CLAUDE.md.

export const card = 'rounded-card bg-surface shadow-soft'

const btnBase =
  'inline-flex min-h-[48px] items-center justify-center gap-2 rounded-ctl px-5 text-[15px] font-semibold transition-colors ' +
  'disabled:cursor-not-allowed disabled:opacity-60'

export const btnPrimary = `${btnBase} bg-accent text-white hover:brightness-95 active:brightness-90`
export const btnSecondary = `${btnBase} bg-surface-2 text-text hover:bg-line`
export const btnGhost =
  'inline-flex min-h-[44px] items-center justify-center gap-2 rounded-ctl px-4 text-sm font-medium text-muted ' +
  'hover:bg-surface-2 hover:text-text disabled:cursor-not-allowed disabled:opacity-60'

export const sectionTitle = 'text-[15px] font-semibold text-text'

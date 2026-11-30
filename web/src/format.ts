// Только форматирование. Суммы приходят строками и здесь не пересчитываются.

const moneyFmt = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** "9340.55" → "9 340,55" */
export function fmtAmount(value: string): string {
  const n = Number(value)
  return Number.isFinite(n) ? moneyFmt.format(n) : value
}

/** "9340.55" → "9 340,55 BYN" */
export function fmtMoney(value: string, currency = 'BYN'): string {
  return `${fmtAmount(value)} ${currency}`
}

/** "BY07DEMO3012…" → "BY07 DEMO 3012 …" */
export function fmtIban(iban: string): string {
  return iban.replace(/\s+/g, '').replace(/(.{4})(?=.)/g, '$1 ')
}

/** "2026-12-01" → "01.12" */
export function fmtDayMonth(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  return m ? `${m[3]}.${m[2]}` : iso
}

/** "2027-01-22" → "22.01.2027" */
export function fmtDate(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  return m ? `${m[3]}.${m[2]}.${m[1]}` : iso
}

/** ISO-время → "18:42:07" по Минску. */
export function fmtTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleTimeString('ru-RU', { timeZone: 'Europe/Minsk', hour12: false })
}

/** Длительность шага: 84 → "84 мс", 2400 → "2,4 с" */
export function fmtMs(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} мс`
  return `${(ms / 1000).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} с`
}

/** 0.97 → "0,97" */
export function fmtConfidence(v: number): string {
  return v.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** Склонение: plural(4, ['шаг','шага','шагов']) → "шага" */
export function plural(n: number, forms: [string, string, string]): string {
  const a = Math.abs(n) % 100
  const b = a % 10
  if (a > 10 && a < 20) return forms[2]
  if (b > 1 && b < 5) return forms[1]
  if (b === 1) return forms[0]
  return forms[2]
}

import type { Account, TaxRegime } from '../api'
import { fmtAmount, fmtDate, fmtIban } from '../format'
import { btnGhost, card, sectionTitle } from './ui'

const REGIME: Record<TaxRegime, string> = {
  usn: 'УСН',
  single: 'Единый налог',
  income: 'Подоходный налог',
}

export interface Suggestion {
  text: string
  hint: string
}

interface Props {
  account?: Account
  error?: string
  loading: boolean
  onRetry: () => void
  suggestions: Suggestion[]
  onSuggest: (text: string) => void
  disabled: boolean
}

export function AccountPanel({ account, error, loading, onRetry, suggestions, onSuggest, disabled }: Props) {
  return (
    <aside
      aria-label="Счёт и подсказки"
      className={`${card} order-2 p-5 min-[860px]:order-none min-[860px]:max-[1179px]:col-span-2 min-[860px]:max-[1179px]:grid min-[860px]:max-[1179px]:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] min-[860px]:max-[1179px]:gap-6`}
    >
      <div>
        <h2 className="text-sm font-medium text-muted">Текущий счёт</h2>
        {account ? (
          <>
            <div className="num mt-1 text-[32px] font-bold leading-tight tracking-tight" aria-live="polite">
              {fmtAmount(account.balance)} <span className="text-base font-semibold text-muted">{account.currency}</span>
            </div>
            <div className="mt-1 break-all text-xs text-muted">{fmtIban(account.iban)}</div>
            <div className="mt-1 text-sm font-medium">{account.name}</div>
            <dl className="mt-4 grid grid-cols-[1fr_auto] gap-x-3 gap-y-2 rounded-ctl bg-surface-2 p-3 text-[13px]">
              <dt className="text-muted">УНП</dt>
              <dd className="num text-right font-medium">{account.unp}</dd>
              <dt className="text-muted">Налоговый режим</dt>
              <dd className="text-right font-medium">{REGIME[account.tax_regime] ?? account.tax_regime}</dd>
              <dt className="text-muted">Неоплаченные счета</dt>
              <dd className="num whitespace-nowrap text-right font-medium">
                {account.unpaid.count} · {fmtAmount(account.unpaid.total)}
              </dd>
              <dt className="text-muted">Ближайший налог</dt>
              <dd className="whitespace-nowrap text-right font-medium">до {fmtDate(account.next_tax_due)}</dd>
            </dl>
          </>
        ) : loading ? (
          <div className="mt-2 space-y-2" aria-busy="true">
            <div className="h-9 w-48 animate-pulse rounded-ctl bg-surface-2" />
            <div className="h-4 w-56 animate-pulse rounded bg-surface-2" />
            <div className="h-24 animate-pulse rounded-ctl bg-surface-2" />
          </div>
        ) : null}
        {error && (
          <div className="mt-3 rounded-ctl bg-danger-soft p-3 text-[13px] text-danger" role="alert">
            {error}
            <button type="button" className={`${btnGhost} mt-1 w-full text-danger`} onClick={onRetry}>
              Повторить
            </button>
          </div>
        )}
      </div>

      <div className="mt-6 min-[860px]:max-[1179px]:mt-0">
        <h2 className={sectionTitle}>Попробуйте</h2>
        <div className="mt-3 grid gap-2">
          {suggestions.map((s) => (
            <button
              key={s.text}
              type="button"
              disabled={disabled}
              onClick={() => onSuggest(s.text)}
              className="min-h-[44px] rounded-ctl bg-surface-2 px-3.5 py-2.5 text-left text-[13.5px] leading-snug transition-colors hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-60"
            >
              {s.text}
              <span className="mt-0.5 block text-xs text-muted">{s.hint}</span>
            </button>
          ))}
        </div>
      </div>
    </aside>
  )
}

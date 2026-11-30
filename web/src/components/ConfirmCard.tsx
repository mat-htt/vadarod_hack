import type { ConfirmRequestEvent, ConfirmResponse } from '../api'
import type { ConfirmPhase } from '../state/reducer'
import { fmtAmount, fmtDayMonth, fmtMoney, plural } from '../format'
import { btnPrimary, btnSecondary } from './ui'

interface Props {
  event: ConfirmRequestEvent
  phase: ConfirmPhase
  result?: ConfirmResponse
  error?: string
  onConfirm: () => void
  onEdit: () => void
}

const WARN_TITLE: Record<string, string> = {
  anomaly: 'Необычная сумма',
  injection: 'Инструкция в данных банка',
  other: 'Обратите внимание',
}

export function ConfirmCard({ event, phase, result, error, onConfirm, onEdit }: Props) {
  const n = event.payments.length
  const done = phase === 'done'
  const sending = phase === 'sending'

  return (
    <section
      aria-label="Подтверждение платежей"
      className={`rounded-card p-5 shadow-soft ring-1 transition-colors ${
        done ? 'bg-accent-soft ring-accent/40' : 'bg-surface ring-line'
      }`}
    >
      <h3 className="text-[17px] font-semibold">
        {done ? `${n} ${plural(n, ['платёж проведён', 'платежа проведены', 'платежей проведены'])}` : `Подтвердите ${n} ${plural(n, ['платёж', 'платежа', 'платежей'])}`}
      </h3>
      {!done && (
        <p className="mt-1 text-[13px] text-muted">
          Деньги спишутся только после нажатия кнопки. Черновики проверены правилами банка.
        </p>
      )}

      <ul className="mt-3 divide-y divide-line">
        {event.payments.map((p, i) => (
          <li key={i} className="flex items-start justify-between gap-4 py-2.5">
            <div className="min-w-0">
              <div className="text-[14px] font-medium">{p.counterparty}</div>
              <div className="text-xs text-muted">
                {[p.purpose, p.invoice && `счёт ${p.invoice}`, p.due && `срок ${fmtDayMonth(p.due)}`]
                  .filter(Boolean)
                  .join(' · ')}
              </div>
            </div>
            <div className="num whitespace-nowrap text-[14px] font-semibold">{fmtAmount(p.amount)}</div>
          </li>
        ))}
        {event.skipped.map((s, i) => (
          <li key={`skip-${i}`} className="flex items-start justify-between gap-4 py-2.5 text-muted">
            <div className="min-w-0">
              <div className="text-[14px]">
                {s.counterparty} <span className="whitespace-nowrap">— перенесён</span>
              </div>
              <div className="text-xs">{[s.invoice && `счёт ${s.invoice}`, s.reason].filter(Boolean).join(' · ')}</div>
            </div>
            <div className="num whitespace-nowrap text-[14px] line-through">{fmtAmount(s.amount)}</div>
          </li>
        ))}
      </ul>

      <dl className="mt-3 grid grid-cols-[1fr_auto] items-baseline gap-x-3 gap-y-1.5 rounded-ctl bg-surface-2 p-3.5 text-[14px]">
        <dt className="text-muted">К списанию</dt>
        <dd className="num whitespace-nowrap text-right text-[22px] font-bold">{fmtMoney(event.total)}</dd>
        <dt className="text-muted">Останется на счёте</dt>
        <dd className="num whitespace-nowrap text-right font-semibold">{fmtMoney(event.balance_after)}</dd>
        {event.min_balance && (
          <>
            <dt className="text-muted">Лимит остатка</dt>
            <dd className="num whitespace-nowrap text-right font-medium">
              ≥ {fmtMoney(event.min_balance)} <span className="text-accent">✓</span>
            </dd>
          </>
        )}
      </dl>

      {event.warnings.length > 0 && (
        <ul className="mt-3 grid gap-2">
          {event.warnings.map((w, i) => (
            <li key={i} className="rounded-ctl bg-warn-soft px-3.5 py-2.5 text-[13px] text-text">
              <span className="font-semibold text-warn">{WARN_TITLE[w.kind] ?? WARN_TITLE.other}. </span>
              {w.text}
            </li>
          ))}
        </ul>
      )}

      {error && (
        <p role="alert" className="mt-3 rounded-ctl bg-danger-soft px-3.5 py-2.5 text-[13px] text-danger">
          {error}
        </p>
      )}

      {done && result ? (
        <p className="mt-4 flex items-start gap-2 text-[14px] font-medium text-accent" role="status">
          <span aria-hidden="true">✓</span>
          <span>
            {result.message}
            <span className="block text-xs font-normal text-muted">
              Платёжные поручения: {result.payment_ids.map((id) => `№${id}`).join(', ')}
            </span>
          </span>
        </p>
      ) : (
        <div className="mt-4 flex flex-wrap gap-2.5">
          <button type="button" className={btnPrimary} onClick={onConfirm} disabled={sending} aria-busy={sending}>
            {sending ? 'Проводим…' : `Подтвердить ${fmtMoney(event.total)}`}
          </button>
          <button type="button" className={btnSecondary} onClick={onEdit} disabled={sending}>
            Изменить
          </button>
        </div>
      )}
    </section>
  )
}

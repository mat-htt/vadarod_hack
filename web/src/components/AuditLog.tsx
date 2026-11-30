import type { AuditEntry, AuditKind } from '../api'
import { fmtTime } from '../format'
import { card, sectionTitle } from './ui'

const KIND: Record<AuditKind, { label: string; dot: string }> = {
  user: { label: 'пользователь', dot: 'bg-[#2D63A6]' },
  agent: { label: 'агент', dot: 'bg-muted' },
  guard: { label: 'проверка', dot: 'bg-warn' },
  payment: { label: 'платёж', dot: 'bg-accent' },
}

interface Props {
  entries: AuditEntry[]
  error?: string
}

export function AuditLog({ entries, error }: Props) {
  return (
    <section aria-label="Журнал аудита" className={`${card} p-5`}>
      <h2 className={sectionTitle}>Журнал аудита</h2>
      {error && (
        <p role="alert" className="mt-2 text-[13px] text-danger">
          {error}
        </p>
      )}
      {entries.length === 0 ? (
        <p className="mt-2 text-[13px] text-muted">Пока пусто. Здесь фиксируется каждое действие агента и пользователя.</p>
      ) : (
        <ol className="mt-3 grid max-h-72 gap-2 overflow-y-auto pr-1 text-[12.5px]">
          {entries.map((e, i) => {
            const k = KIND[e.kind] ?? KIND.agent
            return (
              <li key={`${e.ts}-${i}`} className="grid grid-cols-[auto_auto_minmax(0,1fr)] items-baseline gap-2">
                <span className="num text-muted">{fmtTime(e.ts)}</span>
                <span aria-hidden="true" className={`h-2 w-2 translate-y-[-1px] rounded-full ${k.dot}`} title={k.label} />
                <span className={e.kind === 'payment' ? 'font-semibold' : ''}>
                  <span className="sr-only">{k.label}: </span>
                  {e.text}
                </span>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}

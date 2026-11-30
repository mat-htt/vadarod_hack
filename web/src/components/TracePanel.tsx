import { useEffect, useRef, useState } from 'react'
import type { StepEvent, StepKind, StepStatus } from '../api'
import { fmtConfidence, fmtMs, plural } from '../format'
import { card, sectionTitle } from './ui'

const CHIP: Record<StepKind, { label: string; hint: string; cls: string }> = {
  router: { label: 'ЗАПРОС', hint: 'Агент понял, что вы хотите', cls: 'bg-[#EFEDFB] text-[#5A4BB8]' },
  llm: { label: 'ИИ', hint: 'Решение модели: что сделать дальше', cls: 'bg-[#FBEEF4] text-[#A5456F]' },
  api: { label: 'БАНК', hint: 'Запрос к банку: данные пришли из банковского API', cls: 'bg-[#EAF2FC] text-[#2D63A6]' },
  guard: { label: 'ПРОВЕРКА', hint: 'Проверка и расчёт кодом: реквизиты, баланс, лимиты, формулы', cls: 'bg-accent-soft text-[#0E7A3D]' },
  check: { label: 'СВЕРКА', hint: 'Сверка ответа: все суммы взяты из данных банка', cls: 'bg-[#E9F5F5] text-[#1E6F70]' },
}

const DOT: Record<StepStatus, string> = {
  done: 'bg-accent',
  warn: 'bg-warn',
  error: 'bg-danger',
  running: 'bg-surface ring-2 ring-accent pulse-dot',
}

const STATUS_TEXT: Record<StepStatus, string> = {
  done: 'выполнено',
  warn: 'есть замечания',
  error: 'ошибка',
  running: 'выполняется',
}

interface Props {
  steps: StepEvent[]
  busy: boolean
  highlight?: { ref: string; n: number }
}

function hasDetails(s: StepEvent) {
  return Boolean(s.detail || s.confidence?.length || s.checks?.length)
}

export function TracePanel({ steps, busy, highlight }: Props) {
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const itemRefs = useRef<Record<string, HTMLLIElement | null>>({})

  // клик по источнику в чате раскрывает и подсвечивает шаг
  useEffect(() => {
    if (!highlight) return
    setOpen((o) => ({ ...o, [highlight.ref]: true }))
    const el = itemRefs.current[highlight.ref]
    el?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    el?.querySelector('button')?.focus({ preventScroll: true })
  }, [highlight])

  const totalMs = steps.reduce((acc, s) => acc + (s.ms ?? 0), 0)

  return (
    <section aria-label="Ход агента" className={`${card} p-5`}>
      <div className="flex items-baseline justify-between gap-2">
        <h2 className={sectionTitle}>Ход агента</h2>
        <span className="num text-xs text-muted" aria-live="polite">
          {steps.length > 0
            ? `${steps.length} ${plural(steps.length, ['шаг', 'шага', 'шагов'])} · ${fmtMs(totalMs)}`
            : busy
              ? 'запуск…'
              : ''}
        </span>
      </div>

      {steps.length === 0 ? (
        <p className="mt-3 rounded-ctl bg-surface-2 p-4 text-[13px] text-muted">
          Здесь появятся шаги агента: какие данные он запросил у банка, какие проверки прошёл и как посчитал суммы.
        </p>
      ) : (
        <ol className="relative mt-3">
          <span aria-hidden="true" className="absolute bottom-4 left-[7px] top-4 w-0.5 rounded bg-line" />
          {steps.map((s) => {
            const expandable = hasDetails(s)
            const isOpen = open[s.step_id] ?? false
            const isHl = highlight?.ref === s.step_id
            const chip = CHIP[s.kind] ?? CHIP.check
            return (
              <li
                key={s.step_id}
                ref={(el) => {
                  itemRefs.current[s.step_id] = el
                }}
                className="relative pb-2.5 pl-7 last:pb-0"
              >
                <span
                  aria-hidden="true"
                  className={`absolute left-0 top-[14px] h-4 w-4 rounded-full border-2 border-surface ${DOT[s.status]}`}
                />
                <div
                  className={`rounded-ctl transition-shadow ${isHl ? 'ring-2 ring-accent/50' : ''} ${
                    s.status === 'error' ? 'bg-danger-soft' : 'bg-surface-2'
                  }`}
                >
                  <button
                    type="button"
                    className="grid min-h-[44px] w-full grid-cols-[minmax(0,1fr)_auto] gap-x-2 gap-y-0.5 rounded-ctl px-3 py-2.5 text-left disabled:cursor-default"
                    aria-expanded={expandable ? isOpen : undefined}
                    disabled={!expandable}
                    onClick={() => setOpen((o) => ({ ...o, [s.step_id]: !isOpen }))}
                  >
                    <span className="flex min-w-0 items-start gap-2 text-[13.5px] font-semibold leading-snug">
                      <span
                        title={chip.hint}
                        className={`mt-px shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-semibold tracking-wide ${chip.cls}`}
                      >
                        {chip.label}
                      </span>
                      <span className="min-w-0 break-words">{s.title}</span>
                    </span>
                    <span className="num whitespace-nowrap text-xs text-muted">
                      {s.status === 'running' ? '…' : s.ms !== undefined ? fmtMs(s.ms) : ''}
                    </span>
                    <span className="col-span-2 flex items-start justify-between gap-2 text-[12.5px] text-muted">
                      <span>
                        {s.summary}
                        <span className="sr-only">, {STATUS_TEXT[s.status]}</span>
                      </span>
                      {expandable && (
                        <span aria-hidden="true" className={`shrink-0 transition-transform ${isOpen ? 'rotate-180' : ''}`}>
                          ▾
                        </span>
                      )}
                    </span>
                  </button>

                  {expandable && isOpen && (
                    <div className="grid gap-2.5 px-3 pb-3">
                      {s.confidence && s.confidence.length > 0 && (
                        <div className="grid grid-cols-[auto_minmax(40px,1fr)_auto] items-center gap-x-2 gap-y-1.5 text-xs text-muted">
                          {s.confidence.map((c) => (
                            <div key={c.label} className="contents">
                              <span>{c.label}</span>
                              <span className="h-1.5 overflow-hidden rounded-full bg-line">
                                <span
                                  className={`block h-full rounded-full ${c.value >= 0.5 ? 'bg-accent' : 'bg-muted/50'}`}
                                  style={{ width: `${Math.round(Math.min(1, Math.max(0, c.value)) * 100)}%` }}
                                />
                              </span>
                              <span className="num font-medium text-text">{fmtConfidence(c.value)}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      {s.checks && s.checks.length > 0 && (
                        <ul className="grid gap-1 text-[12.5px]">
                          {s.checks.map((c, i) => (
                            <li key={i} className="flex gap-1.5">
                              <span aria-hidden="true" className={`font-bold ${c.ok ? 'text-accent' : 'text-warn'}`}>
                                {c.ok ? '✓' : '!'}
                              </span>
                              <span className="sr-only">{c.ok ? 'пройдено:' : 'замечание:'}</span>
                              <span>{c.text}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      {s.detail && (
                        <pre className="overflow-x-auto whitespace-pre rounded-[10px] bg-surface px-3 py-2 font-mono text-[11.5px] leading-relaxed text-text">
                          {s.detail}
                        </pre>
                      )}
                    </div>
                  )}
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}

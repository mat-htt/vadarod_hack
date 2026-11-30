import { BarChart } from './BarChart'
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import type { ConfirmRequestEvent, MessageEvent, StepEvent } from '../api'
import type { ChatItem } from '../state/reducer'
import { ClarifyOptions } from './ClarifyOptions'
import { ConfirmCard } from './ConfirmCard'
import { ErrorCard } from './ErrorCard'
import { btnPrimary, card, sectionTitle } from './ui'

export interface ChatHandle {
  /** Подставить текст в поле ввода и поставить туда фокус. */
  prefill: (text: string) => void
}

interface Props {
  items: ChatItem[]
  steps: StepEvent[]
  busy: boolean
  live: string
  online: boolean
  onSend: (text: string) => void
  onChoose: (itemKey: string, id: string, label: string) => void
  onConfirm: (itemKey: string, event: ConfirmRequestEvent) => void
  onSource: (ref: string) => void
}

function AgentMessage({ event, steps, onSource }: { event: MessageEvent; steps: StepEvent[]; onSource: (ref: string) => void }) {
  return (
    <div className="max-w-[88%] self-start rounded-card rounded-bl-md bg-surface-2 px-4 py-3 text-[15px] leading-relaxed">
      {event.text.split('\n').map((p, i) => (
        <p key={i} className="mb-2 last:mb-0">
          {p}
        </p>
      ))}
      {event.chart && <BarChart chart={event.chart} />}
      {event.sources.length > 0 && (
        <p className="mt-2 flex flex-wrap items-center gap-x-2 text-xs text-muted">
          <span>Источники:</span>
          {event.sources.map((s) => {
            const step = steps.find((st) => st.step_id === s.ref)
            const tip = step ? `${step.title} · ${step.summary}` : s.label
            return (
              <button
                key={s.ref}
                type="button"
                title={tip}
                onClick={() => onSource(s.ref)}
                className="inline-flex min-h-[28px] items-center rounded font-medium text-accent underline decoration-dotted underline-offset-4 hover:decoration-solid"
              >
                {s.label}
              </button>
            )
          })}
        </p>
      )}
    </div>
  )
}

export const Chat = forwardRef<ChatHandle, Props>(function Chat(
  { items, steps, busy, live, online, onSend, onChoose, onConfirm, onSource },
  ref,
) {
  const [draft, setDraft] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)

  useImperativeHandle(ref, () => ({
    prefill(text: string) {
      setDraft(text)
      requestAnimationFrame(() => inputRef.current?.focus())
    },
  }))

  useEffect(() => {
    const el = listRef.current
    if (!el) return
    const id = requestAnimationFrame(() => {
      el.scrollTop = el.scrollHeight
    })
    return () => cancelAnimationFrame(id)
  }, [items, busy])

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const text = draft.trim()
    if (!text || busy) return
    onSend(text)
    setDraft('')
  }

  return (
    <section
      aria-label="Чат с агентом"
      className={`${card} order-1 flex min-h-[560px] flex-col min-[860px]:order-none min-[860px]:h-[calc(100vh-112px)] min-[860px]:min-h-[620px]`}
    >
      <div className="flex items-center justify-between gap-3 px-5 pb-3 pt-4">
        <h2 className={sectionTitle}>Диалог</h2>
        <span className="flex items-center gap-1.5 text-xs text-muted">
          <span aria-hidden="true" className={`h-2 w-2 rounded-full ${online ? 'bg-accent' : 'bg-danger'}`} />
          {live}
        </span>
      </div>

      <div ref={listRef} className="flex flex-1 flex-col gap-3 overflow-y-auto px-5 pb-4" aria-live="polite">
        {items.length === 0 && (
          <div className="m-auto max-w-sm py-10 text-center text-[14px] text-muted">
            Напишите задачу обычными словами — агент составит план, сходит в банк, проверит каждый шаг и ничего не
            проведёт без вашей кнопки.
          </div>
        )}

        {items.map((it) => {
          switch (it.kind) {
            case 'user':
              return (
                <div
                  key={it.key}
                  className="max-w-[85%] self-end whitespace-pre-wrap rounded-card rounded-br-md bg-accent-soft px-4 py-3 text-[15px]"
                >
                  {it.text}
                </div>
              )
            case 'plan':
              return (
                <div key={it.key} className="max-w-[88%] self-start rounded-card rounded-bl-md bg-surface-2 px-4 py-3 text-[15px]">
                  <p className="font-medium">План</p>
                  <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-[14px] text-muted marker:text-muted">
                    {it.event.steps.map((s, i) => (
                      <li key={i}>
                        <span className="text-text">{s}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              )
            case 'message':
              return <AgentMessage key={it.key} event={it.event} steps={steps} onSource={onSource} />
            case 'clarify':
              return (
                <ClarifyOptions
                  key={it.key}
                  event={it.event}
                  chosen={it.chosen}
                  disabled={busy}
                  onChoose={(id, label) => onChoose(it.key, id, label)}
                />
              )
            case 'confirm':
              return (
                <ConfirmCard
                  key={it.key}
                  event={it.event}
                  phase={it.phase}
                  result={it.result}
                  error={it.error}
                  onConfirm={() => onConfirm(it.key, it.event)}
                  onEdit={() => {
                    setDraft('Измени платежи: ')
                    requestAnimationFrame(() => inputRef.current?.focus())
                  }}
                />
              )
            case 'error':
              return <ErrorCard key={it.key} code={it.event.code} reason={it.event.reason} options={it.event.options} />
            case 'failure':
              return <ErrorCard key={it.key} title="Нет ответа от агента" reason={it.text} />
            default:
              return null
          }
        })}

        {busy && (
          <div className="flex items-center gap-1 self-start rounded-card rounded-bl-md bg-surface-2 px-4 py-3" aria-label="Агент работает">
            {[0, 1, 2].map((i) => (
              <span
                key={i}
                className="h-2 w-2 animate-bounce rounded-full bg-muted/60 motion-reduce:animate-none"
                style={{ animationDelay: `${i * 0.15}s` }}
              />
            ))}
          </div>
        )}
      </div>

      <form onSubmit={submit} className="flex gap-2 border-t border-line p-3">
        <label htmlFor="chat-input" className="sr-only">
          Сообщение агенту
        </label>
        <input
          id="chat-input"
          ref={inputRef}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Например: оплати все счета, оставь не меньше 3000"
          autoComplete="off"
          className="min-h-[48px] min-w-0 flex-1 rounded-ctl bg-surface-2 px-4 text-[16px] placeholder:text-muted/80 focus:bg-surface focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        <button type="submit" className={btnPrimary} disabled={busy || !draft.trim()}>
          Отправить
        </button>
      </form>
    </section>
  )
})

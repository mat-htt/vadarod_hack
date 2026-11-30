import type { ClarifyEvent } from '../api'

interface Props {
  event: ClarifyEvent
  chosen?: string
  disabled: boolean
  onChoose: (id: string, label: string) => void
}

export function ClarifyOptions({ event, chosen, disabled, onChoose }: Props) {
  const answered = chosen !== undefined
  return (
    <div className="max-w-[88%] self-start rounded-card rounded-bl-md bg-surface-2 px-4 py-3">
      <p className="text-[15px]">{event.question}</p>
      <div className="mt-3 flex flex-col gap-2" role="group" aria-label={event.question}>
        {event.options.map((o) => {
          const isChosen = chosen === o.id
          return (
            <button
              key={o.id}
              type="button"
              disabled={disabled || answered}
              aria-pressed={isChosen}
              onClick={() => onChoose(o.id, o.label)}
              className={`min-h-[44px] rounded-ctl px-4 text-left text-[14px] font-medium transition-colors disabled:cursor-not-allowed ${
                isChosen
                  ? 'bg-accent text-white'
                  : answered
                    ? 'bg-surface text-muted opacity-60'
                    : 'bg-surface text-text shadow-soft hover:bg-accent-soft disabled:opacity-60'
              }`}
            >
              {isChosen && <span aria-hidden="true">✓ </span>}
              {o.label}
            </button>
          )
        })}
      </div>
    </div>
  )
}

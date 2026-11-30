// Единственный reducer: всё состояние чата и хода агента строится из событий потока
// плюс несколько локальных действий (сообщение пользователя, подтверждение, сбой сети).
import type {
  AgentEvent,
  AuditEntry,
  ClarifyEvent,
  ConfirmRequestEvent,
  ConfirmResponse,
  ErrorEvent,
  MessageEvent,
  PlanEvent,
  StepEvent,
} from '../api/types'

export type ConfirmPhase = 'pending' | 'sending' | 'done' | 'failed'

export type ChatItem =
  | { key: string; kind: 'user'; text: string }
  | { key: string; kind: 'plan'; event: PlanEvent }
  | { key: string; kind: 'message'; event: MessageEvent }
  | { key: string; kind: 'clarify'; event: ClarifyEvent; chosen?: string }
  | {
      key: string
      kind: 'confirm'
      event: ConfirmRequestEvent
      phase: ConfirmPhase
      result?: ConfirmResponse
      error?: string
    }
  | { key: string; kind: 'error'; event: ErrorEvent }
  /** Сбой на стороне клиента: нет сети, оборванный поток и т. п. */
  | { key: string; kind: 'failure'; text: string }

export interface State {
  items: ChatItem[]
  /** Шаги текущего запроса в порядке появления; одинаковый step_id заменяется. */
  steps: StepEvent[]
  /** Записи аудита из потока, пока журнал не перезапрошен с сервера. */
  liveAudit: AuditEntry[]
  busy: boolean
  /** Номер запроса — чтобы ключи элементов были уникальны между потоками. */
  run: number
}

export const initialState: State = { items: [], steps: [], liveAudit: [], busy: false, run: 0 }

export type Action =
  | { type: 'user_sent'; text: string }
  | { type: 'clarify_chosen'; key: string; optionId: string }
  | { type: 'event'; event: AgentEvent }
  | { type: 'stream_failed'; text: string }
  | { type: 'stream_finished' }
  | { type: 'audit_synced' }
  | { type: 'confirm_started'; key: string }
  | { type: 'confirm_succeeded'; key: string; result: ConfirmResponse }
  | { type: 'confirm_failed'; key: string; text: string }
  | { type: 'reset' }

const CONFIRMED_STEP_ID = 'confirmed-by-user'

function upsertStep(steps: StepEvent[], step: StepEvent): StepEvent[] {
  const i = steps.findIndex((s) => s.step_id === step.step_id)
  if (i === -1) return [...steps, step]
  const next = steps.slice()
  next[i] = step
  return next
}

function applyEvent(state: State, ev: AgentEvent): State {
  const key = `r${state.run}-${ev.id}`
  switch (ev.type) {
    case 'plan':
      return { ...state, items: [...state.items, { key, kind: 'plan', event: ev }] }
    case 'step':
      return { ...state, steps: upsertStep(state.steps, ev) }
    case 'message':
      return { ...state, items: [...state.items, { key, kind: 'message', event: ev }] }
    case 'clarify':
      return { ...state, items: [...state.items, { key, kind: 'clarify', event: ev }] }
    case 'confirm_request':
      return { ...state, items: [...state.items, { key, kind: 'confirm', event: ev, phase: 'pending' }] }
    case 'error':
      return { ...state, items: [...state.items, { key, kind: 'error', event: ev }] }
    case 'audit':
      return { ...state, liveAudit: [{ ts: ev.ts, text: ev.text, kind: 'agent' }, ...state.liveAudit] }
    case 'done':
      return { ...state, busy: false }
    default:
      return state
  }
}

function updateItem(state: State, key: string, fn: (item: ChatItem) => ChatItem): State {
  return { ...state, items: state.items.map((it) => (it.key === key ? fn(it) : it)) }
}

/** Шаг «Ожидание подтверждения» превращается в «Подтверждено пользователем». */
function markConfirmedStep(steps: StepEvent[], result: ConfirmResponse): StepEvent[] {
  const waiting = [...steps].reverse().find((s) => s.status === 'running')
  const base: StepEvent = waiting ?? {
    type: 'step',
    id: CONFIRMED_STEP_ID,
    ts: new Date().toISOString(),
    step_id: CONFIRMED_STEP_ID,
    kind: 'guard',
    title: '',
    summary: '',
    status: 'done',
  }
  return upsertStep(steps, {
    ...base,
    status: 'done',
    title: 'Подтверждено пользователем',
    summary: result.message,
    detail: `POST /api/payments/confirm\n→ 200 payment_ids: ${result.payment_ids.join(', ')}`,
  })
}

export function reducer(state: State, action: Action): State {
  switch (action.type) {
    case 'user_sent': {
      const run = state.run + 1
      return {
        ...state,
        run,
        busy: true,
        steps: [],
        items: [...state.items, { key: `r${run}-user`, kind: 'user', text: action.text }],
      }
    }
    case 'clarify_chosen':
      return updateItem(state, action.key, (it) => (it.kind === 'clarify' ? { ...it, chosen: action.optionId } : it))
    case 'event':
      return applyEvent(state, action.event)
    case 'stream_failed':
      return {
        ...state,
        busy: false,
        steps: state.steps.map((s) => (s.status === 'running' ? { ...s, status: 'error' } : s)),
        items: [...state.items, { key: `r${state.run}-failure`, kind: 'failure', text: action.text }],
      }
    case 'stream_finished':
      return { ...state, busy: false }
    case 'audit_synced':
      return { ...state, liveAudit: [] }
    case 'confirm_started':
      return updateItem(state, action.key, (it) =>
        it.kind === 'confirm' ? { ...it, phase: 'sending', error: undefined } : it,
      )
    case 'confirm_succeeded':
      return {
        ...updateItem(state, action.key, (it) =>
          it.kind === 'confirm' ? { ...it, phase: 'done', result: action.result } : it,
        ),
        steps: markConfirmedStep(state.steps, action.result),
      }
    case 'confirm_failed':
      return updateItem(state, action.key, (it) =>
        it.kind === 'confirm' ? { ...it, phase: 'failed', error: action.text } : it,
      )
    case 'reset':
      return { ...initialState, run: state.run + 1 }
    default:
      return state
  }
}

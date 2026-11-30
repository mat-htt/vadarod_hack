// Режим VITE_MOCK=1: проигрывает потоки из contracts/fixtures/*.jsonl (записаны из настоящего агента)
// и отвечает заглушками на остальные запросы. Цифры берутся из fixtures и CLAUDE.md, на фронте ничего не считается.
import { ApiError } from './errors'
import type { AgentApi } from './client'
import type { Account, AgentEvent, AuditEntry, AuditKind, ConfirmRequestEvent, ConfirmResponse } from './types'
import { fmtMoney, plural } from '../format'

const fixtureFiles = import.meta.glob('../../../contracts/fixtures/*.jsonl', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

const fixtures: Record<string, string> = {}
for (const [path, text] of Object.entries(fixtureFiles)) {
  fixtures[path.split('/').pop()!.replace(/\.jsonl$/, '')] = text
}

function parseJsonl(text: string): AgentEvent[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => JSON.parse(l) as AgentEvent)
}

/** Выбор потока по словам — как сценарии ScriptedAgent (таблица в CLAUDE.md и contracts/events.md). */
export function pickFixture(message: string, choiceId?: string): string {
  const m = message.toLowerCase().replace(/ё/g, 'е')
  const has = (...words: string[]) => words.some((w) => m.includes(w))
  if (choiceId) return 'ivanov_pick'
  if (has('оплати все', 'все счета')) return 'batch'
  if (has('фсзн', 'взнос')) return 'fszn'
  if (has('ерип') || (has('оплати', 'заплати') && has('интернет', 'связь', 'коммунал', 'электро'))) return 'erip'
  if (has('заплати', 'переведи', 'оплати')) {
    if (has('иванов')) return 'ivanov'
    if (has('петров')) return 'error_unp'
    if (/50\s?000/.test(m)) return 'error_funds'
    return 'pay'
  }
  if (has('категор')) return 'spend_chart'
  if (has('потратил', 'ушло', 'расход')) return 'spend'
  if (has('поступлен', 'пришло', 'больше всех')) return 'incoming'
  if (has('баланс', 'на счете', 'сколько денег')) return 'balance'
  return 'unknown'
}

// ---------- состояние заглушки ----------

const INITIAL_ACCOUNT: Account = {
  name: 'ИП Ковальчук А. С.',
  unp: '191234563',
  iban: 'BY07DEMO30120000000004281937',
  tax_regime: 'usn',
  balance: '18420.55',
  currency: 'BYN',
  unpaid: { count: 5, total: '16980.00' },
  next_tax_due: '2027-01-22',
}

/** Сводка по неоплаченным счетам после подтверждения — готовые числа из демо-данных. */
const UNPAID_AFTER: Record<string, Account['unpaid']> = {
  batch: { count: 1, total: '7900.00' },
  pay: { count: 4, total: '15480.00' },
}

/** draft_id → черновик и имя потока, из которого он пришёл. */
const drafts = new Map<string, { event: ConfirmRequestEvent; fixture: string }>()
for (const [name, text] of Object.entries(fixtures)) {
  for (const ev of parseJsonl(text)) {
    if (ev.type === 'confirm_request') drafts.set(ev.draft_id, { event: ev, fixture: name })
  }
}

let account: Account = structuredClone(INITIAL_ACCOUNT)
let audit: AuditEntry[] = []
const usedTokens = new Set<string>()
let nextPaymentId = 1841

function auditKind(text: string): AuditKind {
  if (/^Запрос/.test(text)) return 'user'
  if (/^Ошибка|отброшен/i.test(text)) return 'guard'
  return 'agent'
}

function pushAudit(text: string, kind: AuditKind = auditKind(text)) {
  audit = [{ ts: new Date().toISOString(), text, kind }, ...audit]
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => {
      clearTimeout(t)
      reject(new DOMException('aborted', 'AbortError'))
    })
  })

const delay = () => 300 + Math.random() * 300

export const mockApi: AgentApi = {
  async chat(req, onEvent, signal) {
    const events = parseJsonl(fixtures[pickFixture(req.message, req.choice_id)] ?? fixtures.unknown ?? '')
    for (const ev of events) {
      await sleep(delay(), signal)
      if (ev.type === 'audit') pushAudit(ev.text)
      onEvent(ev)
    }
  },

  async confirmPayment({ draft_id, token }) {
    await sleep(500)
    const draft = drafts.get(draft_id)
    if (!draft || draft.event.token !== token || usedTokens.has(token)) {
      throw new ApiError('TOKEN_INVALID', 'Токен подтверждения уже использован или неверен. Подготовьте платёж заново.')
    }
    usedTokens.add(token)
    const { event, fixture } = draft
    const n = event.payments.length
    const ids = event.payments.map(() => String(nextPaymentId++))
    const counted = `${n} ${plural(n, ['платёж проведён', 'платежа проведены', 'платежей проведены'])}`
    account = { ...account, balance: event.balance_after, unpaid: UNPAID_AFTER[fixture] ?? account.unpaid }
    pushAudit(`Пользователь подтвердил: ${counted} на ${fmtMoney(event.total)}`, 'payment')
    const res: ConfirmResponse = {
      status: 'done',
      payment_ids: ids,
      total: event.total,
      balance: event.balance_after,
      message: `Готово: ${counted}, на счёте ${fmtMoney(event.balance_after)}.`,
    }
    return res
  },

  async getAccount() {
    await sleep(150)
    return structuredClone(account)
  },

  async getAudit() {
    await sleep(100)
    return structuredClone(audit)
  },

  async getScenarios() {
    throw new ApiError('NOT_AVAILABLE', 'Каталог сценариев приходит с бэкенда. В режиме заглушек он недоступен — запустите агента.')
  },

  async bankFail() {
    throw new ApiError('NOT_AVAILABLE', 'Сбой банка можно включить только на живом бэкенде.')
  },

  async resetDemo() {
    await sleep(200)
    account = structuredClone(INITIAL_ACCOUNT)
    audit = []
    usedTokens.clear()
    nextPaymentId = 1841
  },
}

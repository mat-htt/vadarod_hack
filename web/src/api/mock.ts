// Режим VITE_MOCK=1: проигрывает потоки из contracts/fixtures/*.jsonl (и временные из src/mocks/)
// и отвечает заглушками на остальные запросы. Цифры — из CLAUDE.md, на фронте ничего не считается.
import { ApiError } from './errors'
import type { AgentApi } from './client'
import type { Account, AgentEvent, AuditEntry, AuditKind, ConfirmResponse } from './types'

const contractFixtures = import.meta.glob('../../../contracts/fixtures/*.jsonl', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

const localFixtures = import.meta.glob('../mocks/*.jsonl', {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

const baseName = (path: string) => path.split('/').pop()!.replace(/\.jsonl$/, '')

/** Файлы из contracts/ главнее временных из src/mocks/ с тем же именем. */
const fixtures: Record<string, string> = {}
for (const [p, text] of Object.entries(localFixtures)) fixtures[baseName(p)] = text
for (const [p, text] of Object.entries(contractFixtures)) fixtures[baseName(p)] = text

function parseJsonl(text: string): AgentEvent[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => JSON.parse(l) as AgentEvent)
}

/** Выбор сценария по словам — как в ScriptedProvider. */
export function pickFixture(message: string, choiceId?: string): string {
  const m = message.toLowerCase().replace(/ё/g, 'е')
  if (choiceId && fixtures[`clarify_${choiceId}`]) return `clarify_${choiceId}`
  if (m.includes('оплати все') || m.includes('все счета')) return 'batch'
  if (m.includes('сколько') && (m.includes('счет') || m.includes('баланс'))) return 'balance'
  if (m.includes('баланс')) return 'balance'
  if (m.includes('иванов')) return 'clarify'
  if (/25\s?000/.test(m) || m.includes('ошибк')) return 'error'
  return 'unknown'
}

// ---------- состояние заглушки ----------

const INITIAL_ACCOUNT: Account = {
  name: 'ИП Ковальчук А. С.',
  unp: '191234563',
  iban: 'BY07 DEMO 3012 0000 0000 0428 1937',
  tax_regime: 'usn',
  balance: '18420.55',
  currency: 'BYN',
  unpaid: { count: 5, total: '16980.00' },
  next_tax_due: '2027-01-22',
}

/** Готовые итоги подтверждения по draft_id (цифры из CLAUDE.md и mock-сценариев). */
const CONFIRM_OUTCOMES: Record<
  string,
  { response: ConfirmResponse; account: Partial<Account>; audit: string }
> = {
  d_demo_1: {
    response: {
      status: 'done',
      payment_ids: ['1841', '1842', '1843', '1844'],
      total: '9080.00',
      balance: '9340.55',
      message: 'Готово: 4 платежа проведены, на счёте 9 340,55 BYN.',
    },
    account: { balance: '9340.55', unpaid: { count: 1, total: '7900.00' } },
    audit: 'Пользователь подтвердил 4 платежа на 9 080,00 BYN',
  },
  d_demo_cp06: {
    response: {
      status: 'done',
      payment_ids: ['1845'],
      total: '500.00',
      balance: '17920.55',
      message: 'Готово: платёж ИП Иванов И. И. проведён, на счёте 17 920,55 BYN.',
    },
    account: { balance: '17920.55' },
    audit: 'Пользователь подтвердил платёж на 500,00 BYN',
  },
  d_demo_cp07: {
    response: {
      status: 'done',
      payment_ids: ['1845'],
      total: '500.00',
      balance: '17920.55',
      message: 'Готово: платёж ИП Иванов С. П. проведён, на счёте 17 920,55 BYN.',
    },
    account: { balance: '17920.55' },
    audit: 'Пользователь подтвердил платёж на 500,00 BYN',
  },
}

let account: Account = structuredClone(INITIAL_ACCOUNT)
let audit: AuditEntry[] = []
const usedTokens = new Set<string>()

function auditKind(text: string): AuditKind {
  if (/^Запрос пользователя|^Пользователь/.test(text)) return 'user'
  if (/отброшен|отклон/i.test(text)) return 'guard'
  return 'agent'
}

function nowIso(): string {
  return new Date().toISOString()
}

function pushAudit(text: string, kind: AuditKind = auditKind(text)) {
  audit = [{ ts: nowIso(), text, kind }, ...audit]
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
    const name = pickFixture(req.message, req.choice_id)
    const events = parseJsonl(fixtures[name] ?? fixtures.unknown)
    for (const ev of events) {
      await sleep(delay(), signal)
      if (ev.type === 'audit') pushAudit(ev.text)
      onEvent(ev)
    }
  },

  async confirmPayment({ draft_id, token }) {
    await sleep(500)
    const outcome = CONFIRM_OUTCOMES[draft_id]
    if (!outcome || usedTokens.has(token)) {
      throw new ApiError('TOKEN_INVALID', 'Токен подтверждения уже использован или неверен. Подготовьте платёж заново.')
    }
    usedTokens.add(token)
    account = { ...account, ...outcome.account }
    pushAudit(outcome.audit, 'payment')
    return structuredClone(outcome.response)
  },

  async getAccount() {
    await sleep(150)
    return structuredClone(account)
  },

  async getAudit() {
    await sleep(100)
    return structuredClone(audit)
  },

  async resetDemo() {
    await sleep(200)
    account = structuredClone(INITIAL_ACCOUNT)
    audit = []
    usedTokens.clear()
  },
}

// Типы строго по контракту из CLAUDE.md и contracts/events.md.
// Деньги — строки с двумя знаками ("2400.00"), фронт их только форматирует.

export type Money = string

// ---------- События агент → UI ----------

interface EventBase {
  id: string
  ts: string
}

export interface PlanEvent extends EventBase {
  type: 'plan'
  steps: string[]
}

export type StepKind = 'router' | 'llm' | 'api' | 'guard' | 'check'
export type StepStatus = 'running' | 'done' | 'warn' | 'error'

export interface Confidence {
  label: string
  value: number
}

export interface Check {
  ok: boolean
  text: string
}

export interface StepEvent extends EventBase {
  type: 'step'
  step_id: string
  kind: StepKind
  title: string
  summary: string
  detail?: string
  ms?: number
  status: StepStatus
  confidence?: Confidence[]
  checks?: Check[]
}

export interface Source {
  ref: string
  label: string
}

export interface BarChartData {
  type: 'bar'
  title: string
  unit: string
  /** по убыванию, значения строкой */
  items: { label: string; value: Money }[]
}

export interface MessageEvent extends EventBase {
  type: 'message'
  text: string
  sources: Source[]
  chart?: BarChartData
}

export interface ClarifyOption {
  id: string
  label: string
}

export interface ClarifyEvent extends EventBase {
  type: 'clarify'
  question: string
  options: ClarifyOption[]
}

export interface PaymentItem {
  counterparty: string
  purpose: string
  invoice?: string | null
  due?: string | null
  amount: Money
}

export interface SkippedItem {
  counterparty: string
  invoice?: string | null
  amount: Money
  reason: string
}

export type WarningKind = 'anomaly' | 'injection' | 'other'

export interface ConfirmWarning {
  kind: WarningKind
  text: string
}

export interface ConfirmRequestEvent extends EventBase {
  type: 'confirm_request'
  draft_id: string
  token: string
  payments: PaymentItem[]
  skipped: SkippedItem[]
  total: Money
  balance_after: Money
  min_balance?: Money
  warnings: ConfirmWarning[]
}

export interface ErrorEvent extends EventBase {
  type: 'error'
  code: string
  reason: string
  options: string[]
}

export interface AuditEvent extends EventBase {
  type: 'audit'
  text: string
}

export interface DoneEvent extends EventBase {
  type: 'done'
}

export type AgentEvent =
  | PlanEvent
  | StepEvent
  | MessageEvent
  | ClarifyEvent
  | ConfirmRequestEvent
  | ErrorEvent
  | AuditEvent
  | DoneEvent

// ---------- REST ----------

export interface ChatRequest {
  session_id: string
  message: string
  choice_id?: string
}

export interface ConfirmRequest {
  draft_id: string
  token: string
}

export interface ConfirmResponse {
  status: 'done'
  payment_ids: string[]
  total: Money
  balance: Money
  message: string
}

export type TaxRegime = 'single' | 'income' | 'usn'

export interface Account {
  name: string
  unp: string
  iban: string
  tax_regime: TaxRegime
  balance: Money
  currency: string
  unpaid: { count: number; total: Money }
  next_tax_due: string
}

export type AuditKind = 'user' | 'agent' | 'guard' | 'payment'

export interface AuditEntry {
  ts: string
  text: string
  kind: AuditKind
}

export interface ApiErrorBody {
  error: { code: string; message: string }
}

// ---------- dev-вкладка: GET /api/dev/scenarios ----------

export type ScenarioStatus = 'ready' | 'planned'
export type ScenarioKind = 'chat' | 'bank_fail'

export interface DevScenario {
  id: string
  title: string
  prompt: string
  expect: string
  status: ScenarioStatus
  kind: ScenarioKind
  expect_error: string | null
  expect_event: string | null
}

export interface DevScenarioGroup {
  id: string
  title: string
  items: DevScenario[]
}

export interface DevCatalog {
  provider: string
  model: string | null
  groups: DevScenarioGroup[]
}

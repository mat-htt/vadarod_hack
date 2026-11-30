import type { Account, AgentEvent, AuditEntry, ChatRequest, ConfirmRequest, ConfirmResponse, DevCatalog } from './types'

/** Всё, что фронт умеет делать с агентом. Компоненты не знают, заглушка за этим или сервер. */
export interface AgentApi {
  /** POST /api/chat — читает поток событий до `done`. */
  chat(req: ChatRequest, onEvent: (e: AgentEvent) => void, signal?: AbortSignal): Promise<void>
  /** POST /api/payments/confirm — вызывается только кнопкой. */
  confirmPayment(req: ConfirmRequest): Promise<ConfirmResponse>
  /** GET /api/account */
  getAccount(): Promise<Account>
  /** GET /api/audit — новые сверху */
  getAudit(): Promise<AuditEntry[]>
  /** POST /api/demo/reset */
  resetDemo(): Promise<void>
  /** GET /api/dev/scenarios — каталог возможностей для dev-вкладки */
  getScenarios(): Promise<DevCatalog>
  /** POST /api/dev/bank-fail — следующий запрос к банку вернёт ошибку */
  bankFail(code?: string): Promise<void>
}

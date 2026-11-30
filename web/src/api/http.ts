import { errorFromResponse, toApiError } from './errors'
import { readEventStream } from './sse'
import type { AgentApi } from './client'
import type { Account, AuditEntry, ConfirmResponse, DevCatalog } from './types'

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch (e) {
    throw toApiError(e)
  }
  if (!res.ok) throw await errorFromResponse(res)
  return (await res.json()) as T
}

export const httpApi: AgentApi = {
  async chat(req, onEvent, signal) {
    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify(req),
        signal,
      })
      if (!res.ok) throw await errorFromResponse(res)
      if (!res.body) throw toApiError(new TypeError('no body'))
      await readEventStream(res.body, onEvent)
    } catch (e) {
      throw toApiError(e)
    }
  },

  confirmPayment: (req) => json<ConfirmResponse>('/api/payments/confirm', { method: 'POST', body: JSON.stringify(req) }),

  getAccount: () => json<Account>('/api/account'),

  getAudit: () => json<AuditEntry[]>('/api/audit'),

  async resetDemo() {
    await json<{ status: string }>('/api/demo/reset', { method: 'POST' })
  },

  getScenarios: () => json<DevCatalog>('/api/dev/scenarios'),

  async bankFail(code = 'BANK_UNAVAILABLE') {
    await json<{ status: string }>('/api/dev/bank-fail', { method: 'POST', body: JSON.stringify({ code }) })
  },
}

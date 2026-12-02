// Клиент агента: same-origin /api, cookie-сессия (HttpOnly), поток событий через fetch + ReadableStream.

export type Locale = 'ru' | 'be' | 'en';

export interface ApiErrorBody { code: string; message: string; retry?: boolean; request_id?: string }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public retry = false) { super(message); }
}

export interface Session { client_id: number; locale: Locale; lang_tag: string }
export interface ClientItem { id: number; name: string; unp: string; type: string; accounts: number }
export interface Account { iban: string; accountNumber: string; balance: string; ledgerBalance: string; reserved: string; currency: { alphaCode: string } ; error?: string }
export interface DocStatus { id: number; name: string; businessDescription?: string; statusColor?: string }
export interface DocBrief {
  id: number; number: string; date: string; amount: string; currency: string; payee: string; payee_unp: string;
  payee_account: string; purpose: string; account: string; status: DocStatus; origin: string; stage?: string | null;
  favorite?: boolean; version: number; rule_id?: string | null; updated?: string; execute_at?: string | null;
}
export interface Overview {
  client: { id: number; name: string; unp: string; type: string; bank: string; address: string; chief: string };
  accounts: Account[]; to_sign: DocBrief[]; in_progress: DocBrief[]; recent: DocBrief[]; today: string;
}
export interface StatementLine { id: string; date: string; direction: 'in' | 'out'; amount: string; counterparty: string; unp: string | null; purpose: string; documentId: number | null; origin: string }
export interface Rule { id: string; counterparty_id: string; account: string; amount: string; purpose: string; interval: string; next_date: string; state: string; origin: string; counterparty?: string }
export interface ConvItem { id: string; title: string; state: string; updated: string }
export interface Meta { version: string; provider: string; model: string | null; ai_stopped: boolean; demo: boolean; confirmation: string; abs_delay_seconds: number; limits: { daily: string; anomaly: string } }
export interface AuditRow { seq: number; ts: string; kind: string; action: string; tool: string | null; request_id: string | null; endpoint: string | null; status: number | null; ms: number | null; result: string | null; run_id: string | null; conv_id: string | null; data: Record<string, unknown> }

// --- события агента v2 -----------------------------------------------------------------------
export interface Step { step_id: string; kind: string; title: string; summary: string; status: string; ref?: string; request_id?: string; ms?: number; detail?: string; checks?: { ok: boolean; text: string }[]; confidence?: { label: string; value: number }[] }
export interface Option { id: string; label: string }
export interface DocView {
  id: number; number: string; date: string; amount: string; currency: string; purpose: string; counterparty: string;
  counterparty_id?: string; unp: string; payee_account: string; payer_account: string; bank: string; bic: string;
  status_id: number; status: string; status_note?: string; received?: string; executed?: string; reference?: string;
  origin?: string; stage?: string; version?: number; source?: { ref?: string; request_id?: string; detail_ref?: string }; injection?: boolean;
  money_location?: string; timeline?: { label: string; state: string }[]; actions?: { kind: string; label: string; document_id?: number; choice?: string }[];
}
export interface ConfirmCard {
  sms_code?: string;
  document_id: number; number: string; version: number; document_hash: string; expires_at: string;
  payer: { account: string; currency: string }; payee: { name: string; unp: string; account: string; bank: string; bic: string };
  amount: string; currency: string; purpose: string; balance_now: string; balance_after: string; min_balance?: string | null;
  checks: { ok: boolean; text: string }[]; warnings: { kind: string; text: string }[];
  source_document?: { id: number; number: string; date: string } | null; conversation_id?: string;
}
export type AgentEvent = { type: string; id: string; ts: string; run_id: string; conversation_id: string; v: 2;[k: string]: unknown };

async function parse<T>(resp: Response): Promise<T> {
  let body: unknown = null;
  try { body = await resp.json(); } catch { /* пусто */ }
  if (!resp.ok) {
    const e = (body as { error?: ApiErrorBody })?.error;
    throw new ApiError(resp.status, e?.code || 'HTTP_' + resp.status, e?.message || 'Ошибка сервиса', !!e?.retry);
  }
  return body as T;
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> || {}) };
  let body = init.body;
  if (init.json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(init.json); }
  let resp: Response;
  try {
    resp = await fetch('/api' + path, { ...init, body, headers, credentials: 'same-origin' });
  } catch {
    throw new ApiError(0, 'NETWORK', 'Нет связи с сервером');
  }
  return parse<T>(resp);
}

export async function streamChat(body: { conversation_id?: string | null; message?: string; choice_id?: string | null; locale: Locale },
  onEvent: (e: AgentEvent) => void, signal?: AbortSignal): Promise<void> {
  let resp: Response;
  try {
    resp = await fetch('/api/chat', { method: 'POST', credentials: 'same-origin', signal,
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, 'NETWORK', 'Нет связи с сервером');
  }
  if (!resp.ok || !resp.body) await parse(resp);
  const reader = resp.body!.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  let gotDone = false;
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try { chunk = await reader.read(); } catch { break; }
    if (chunk.done) break;
    buf += decoder.decode(chunk.value, { stream: true });
    let i: number;
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const raw = buf.slice(0, i); buf = buf.slice(i + 2);
      const line = raw.split('\n').find(l => l.startsWith('data: '));
      if (!line) continue;
      try {
        const ev = JSON.parse(line.slice(6)) as AgentEvent;
        if (ev.type === 'done') gotDone = true;
        onEvent(ev);
      } catch { /* битая строка */ }
    }
  }
  if (!gotDone) throw new ApiError(0, 'STREAM_BROKEN', 'Поток прервался');
}

export const operatorApi = <T,>(path: string, token: string, init: RequestInit & { json?: unknown } = {}) =>
  api<T>('/operator' + path, { ...init, headers: { 'X-Operator-Token': token } });

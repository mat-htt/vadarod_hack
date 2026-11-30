export type Role = 'business_user' | 'admin';
export type Tone = 'success' | 'error' | 'info';
export type Action = 'confirm' | 'decline' | 'select' | 'cancel';
export type TaxMode = 'demo_income' | 'demo_profit';

export interface Account { id: string; name: string; iban: string; balance: number }
export interface Choice { id: string; name: string; unp: string; iban: string }
export interface Transaction { id: string; date: string; name: string; amount: number; category: string; purpose: string }
export interface Group { name: string; amount: number }
export interface Payment {
  id: string; status: 'draft' | 'executed' | 'failed'; total: number; reserve: number;
  reason?: string; total_after?: number; validation?: { balance_before: number; balance_after: number };
  items: (Omit<Choice, 'id'> & { amount: number; purpose: string; method: string })[];
}
export interface Reply {
  text: string; status?: Tone; created_at?: string; error?: { code: string; details: object };
  account?: Account; transactions?: Transaction[]; choices?: Choice[]; ranking?: Group[];
  chart?: Group[]; payment?: Payment; actionable?: boolean; warnings?: string[]; cancel?: boolean;
  calculation?: { label: string; formula: string; amount: number; note: string };
}
export type Message = Reply & { speaker: 'user' | 'assistant' };
export interface ChatResult { conversation_id: string; state: string; reply: Reply; user_timestamp?: string }
export interface History { conversation_id: string; state: string; messages: Message[] }
export interface Recent { id: string; state: string; updated: string; first: string | null }
export interface Session { role: Role; token: string; expires: string }
export interface Overview { accounts: Account[]; stopped: boolean; tax_mode: TaxMode; recent_transactions?: Transaction[] }
export interface Model { model: string; provider: string; prompt_version: string; routine_model: string }
export interface AuditRow {
  id: number; timestamp: string; conversation_id?: string; role: Role; state: string; tool: string;
  arguments: unknown; result: unknown; outcome: 'ok' | 'error'; decision: string; model_name: string;
  prompt_version: string; token_usage: Record<string, number>; idempotency_key: string; duration_ms?: number;
}
export interface AdminPayment {
  id: string; conversation_id: string; total: number; status: Payment['status'];
  reason?: string; created: string; reserve: number; total_after?: number;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code: string) { super(message); }
}

export async function request<T>(path: string, auth?: Session, body?: object, method = 'POST'): Promise<T> {
  const headers: Record<string, string> = {};
  if (auth) headers.Authorization = 'Bearer ' + auth.token;
  if (body) headers['Content-Type'] = 'application/json';
  try {
    const response = await fetch('/api' + path, {
      method: body ? method : 'GET', headers, body: body ? JSON.stringify(body) : undefined,
    });
    const json = await response.json();
    if (!response.ok) throw new ApiError(json.message || 'Запрос недоступен.', response.status, json.code);
    return json as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError('Связь с банком прервалась. Проверьте подключение и повторите.', 0, 'NETWORK');
  }
}

export function idempotencyKey() {
  return globalThis.crypto.randomUUID();
}

const amountFormat = new Intl.NumberFormat('ru-BY', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const amount = (cents: number) => amountFormat.format(cents / 100);
export const money = (cents: number) => amount(cents) + '\u00a0BYN';
export const operationTime = (date: string) => new Intl.DateTimeFormat('ru-BY', {
  timeZone: 'Europe/Minsk', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
}).format(new Date(date));
const clockFormat = new Intl.DateTimeFormat('ru-BY', { timeZone: 'Europe/Minsk', hour: '2-digit', minute: '2-digit' });
export const clockTime = (date: string) => clockFormat.format(new Date(date));
export const bankAccount = (iban: string) => (iban.match(/.{1,4}/g) || []).join(' ');

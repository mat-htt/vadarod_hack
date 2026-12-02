// Единая модель состояния: её читают и телефон, и desktop-панели — без дублирующих подтверждений.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  api, ApiError, streamChat, type AgentEvent, type ConfirmCard, type ConvItem, type Locale, type Meta, type Overview, type Session, type Step,
} from './api';
import { dict, LANG_TAG } from './i18n';

export type Tab = 'home' | 'documents' | 'assistant' | 'more';
export type Detail =
  | { kind: 'step'; step: Step; runId: string }
  | { kind: 'doc'; id: number }
  | { kind: 'explanation'; event: AgentEvent }
  | { kind: 'run'; runId: string }
  | null;

export interface Route { tab: Tab; docId?: number; convId?: string; sub?: string; operator?: boolean }

function parseHash(): Route {
  const parts = location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  if (parts[0] === 'operator') return { tab: 'home', operator: true };
  const tab = (['home', 'documents', 'assistant', 'more'].includes(parts[0]) ? parts[0] : 'home') as Tab;
  if (tab === 'documents' && parts[1]) return { tab, docId: Number(parts[1]) || undefined };
  if (tab === 'assistant' && parts[1]) return { tab, convId: parts[1] };
  if (tab === 'more' && parts[1]) return { tab, sub: parts[1] };
  return { tab };
}

export function routeHash(r: Route): string {
  if (r.operator) return '#/operator';
  if (r.tab === 'documents' && r.docId) return `#/documents/${r.docId}`;
  if (r.tab === 'assistant' && r.convId) return `#/assistant/${r.convId}`;
  if (r.tab === 'more' && r.sub) return `#/more/${r.sub}`;
  return `#/${r.tab}`;
}

interface Ctx {
  session?: Session; locale: Locale; t: ReturnType<typeof dict>; overview?: Overview; overviewError?: string; meta?: Meta;
  online: boolean; serviceOk: boolean; route: Route; go: (r: Partial<Route>) => void;
  conversations: ConvItem[]; convId?: string; events: AgentEvent[]; busy: boolean; chatError?: string;
  detail: Detail; setDetail: (d: Detail) => void; docsRev: number;
  setLocale: (l: Locale) => void; switchClient: (id: number) => Promise<void>; refresh: () => Promise<void>;
  send: (message: string, choice?: string | null) => Promise<void>; newChat: () => void; openChat: (id: string) => Promise<void>;
  confirm: (card: ConfirmCard) => Promise<{ ok: boolean; message: string }>; cancel: (card: ConfirmCard) => Promise<{ ok: boolean; message: string }>;
  reconnect: () => Promise<void>; bump: () => void;
}

const AppCtx = createContext<Ctx | null>(null);
export const useApp = () => useContext(AppCtx)!;

export function AppProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>();
  const [locale, setLocaleState] = useState<Locale>(() => (localStorage.getItem('sol62.locale') as Locale) || 'ru');
  const [overview, setOverview] = useState<Overview>();
  const [overviewError, setOverviewError] = useState<string>();
  const [meta, setMeta] = useState<Meta>();
  const [online, setOnline] = useState(navigator.onLine);
  const [serviceOk, setServiceOk] = useState(true);
  const [route, setRoute] = useState<Route>(parseHash);
  const [conversations, setConversations] = useState<ConvItem[]>([]);
  const [convId, setConvId] = useState<string>();
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [busy, setBusy] = useState(false);
  const [chatError, setChatError] = useState<string>();
  const [detail, setDetail] = useState<Detail>(null);
  const [docsRev, setDocsRev] = useState(0);
  const abort = useRef<AbortController | null>(null);
  const t = dict(locale);

  useEffect(() => { document.documentElement.lang = LANG_TAG[locale]; }, [locale]);
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false);
    const hash = () => setRoute(parseHash());
    addEventListener('online', on); addEventListener('offline', off); addEventListener('hashchange', hash);
    return () => { removeEventListener('online', on); removeEventListener('offline', off); removeEventListener('hashchange', hash); };
  }, []);

  const go = useCallback((r: Partial<Route>) => {
    const next = { ...parseHash(), docId: undefined, convId: undefined, sub: undefined, operator: false, ...r } as Route;
    const h = routeHash(next);
    if (location.hash !== h) location.hash = h; else setRoute(next);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [ov, convs, m] = await Promise.all([api<Overview>('/overview'), api<ConvItem[]>('/conversations'), api<Meta>('/meta')]);
      setOverview(ov); setConversations(convs); setMeta(m); setOverviewError(undefined); setServiceOk(true);
    } catch (e) {
      const err = e as ApiError;
      setOverviewError(err.message);
      if (err.code === 'NETWORK' || err.status >= 500) setServiceOk(false);
    }
  }, []);

  const loadConv = useCallback(async (id: string) => {
    try {
      const c = await api<{ id: string; events: AgentEvent[] }>(`/conversations/${id}`);
      setConvId(c.id); setEvents(c.events);
    } catch { setConvId(undefined); setEvents([]); }
  }, []);

  // старт: сессия → данные → чат из адреса или последний
  useEffect(() => {
    (async () => {
      try {
        let s = await api<Session>('/session');
        const stored = localStorage.getItem('sol62.locale') as Locale | null;
        if (stored && stored !== s.locale) s = await api<Session>('/session', { method: 'POST', json: { locale: stored } });
        setSession(s); setLocaleState(s.locale);
        await refresh();
        const r = parseHash();
        const remembered = localStorage.getItem('sol62.conv.' + s.client_id);
        if (r.convId) await loadConv(r.convId);
        else if (remembered) await loadConv(remembered);
      } catch (e) { setOverviewError((e as Error).message); setServiceOk(false); }
    })();
  }, [refresh, loadConv]);

  useEffect(() => { if (session && convId) localStorage.setItem('sol62.conv.' + session.client_id, convId); }, [session, convId]);
  useEffect(() => { if (route.convId && route.convId !== convId) void loadConv(route.convId); }, [route.convId, convId, loadConv]);

  // «принят ≠ исполнен»: пока есть документы в обработке, обновляем каждые 3 с
  useEffect(() => {
    if (!overview?.in_progress.length) return;
    const h = setInterval(() => { void refresh(); setDocsRev(v => v + 1); }, 3000);
    return () => clearInterval(h);
  }, [overview?.in_progress.length, refresh]);

  const setLocale = useCallback((l: Locale) => {
    setLocaleState(l); localStorage.setItem('sol62.locale', l);
    void api('/session', { method: 'POST', json: { locale: l } }).catch(() => undefined);
  }, []);

  const switchClient = useCallback(async (id: number) => {
    const s = await api<Session>('/session', { method: 'POST', json: { client_id: id, locale } });
    setSession(s); setEvents([]); setConvId(undefined); setDetail(null);
    await refresh();
    const remembered = localStorage.getItem('sol62.conv.' + id);
    if (remembered) await loadConv(remembered);
    setDocsRev(v => v + 1);
  }, [locale, refresh, loadConv]);

  const send = useCallback(async (message: string, choice?: string | null) => {
    if (!online) { setChatError(t.offline); return; }
    if (busy) return;
    setBusy(true); setChatError(undefined);
    const local: AgentEvent = { type: 'user', id: 'u' + Date.now(), ts: new Date().toISOString(), run_id: '', conversation_id: convId || '', v: 2, text: message, choice };
    setEvents(prev => [...prev, local]);
    abort.current = new AbortController();
    let cid = convId;
    try {
      await streamChat({ conversation_id: convId, message, choice_id: choice, locale }, ev => {
        if (!cid) { cid = ev.conversation_id; setConvId(cid); }
        setEvents(prev => ev.type === 'run' ? [...prev.filter(x => x.type !== 'user'), ev] : [...prev, ev]);
        if (ev.type === 'confirm_request' || ev.type === 'doc_card') setDocsRev(v => v + 1);
      }, abort.current.signal);
    } catch (e) {
      const err = e as ApiError;
      setChatError(err.code === 'STREAM_BROKEN' ? t.error + ': stream' : err.message);
    } finally {
      setBusy(false);
      if (cid) { await loadConv(cid); if (parseHash().tab === 'assistant') go({ tab: 'assistant', convId: cid }); }
      void refresh();
    }
  }, [online, busy, convId, locale, t, loadConv, refresh, go]);

  const newChat = useCallback(() => { setConvId(undefined); setEvents([]); setDetail(null); setChatError(undefined); go({ tab: 'assistant' }); }, [go]);
  const openChat = useCallback(async (id: string) => { await loadConv(id); go({ tab: 'assistant', convId: id }); }, [loadConv, go]);

  const payment = useCallback(async (path: string, card: ConfirmCard) => {
    if (!online) return { ok: false, message: t.offline };
    const conv = card.conversation_id || convId;
    try {
      const r = await api<{ message: string }>(path, { method: 'POST', json: {
        conversation_id: conv, document_id: card.document_id, version: card.version, document_hash: card.document_hash, sms_code: card.sms_code, locale } });
      return { ok: true, message: r.message };
    } catch (e) {
      return { ok: false, message: (e as ApiError).message };
    } finally {
      if (conv && conv === convId) await loadConv(conv);
      await refresh(); setDocsRev(v => v + 1);
    }
  }, [online, convId, locale, t, loadConv, refresh]);

  const reconnect = useCallback(async () => {
    setOnline(navigator.onLine);
    try {
      if (!session) setSession(await api<Session>('/session'));
      await refresh();
    } catch (e) { setOverviewError((e as Error).message); }
  }, [session, refresh]);

  const value = useMemo<Ctx>(() => ({
    session, locale, t, overview, overviewError, meta, online, serviceOk, route, go, conversations, convId, events, busy, chatError,
    detail, setDetail, docsRev, setLocale, switchClient, refresh, send, newChat, openChat,
    confirm: c => payment('/payments/confirm', c), cancel: c => payment('/payments/cancel', c), reconnect, bump: () => setDocsRev(v => v + 1),
  }), [session, locale, t, overview, overviewError, meta, online, serviceOk, route, go, conversations, convId, events, busy, chatError,
    detail, docsRev, setLocale, switchClient, refresh, send, newChat, openChat, payment, reconnect]);

  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

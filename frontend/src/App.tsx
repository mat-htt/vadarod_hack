import { Settings as SettingsIcon, Shield, Sparkles } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Admin } from './Admin';
import { Chat } from './Chat';
import { DetailsPanel, TracePanel } from './DetailsPanel';
import { DesktopIntro, DeviceFrame } from './DeviceFrame';
import { FiberBackdrop } from './FiberBackdrop';
import { Rules, type Rule, type RuleDraft } from './Rules';
import type { TaskActivity } from './TaskProgress';
import { CustomSelect, MobileSheet, Status } from './Ui';
import { HistoryList, Topbar, WorkspaceNavigation, type WorkspacePage } from './Workspace';
import {
  ApiError, idempotencyKey, money, request, type Action, type AdminPayment, type AuditRow,
  type ChatResult, type History, type Message, type Model, type Overview, type Recent, type Role, type Session, type TaxMode,
} from './api';

const taxOptions = [
  { value: 'demo_income', label: 'С выручки · 6%' },
  { value: 'demo_profit', label: 'С прибыли · 12%' },
] as const;

export function App() {
  const shell = useRef<HTMLDivElement>(null);
  const [session, setSession] = useState<Session>();
  const [overview, setOverview] = useState<Overview>();
  const [model, setModel] = useState<Model>();
  const [chatId, setChatId] = useState<string>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [state, setState] = useState('intent');
  const [recent, setRecent] = useState<Recent[]>([]);
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [traceByChat, setTraceByChat] = useState<{ id: string; rows: AuditRow[] }>();
  const [payments, setPayments] = useState<AdminPayment[]>([]);
  const [rules, setRules] = useState<Rule[]>([]);
  const [page, setPage] = useState<WorkspacePage>('chat');
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [busy, setBusy] = useState(true);
  const [activity, setActivity] = useState<TaskActivity>();
  const [error, setError] = useState('');
  const [retry, setRetry] = useState<(() => Promise<void>) | null>(null);
  const isAdmin = session?.role === 'admin';
  const account = overview?.accounts[0];

  async function run(operation: () => Promise<void>) {
    setBusy(true);
    setError('');
    setRetry(null);
    try { await operation(); }
    catch (value) {
      setError(value instanceof Error ? value.message : 'Не удалось завершить запрос.');
      if (value instanceof ApiError && value.code === 'NETWORK') setRetry(() => operation);
    } finally { setBusy(false); }
  }

  function applyHistory(role: Role, data?: History) {
    setChatId(data?.conversation_id);
    setMessages(data?.messages || []);
    setState(data?.state || 'intent');
    const key = 'vadarod-chat:' + role;
    if (data) localStorage.setItem(key, data.conversation_id);
    else localStorage.removeItem(key);
  }

  async function refresh(auth: Session) {
    const [current, history, activeRules] = await Promise.all([
      request<Overview>('/overview', auth), request<Recent[]>('/conversations', auth), request<Rule[]>('/rules', auth),
    ]);
    setOverview(current);
    setRecent(history);
    setRules(activeRules);
    if (auth.role === 'admin') {
      const [audit, last] = await Promise.all([
        request<AuditRow[]>('/admin/audit', auth), request<AdminPayment[]>('/admin/payments', auth),
      ]);
      setRows(audit);
      setPayments(last);
    }
  }

  async function switchRole(role: Role, key = idempotencyKey()) {
    const auth = await request<Session>('/session', undefined, { role, idempotency_key: key });
    const details = await request<Model>('/meta', auth);
    const remembered = localStorage.getItem('vadarod-chat:' + role);
    let history;
    if (remembered) {
      try { history = await request<History>('/conversations/' + remembered, auth); }
      catch (value) { if (!(value instanceof ApiError && value.status === 404)) throw value; }
    }
    await refresh(auth);
    if (role !== 'admin') { setRows([]); setPayments([]); }
    setModel(details);
    setSession(auth);
    localStorage.setItem('vadarod-role', role);
    applyHistory(role, history);
    setPage('chat');
    setDetailsOpen(false);
    setHistoryOpen(false);
  }

  useEffect(() => {
    void run(() => switchRole(localStorage.getItem('vadarod-role') === 'admin' ? 'admin' : 'business_user'));
    const viewport = window.visualViewport;
    if (!viewport) return;
    const fitViewport = () => {
      if (viewport.scale === 1) shell.current?.style.setProperty('--visible-height', Math.round(viewport.height) + 'px');
      else shell.current?.style.removeProperty('--visible-height');
    };
    fitViewport();
    viewport.addEventListener('resize', fitViewport);
    return () => viewport.removeEventListener('resize', fitViewport);
  }, []);

  useEffect(() => {
    if (session?.role !== 'admin' || !chatId) return;
    let active = true;
    void request<AuditRow[]>('/admin/audit?conversation_id=' + encodeURIComponent(chatId), session)
      .then((result) => { if (active) setTraceByChat({ id: chatId, rows: result }); })
      .catch(() => { if (active) setTraceByChat(undefined); });
    return () => { active = false; };
  }, [session, chatId, rows]);

  function newChat() {
    if (!session) return;
    applyHistory(session.role);
    setError('');
    setRetry(null);
    setPage('chat');
    setHistoryOpen(false);
  }

  async function openChat(id: string) {
    if (!session) return;
    applyHistory(session.role, await request<History>('/conversations/' + id, session));
    setPage('chat');
    setHistoryOpen(false);
  }

  function applyReply(auth: Session, result: ChatResult, text?: string) {
    const additions: Message[] = text ? [{ speaker: 'user', text, created_at: result.user_timestamp }] : [];
    additions.push({ speaker: 'assistant', ...result.reply });
    setMessages((old) => result.conversation_id === chatId ? [...old, ...additions] : additions);
    setChatId(result.conversation_id);
    setState(result.state);
    localStorage.setItem('vadarod-chat:' + auth.role, result.conversation_id);
    setPage('chat');
  }

  async function recoverUpdatedOverview(auth: Session) {
    try { await refresh(auth); }
    catch { setError('Ответ получен. Не удалось обновить сводку.'); }
  }

  function send(text: string) {
    if (!session || busy) return;
    const body = { message: text, conversation_id: chatId, idempotency_key: idempotencyKey() };
    void run(async () => {
      setActivity('request');
      try {
        const result = await request<ChatResult>('/chat', session, body);
        applyReply(session, result, text);
      } finally { setActivity(undefined); }
      await recoverUpdatedOverview(session);
    });
  }

  function act(action: Action, target: string) {
    if (!session || !chatId || busy) return;
    const body = { action, target, conversation_id: chatId, idempotency_key: idempotencyKey() };
    void run(async () => {
      setActivity('action');
      try {
        const result = await request<ChatResult>('/chat/action', session, body);
        applyReply(session, result);
      } finally { setActivity(undefined); }
      await recoverUpdatedOverview(session);
    });
  }

  function loadScenario(scenario: string) {
    if (!session) return;
    const body = { scenario, idempotency_key: idempotencyKey() };
    void run(async () => {
      const result = await request<ChatResult>('/admin/scenarios', session, body);
      await openChat(result.conversation_id);
      await recoverUpdatedOverview(session);
    });
  }

  function reset() {
    if (!session || !chatId) return;
    const body = { conversation_id: chatId, idempotency_key: idempotencyKey() };
    void run(async () => {
      await request('/admin/reset', session, body);
      setState('done');
      await recoverUpdatedOverview(session);
    });
  }

  function toggle() {
    if (!session) return;
    const body = { stopped: !overview?.stopped, idempotency_key: idempotencyKey() };
    void run(async () => {
      await request('/admin/stop', session, body, 'PUT');
      await recoverUpdatedOverview(session);
    });
  }

  function changeTax(tax_mode: TaxMode) {
    if (!session) return;
    const body = { tax_mode, idempotency_key: idempotencyKey() };
    void run(async () => {
      await request('/settings/tax', session, body, 'PUT');
      await recoverUpdatedOverview(session);
    });
  }

  function createRule(rule: RuleDraft) {
    if (!session) return;
    const body = { ...rule, idempotency_key: idempotencyKey() };
    void run(async () => {
      await request('/rules', session, body);
      await recoverUpdatedOverview(session);
    });
  }

  function updateRule(rule_id: string, action: 'activate' | 'pause') {
    if (!session) return;
    const body = { rule_id, action, idempotency_key: idempotencyKey() };
    void run(async () => {
      await request('/rules/action', session, body);
      await recoverUpdatedOverview(session);
    });
  }

  function navigate(to: WorkspacePage) {
    setPage(to);
    setError('');
    setHistoryOpen(false);
    setRetry(null);
  }

  const traceRows = !chatId ? rows : traceByChat?.id === chatId ? traceByChat.rows : rows.filter((row) => row.conversation_id === chatId);
  const lastReply = page === 'chat' ? messages.findLast((item) => item.speaker === 'assistant') : undefined;
  const lastPayment = activity === 'request' ? undefined
    : lastReply?.payment ?? (page === 'chat' && state === 'confirm' ? messages.findLast((item) => item.actionable)?.payment : undefined);
  const pendingPayment = state === 'confirm' && lastPayment?.status === 'draft';
  const title = page === 'chat' ? 'AI-ассистент' : page === 'settings' ? 'Настройки' : 'Администрирование';
  const details = isAdmin
    ? <TracePanel rows={traceRows} model={model} busy={busy} refresh={() => session && void run(() => refresh(session))} />
    : <DetailsPanel account={account} transactions={overview?.recent_transactions || []} payment={lastPayment}
      pending={pendingPayment} busy={busy} state={page === 'chat' ? state : 'intent'} activity={activity}
      reply={activity === 'request' ? undefined : lastReply}
      showStatement={() => { setDetailsOpen(false); send('Покажи выписку за неделю'); }} />;

  return <div className="app-shell" ref={shell}>
    <FiberBackdrop />
    <div className="workspace">
      <DesktopIntro />
      <DeviceFrame>
        <Topbar role={session?.role || 'business_user'} busy={busy} ready={!!session}
          newChat={newChat} home={() => navigate('chat')}
          changeRole={(role) => { const key = idempotencyKey(); void run(() => switchRole(role, key)); }} />
        <main className="main-panel">
          <header className="panel-heading">
            <div><span className="panel-icon">{page === 'chat' ? <Sparkles size={18} /> : page === 'admin' ? <Shield size={18} /> : <SettingsIcon size={18} />}</span>
              <div>{page === 'admin' ? <strong>{title}</strong> : <h1>{title}</h1>}</div></div>
            {overview?.stopped && <Status tone="info">ИИ остановлен</Status>}
            {!isAdmin && account && <button type="button" className="mobile-balance"
              aria-label="Открыть остаток по счёту" onClick={() => setDetailsOpen(true)}>{money(account.balance)}</button>}
          </header>
          {retry && <button type="button" className="button secondary retry-button" onClick={() => void run(retry)}>Повторить запрос</button>}
          {page === 'chat' && <Chat messages={messages} error={error} busy={busy} stopped={!!overview?.stopped}
            state={state} conversationId={chatId} send={send} act={act} />}
          {page === 'admin' && isAdmin && <Admin model={model} rows={rows} payments={payments} stopped={!!overview?.stopped}
            busy={busy} error={error} canReset={!!chatId} toggle={toggle} run={loadScenario} reset={reset}
            refresh={() => session && void run(() => refresh(session))} />}
          {page === 'settings' && <div className="admin-column settings-column">
            {error && <div className="chat-alert" role="alert"><Status tone="error" />{error}</div>}
            <section className="admin-card tax-card">
              <div><h2>Тип расчёта налога</h2>
                <p>Выберите формулу, которая будет показана в ответе за квартал.</p></div>
              <CustomSelect<TaxMode> className="tax-select" label="Тип расчёта налога" options={taxOptions}
                value={overview?.tax_mode || 'demo_income'} disabled={busy} onChange={changeTax} />
            </section>
            <Rules rules={rules} busy={busy} create={createRule} update={updateRule} open={(id) => void run(() => openChat(id))} />
          </div>}
        </main>
        <WorkspaceNavigation page={page} isAdmin={isAdmin} historyOpen={historyOpen} detailsOpen={detailsOpen}
          openHistory={() => setHistoryOpen(true)} openDetails={() => setDetailsOpen(true)} navigate={navigate} />
        <MobileSheet open={historyOpen} label="История диалогов" close={() => setHistoryOpen(false)}>
          <HistoryList busy={busy} disabled={!session} recent={recent} chatId={chatId}
            newChat={newChat} openChat={(id) => void run(() => openChat(id))} />
        </MobileSheet>
        <MobileSheet open={detailsOpen} label={isAdmin ? 'Трассировка' : 'Сведения о счёте'}
          close={() => setDetailsOpen(false)}>{details}</MobileSheet>
      </DeviceFrame>
      <aside className="rail demo-rail" aria-hidden={detailsOpen || historyOpen ? true : undefined}
        aria-label={isAdmin ? 'Трассировка' : 'Сведения о счёте'}>
        <div className="rail-scroll">{details}</div>
      </aside>
    </div>
  </div>;
}

import { Settings as SettingsIcon, Shield, Sparkles } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Admin } from './Admin';
import { Chat } from './Chat';
import { DetailsPanel, TracePanel } from './DetailsPanel';
import { FiberBackdrop } from './FiberBackdrop';
import { Rules, type Rule, type RuleDraft } from './Rules';
import type { TaskActivity } from './TaskProgress';
import { CustomSelect, MobileSheet, Status, useCompactLayout } from './Ui';
import { NavigationDock, Sidebar, Topbar, type WorkspacePage } from './Workspace';
import {
  ApiError, idempotencyKey, money, request, type Action, type AdminPayment, type AuditRow,
  type ChatResult, type History, type Message, type Model, type Overview, type Recent, type Role, type Session, type TaxMode,
} from './api';

const taxOptions = [
  { value: 'demo_income', label: 'С выручки · 6%' },
  { value: 'demo_profit', label: 'С прибыли · 12%' },
] as const;

export function App() {
  const compact = useCompactLayout();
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
  const [menu, setMenu] = useState(false);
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
    setMenu(false);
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
    if (!compact) { setMenu(false); setDetailsOpen(false); }
  }, [compact]);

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
    setMenu(false);
  }

  async function openChat(id: string) {
    if (!session) return;
    applyHistory(session.role, await request<History>('/conversations/' + id, session));
    setPage('chat');
    setMenu(false);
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
    setMenu(false);
    setRetry(null);
  }

  const traceRows = !chatId ? rows : traceByChat?.id === chatId ? traceByChat.rows : rows.filter((row) => row.conversation_id === chatId);
  const lastReply = page === 'chat' ? messages.findLast((item) => item.speaker === 'assistant') : undefined;
  const lastPayment = activity === 'request' ? undefined
    : lastReply?.payment ?? (page === 'chat' && state === 'confirm' ? messages.findLast((item) => item.actionable)?.payment : undefined);
  const pendingPayment = state === 'confirm' && lastPayment?.status === 'draft';
  const title = page === 'chat' ? 'AI-ассистент' : page === 'settings' ? 'Настройки' : 'Администрирование';
  const sidebar = <Sidebar page={page} isAdmin={isAdmin} busy={busy} disabled={!session} recent={recent} chatId={chatId}
    newChat={newChat} navigate={navigate} openChat={(id) => void run(() => openChat(id))} historyOnly={!compact} />;
  const details = isAdmin
    ? <TracePanel rows={traceRows} model={model} busy={busy} refresh={() => session && void run(() => refresh(session))} />
    : <DetailsPanel account={account} transactions={overview?.recent_transactions || []} payment={lastPayment}
      pending={pendingPayment} busy={busy} state={page === 'chat' ? state : 'intent'} activity={activity}
      reply={activity === 'request' ? undefined : lastReply}
      showStatement={() => { setDetailsOpen(false); send('Покажи выписку за неделю'); }} />;

  return <div className="app-shell" ref={shell}>
    <FiberBackdrop />
    <Topbar compact={compact} role={session?.role || 'business_user'} busy={busy} menuOpen={menu} detailsOpen={detailsOpen}
      openMenu={() => setMenu(true)} openDetails={() => setDetailsOpen(true)} home={() => navigate('chat')}
      changeRole={(role) => { const key = idempotencyKey(); void run(() => switchRole(role, key)); }} />
    <div className="workspace">
      <MobileSheet open={menu} label={compact ? 'Рабочее пространство' : 'История диалогов'}
        edge="right" close={() => setMenu(false)}>{sidebar}</MobileSheet>
      <main className="main-panel">
        <header className="panel-heading">
          <div><span className="panel-icon">{page === 'chat' ? <Sparkles size={18} /> : page === 'admin' ? <Shield size={18} /> : <SettingsIcon size={18} />}</span>
            <div>{page === 'chat' ? <h1>{title}</h1> : <strong>{title}</strong>}</div></div>
          {overview?.stopped && <Status tone="info">ИИ остановлен</Status>}
          {compact && !isAdmin && account && <button type="button" className="mobile-balance"
            aria-label="Открыть остаток по счёту" onClick={() => setDetailsOpen(true)}>{money(account.balance)}</button>}
        </header>
        {retry && <button type="button" className="button secondary retry-button" onClick={() => void run(retry)}>Повторить запрос</button>}
        {page === 'chat' && <Chat messages={messages} error={error} busy={busy} stopped={!!overview?.stopped}
          state={state} conversationId={chatId} send={send} act={act} />}
        {page === 'admin' && isAdmin && <Admin model={model} rows={rows} payments={payments} stopped={!!overview?.stopped}
          busy={busy} error={error} canReset={!!chatId} toggle={toggle} run={loadScenario} reset={reset}
          refresh={() => session && void run(() => refresh(session))} />}
        {page === 'settings' && <section className="admin-column">
          <header className="page-heading"><SettingsIcon size={25} /><div><h1>Настройки</h1><p>Параметры расчётов в демонстрационном банке.</p></div></header>
          {error && <div className="chat-alert" role="alert"><Status tone="error" />{error}</div>}
          <section className="admin-card">
            <h2>Тип расчёта налога</h2>
            <p>Выберите формулу, которая будет показана в ответе за квартал.</p>
            <CustomSelect<TaxMode> className="tax-select mt-3" label="Тип расчёта налога" options={taxOptions}
              value={overview?.tax_mode || 'demo_income'} disabled={busy} onChange={changeTax} />
          </section>
          <Rules rules={rules} busy={busy} create={createRule} update={updateRule} open={(id) => void run(() => openChat(id))} />
        </section>}
      </main>
      {compact ? <MobileSheet open={detailsOpen} label={isAdmin ? 'Трассировка' : 'Сведения о счёте'}
        close={() => setDetailsOpen(false)}>{details}</MobileSheet>
        : <aside className={'rail ' + (isAdmin ? 'trace-desktop' : 'account-rail')}
          aria-label={isAdmin ? 'Трассировка' : 'Сведения о счёте'}>{details}</aside>}
      {!compact && <NavigationDock page={page} isAdmin={isAdmin} disabled={busy || !session} historyOpen={menu}
        openHistory={() => setMenu(true)} newChat={newChat} navigate={navigate} />}
    </div>
  </div>;
}

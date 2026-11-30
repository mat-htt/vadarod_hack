import {
  Activity, ChevronDown, ChevronRight, CircleHelp, CreditCard, FlaskConical, Menu, MessageSquare, Plus,
  Settings as SettingsIcon, Shield, Sparkles, UserRound, Wallet, X,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Admin, Trace } from './Admin';
import { Chat, Status } from './Chat';
import { Rules, type Rule, type RuleDraft } from './Rules';
import {
  ApiError, amount, bankAccount, idempotencyKey, request, type Action, type AdminPayment, type AuditRow,
  type ChatResult, type History, type Message, type Model, type Overview, type Recent, type Role, type Session, type TaxMode,
} from './api';

type Page = 'chat' | 'admin' | 'settings';

function recentTitle(item: Recent) {
  try { return (JSON.parse(item.first || '{}') as { text?: string }).text || 'Диалог'; }
  catch { return 'Диалог'; }
}

export function App() {
  const [session, setSession] = useState<Session>();
  const [overview, setOverview] = useState<Overview>();
  const [model, setModel] = useState<Model>();
  const [chatId, setChatId] = useState<string>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [state, setState] = useState('intent');
  const [recent, setRecent] = useState<Recent[]>([]);
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [payments, setPayments] = useState<AdminPayment[]>([]);
  const [rules, setRules] = useState<Rule[]>([]);
  const [page, setPage] = useState<Page>('chat');
  const [trace, setTrace] = useState(false);
  const [menu, setMenu] = useState(false);
  const [roleMenu, setRoleMenu] = useState(false);
  const [busy, setBusy] = useState(true);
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
    setTrace(false);
    setMenu(false);
    setRoleMenu(false);
  }

  useEffect(() => {
    void run(() => switchRole(localStorage.getItem('vadarod-role') === 'admin' ? 'admin' : 'business_user'));
    function closeMenu(event: KeyboardEvent) {
      if (event.key === 'Escape') { setMenu(false); setRoleMenu(false); }
    }
    window.addEventListener('keydown', closeMenu);
    return () => window.removeEventListener('keydown', closeMenu);
  }, []);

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
    const additions: Message[] = text ? [{ speaker: 'user', text }] : [];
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
      const result = await request<ChatResult>('/chat', session, body);
      applyReply(session, result, text);
      await recoverUpdatedOverview(session);
    });
  }

  function act(action: Action, target: string) {
    if (!session || !chatId || busy) return;
    const body = { action, target, conversation_id: chatId, idempotency_key: idempotencyKey() };
    void run(async () => {
      const result = await request<ChatResult>('/chat/action', session, body);
      applyReply(session, result);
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

  function navigate(to: Page) {
    setPage(to);
    setError('');
    setMenu(false);
    setRetry(null);
  }

  const traceRow = chatId ? rows.filter((row) => row.conversation_id === chatId) : rows;

  return <div className="app-shell">
    <header className="topbar">
      <div className="topbar-start">
        <button className="icon-button mobile-nav-toggle" type="button" onClick={() => setMenu(!menu)}
          aria-expanded={menu} aria-controls="workspace-nav" aria-label="Меню">{menu ? <X size={21} /> : <Menu size={21} />}</button>
        <button className="brand" type="button" onClick={() => navigate('chat')}>
          <span className="brand-symbol" aria-hidden="true"><i /><i /><i /></span><strong>vadarod<span>.</span></strong>
        </button>
        <span className="topbar-divider" /><span className="bank-label">Бизнес-банк</span>
      </div>
      <div className="topbar-end">
        <span className="environment"><FlaskConical size={14} />Демо-режим</span>
        {isAdmin && <button className="icon-button trace-top" type="button" aria-label="Открыть трассировку"
          aria-pressed={trace} onClick={() => setTrace(!trace)}><Activity size={20} /></button>}
        <div className="role-picker">
          <button type="button" className="role-button" aria-expanded={roleMenu} aria-label="Переключить роль"
            onClick={() => setRoleMenu(!roleMenu)} disabled={busy}>
            {isAdmin ? <Shield size={17} /> : <UserRound size={17} />}
            <span>{isAdmin ? 'Администратор' : 'Предприниматель'}</span><ChevronDown size={15} />
          </button>
          {roleMenu && <div className="role-options">
            {([['business_user', 'Предприниматель'], ['admin', 'Администратор']] as const).map(([role, label]) =>
              <button type="button" key={role} aria-pressed={session?.role === role} onClick={() => {
                if (session?.role === role) { setRoleMenu(false); return; }
                const key = idempotencyKey();
                void run(() => switchRole(role, key));
              }}>{role === 'admin' ? <Shield size={16} /> : <UserRound size={16} />}{label}</button>)}
          </div>}
        </div>
      </div>
    </header>
    <div className={'workspace ' + (isAdmin && trace ? 'trace-open' : '')}>
      {menu && <button type="button" className="mobile-backdrop" aria-label="Закрыть меню" onClick={() => setMenu(false)} />}
      <nav className={'sidebar ' + (menu ? 'menu-open' : '')} id="workspace-nav" aria-label="Рабочее пространство">
        <button type="button" className="button primary new-chat" onClick={newChat} disabled={busy || !session}><Plus size={19} />Новый диалог</button>
        <div className="nav-section">
          <h2>Рабочее пространство</h2>
          <button type="button" className="nav-item" aria-current={page === 'chat' ? 'page' : undefined}
            onClick={() => navigate('chat')}><MessageSquare size={18} />AI-ассистент</button>
          <button type="button" className="nav-item" aria-current={page === 'settings' ? 'page' : undefined}
            onClick={() => navigate('settings')}><SettingsIcon size={18} />Настройки</button>
          {isAdmin && <button type="button" className="nav-item" aria-current={page === 'admin' ? 'page' : undefined}
            onClick={() => navigate('admin')}><Shield size={18} />Администрирование</button>}
        </div>
        <div className="nav-section recent">
          <h2>Недавние диалоги</h2>
          {!recent.length && <p>Здесь появится история запросов.</p>}
          {recent.map((item) => <button key={item.id} type="button" title={recentTitle(item)} disabled={busy}
            className="recent-item" aria-current={chatId === item.id && page === 'chat' ? 'true' : undefined}
            onClick={() => void run(() => openChat(item.id))}><MessageSquare size={15} /><span>{recentTitle(item)}</span></button>)}
        </div>
        <div className="sidebar-bottom"><CircleHelp size={16} /><span>Демо-данные бизнес-банка</span></div>
      </nav>
      <main className="main-panel">
        <div className="panel-heading">
          <div><span className="panel-icon"><Sparkles size={16} /></span><strong>{page === 'chat' ? 'AI-ассистент' : page === 'settings' ? 'Настройки' : 'Режим администратора'}</strong></div>
          {overview?.stopped && <Status tone="info">ИИ остановлен</Status>}
          <span className="mobile-balance">{account ? amount(account.balance) + ' BYN' : ''}</span>
        </div>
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
            <div className="admin-buttons tax-options" role="group" aria-label="Тип расчёта налога">
              {([['demo_income', 'С выручки · 6%'], ['demo_profit', 'С прибыли · 12%']] as const)
                .map(([value, label]) => <button type="button" className="button secondary" disabled={busy} key={value}
                  aria-pressed={overview?.tax_mode === value} onClick={() => changeTax(value)}>{label}</button>)}
            </div>
          </section>
          <Rules rules={rules} busy={busy} create={createRule} update={updateRule} open={(id) => void run(() => openChat(id))} />
        </section>}
      </main>
      {isAdmin && <Trace open={trace} rows={traceRow} model={model} loading={busy} close={() => setTrace(false)}
        refresh={() => session && void run(() => refresh(session))} />}
      {!(isAdmin && trace) && <aside className="rail account-rail" aria-label="Сведения о счёте">
        <div className="rail-heading"><div><Wallet size={19} /><h2>Бизнес-счёт</h2></div></div>
        <div className="account-card">
          <div className="account-card-heading"><span className="account-icon"><CreditCard size={19} /></span><span>Расчётный счёт</span></div>
          <p>Доступный остаток</p>
          <div className="balance">{account ? amount(account.balance) : '—'} <small>BYN</small></div>
          {account && <div className="account-number" title={bankAccount(account.iban)}>•••• {account.iban.slice(-4)}</div>}
        </div>
        <button type="button" className="rail-link" disabled={busy} onClick={() => send('Покажи выписку за неделю')}>
          <Activity size={17} /><span>Последние операции</span><ChevronRight size={17} />
        </button>
      </aside>}
    </div>
  </div>;
}

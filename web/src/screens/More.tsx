import { BookOpen, Briefcase, ChevronRight, CreditCard, Download, FileCheck, Globe2, Landmark, Repeat, Shield, Store, User, Users, Wallet } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, type AuditRow, type ClientItem, type Locale, type Rule } from '../api';
import { fmtDate, fmtMoney, fmtTime, LANG_NAME } from '../i18n';
import { useApp } from '../state';
import { Empty, ErrorBox, Loading, Row, Sheet } from '../ui/kit';

const PRODUCTS = [
  { icon: CreditCard, ru: 'Бизнес-карта', be: 'Бізнес-картка', en: 'Business card' },
  { icon: Wallet, ru: 'Депозит для бизнеса', be: 'Дэпазіт для бізнесу', en: 'Business deposit' },
  { icon: Landmark, ru: 'Кредит / заявка', be: 'Крэдыт / заяўка', en: 'Loan application' },
  { icon: Store, ru: 'Эквайринг', be: 'Эквайрынг', en: 'Acquiring' },
  { icon: Users, ru: 'Зарплатный проект', be: 'Зарплатны праект', en: 'Payroll project' },
  { icon: Briefcase, ru: 'Пакет услуг', be: 'Пакет паслуг', en: 'Service package' },
  { icon: FileCheck, ru: 'Справки и выписки', be: 'Даведкі і выпіскі', en: 'Certificates' },
  { icon: Shield, ru: 'Проверка контрагента', be: 'Праверка контрагента', en: 'Counterparty check' },
];

function Products() {
  const { t, locale } = useApp();
  const [sent, setSent] = useState<string>();
  return (
    <div className="grid-products">
      {PRODUCTS.map(p => (
        <div key={p.en} className="product">
          <p.icon size={22} aria-hidden="true" />
          <b>{p[locale]}</b>
          <small>{t.available_soon}</small>
          <button className="btn btn-ghost sm" onClick={() => setSent(p[locale])}>{t.apply}</button>
        </div>
      ))}
      {sent && <p className="hint ok" role="status">{sent}: {t.demo} — {t.confirmHint}</p>}
    </div>
  );
}

function Rules() {
  const { t, locale, online, docsRev, bump } = useApp();
  const [rules, setRules] = useState<Rule[]>();
  const [err, setErr] = useState<string>();
  const load = () => api<Rule[]>('/rules').then(setRules).catch(e => setErr((e as Error).message));
  useEffect(() => { void load(); }, [docsRev]);
  const act = async (id: string, action: string) => {
    try { await api(`/rules/${id}`, { method: 'POST', json: { action } }); } catch (e) { setErr((e as Error).message); }
    bump(); void load();
  };
  if (err) return <ErrorBox text={err} />;
  if (!rules) return <Loading />;
  if (!rules.length) return <Empty />;
  return <>{rules.map(r => (
    <div key={r.id} className="card rule">
      <header className="card-head"><div><b>{r.counterparty || r.counterparty_id}</b><small>{t[r.interval as 'monthly'] || r.interval} · {t.next} {fmtDate(r.next_date, locale)} · {r.state}</small></div><span className="amount">{fmtMoney(r.amount, locale)}</span></header>
      <p className="purpose">{r.purpose}</p>
      <div className="actions">
        {r.state !== 'active' && <button className="btn btn-primary sm" disabled={!online} onClick={() => void act(r.id, 'activate')}>{r.state === 'paused' ? t.resume : t.activate}</button>}
        {r.state === 'active' && <button className="btn btn-ghost sm" disabled={!online} onClick={() => void act(r.id, 'pause')}>{t.pause}</button>}
      </div>
    </div>
  ))}</>;
}

function Audit() {
  const { locale, t } = useApp();
  const [rows, setRows] = useState<AuditRow[]>();
  useEffect(() => { api<AuditRow[]>('/audit').then(setRows).catch(() => setRows([])); }, []);
  if (!rows) return <Loading />;
  return (
    <>
      <a className="btn btn-ghost sm" href="/api/audit/export" download><Download size={15} aria-hidden="true" />{t.exportJsonl}</a>
      <ol className="audit">{rows.slice(0, 80).map(r => (
        <li key={r.seq}><time>{fmtTime(r.ts, locale)}</time><span className={`kind k-${r.kind}`}>{r.kind}</span><span>{r.action}{r.endpoint ? ' · ' + r.endpoint : ''}{r.status ? ' · ' + r.status : ''}{r.ms != null ? ` · ${r.ms} ms` : ''}</span></li>
      ))}</ol>
    </>
  );
}

function Profile() {
  const { t, locale, setLocale, overview, switchClient, session, meta } = useApp();
  const [clients, setClients] = useState<ClientItem[]>();
  useEffect(() => { api<ClientItem[]>('/clients').then(setClients).catch(() => setClients([])); }, []);
  return (
    <>
      <h3>{t.language}</h3>
      <div className="lang-list" role="radiogroup" aria-label={t.language}>
        {(['be', 'ru', 'en'] as Locale[]).map(l => (
          <button key={l} role="radio" aria-checked={locale === l} className={locale === l ? 'on' : ''} onClick={() => setLocale(l)} lang={l}>{LANG_NAME[l]}</button>
        ))}
      </div>
      <h3>{t.profile}</h3>
      {overview && <>
        <Row label={overview.client.type} value={overview.client.name} />
        <Row label={t.unp} value={overview.client.unp} mono />
        <Row label={t.bank} value={overview.client.bank} />
      </>}
      <h3>{t.switchClient}</h3>
      {!clients ? <Loading /> : (
        <select className="select" value={session?.client_id} onChange={e => void switchClient(Number(e.target.value))} aria-label={t.switchClient}>
          {clients.map(c => <option key={c.id} value={c.id}>{c.name.replace('Индивидуальный предприниматель', 'ИП')} · {c.accounts}</option>)}
        </select>
      )}
      <p className="hint">{t.demoNote}. AI: {meta?.provider}{meta?.model ? ' · ' + meta.model : ''}. {meta?.confirmation}</p>
    </>
  );
}

function Help() {
  const { locale } = useApp();
  const items = {
    ru: [['Принят ≠ исполнен', 'Принятый банком платёж резервирует деньги; списание происходит, когда АБС исполнит документ.'], ['Демо-подтверждение', 'Имитация подписи: без ЭЦП и SMS. Отправка только кнопкой.'], ['Почему?', 'Спросите ассистента «почему?» — он покажет источники, формулу и допущения.']],
    be: [['Прыняты ≠ выкананы', 'Прыняты банкам плацёж рэзервуе грошы; спісанне — калі АБС выканае дакумент.'], ['Дэма-пацвярджэнне', 'Імітацыя подпісу: без ЭЛП і SMS.'], ['Чаму?', 'Спытайце асістэнта «чаму?».']],
    en: [['Accepted ≠ executed', 'An accepted payment reserves money; it is debited when the core system executes it.'], ['Demo confirmation', 'Simulated signature — no digital key or SMS. Sent only by the button.'], ['Why?', 'Ask the assistant “why?” to see sources, formula and assumptions.']],
  }[locale];
  return <dl className="help">{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

export function More() {
  const { t, route, go } = useApp();
  const sections = [
    { id: 'products', icon: Store, label: t.products, body: <Products /> },
    { id: 'profile', icon: User, label: `${t.profile} · ${t.settings}`, body: <Profile /> },
    { id: 'language', icon: Globe2, label: t.language, body: <Profile /> },
    { id: 'rules', icon: Repeat, label: t.rules, body: <Rules /> },
    { id: 'audit', icon: FileCheck, label: t.audit, body: <Audit /> },
    { id: 'help', icon: BookOpen, label: t.help, body: <Help /> },
  ];
  const open = sections.find(s => s.id === route.sub);
  return (
    <div className="screen more">
      <header className="screen-head"><h1>{t.more}</h1></header>
      <nav className="menu">
        {sections.map(s => (
          <button key={s.id} onClick={() => go({ tab: 'more', sub: s.id })}><s.icon size={20} aria-hidden="true" /><span>{s.label}</span><ChevronRight size={18} aria-hidden="true" /></button>
        ))}
        <a href="#/operator" className="op-link"><Shield size={20} aria-hidden="true" /><span>{t.operator}</span><ChevronRight size={18} aria-hidden="true" /></a>
      </nav>
      <Sheet open={!!open} title={open?.label || ''} onClose={() => go({ tab: 'more' })}>{open?.body}</Sheet>
    </div>
  );
}

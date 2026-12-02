import { Bookmark, BookOpen, ChevronRight, Download, FileCheck, Globe2, Repeat, Shield, User } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, type AuditRow, type ClientItem, type Locale, type Rule } from '../api';
import { fmtDate, fmtMoney, fmtTime, LANG_NAME } from '../i18n';
import { useApp } from '../state';
import { PaymentTemplates } from "../ui/PaymentTemplates";
import { ErrorBox, Loading, Row, Sheet } from '../ui/kit';

function Rules() {
  const { t, locale, online, docsRev, bump } = useApp();
  const [parties,setParties] = useState<{counterparty_id:string;name:string}[]>([]);
  useEffect(() => { api<typeof parties>('/counterparties').then(setParties).catch(e => setErr(e.message)); }, []);
  const [message,setMessage] = useState('');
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
  const save = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form=e.currentTarget;
    const values=Object.fromEntries(new FormData(form));
    try { await api('/rules',{method:'POST',json:{...values,dependsOn:values.dependsOn || null}});
      form.reset(); setMessage('Правило сохранено. Включите его, когда будете готовы.'); await load();
    } catch (error) { setMessage((error as Error).message); }
  };
  return <><form className="card rule-config" onSubmit={save}>
    <h3>Новое правило</h3><p>В выбранный день появится черновик. Каждый платёж подписывается отдельно.</p>
    <label>Получатель<select required name="counterpartyId" defaultValue=""><option disabled value="">Выберите из справочника</option>{parties.map(p=><option key={p.counterparty_id} value={p.counterparty_id}>{p.name}</option>)}</select></label>
    <label>Сумма, BYN<input required type="number" step=".01" min=".01" name="amount"/></label>
    <label>Назначение<input required maxLength={200} name="purpose"/></label>
    <label>Первый запуск<input required type="date" name="startDate"/></label>
    <label>Повтор<select name="interval"><option value="monthly">{t.monthly}</option><option value="weekly">{t.weekly}</option></select></label>
    <label>Создать после исполнения<select name="dependsOn"><option value="">Самостоятельный платёж</option>{rules.map(r=><option key={r.id} value={r.id}>{r.purpose} · {r.next_date}</option>)}</select></label>
    <button className="btn btn-primary" disabled={!online}>Сохранить правило</button><p role="status">{message}</p></form>{rules.map(r => (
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

function Language() {
  const { t, locale, setLocale } = useApp();
  return <>
      <h3>{t.language}</h3>
      <div className="lang-list" role="radiogroup" aria-label={t.language}>
        {(['be', 'ru', 'en'] as Locale[]).map(l => (
          <button key={l} role="radio" aria-checked={locale === l} className={locale === l ? 'on' : ''} onClick={() => setLocale(l)} lang={l}>{LANG_NAME[l]}</button>
        ))}
      </div>
  </>;
}

function Profile() {
  const { t, overview, switchClient, session, meta } = useApp();
  const [clients, setClients] = useState<ClientItem[]>();
  useEffect(() => { api<ClientItem[]>('/clients').then(setClients).catch(() => setClients([])); }, []);
  return (
    <>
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
    ru: [['Принят ≠ исполнен', 'Принятый банком платёж резервирует деньги; списание происходит, когда АБС исполнит документ.'], ['Демо-подтверждение', 'Получите код в демо-сообщении, введите его и нажмите кнопку подтверждения.'], ['Почему?', 'Спросите ассистента «почему?» — он покажет источники, формулу и допущения.']],
    be: [['Прыняты ≠ выкананы', 'Прыняты банкам плацёж рэзервуе грошы; спісанне — калі АБС выканае дакумент.'], ['Дэма-пацвярджэнне', 'Увядзіце код з дэма-паведамлення і пацвердзіце плацёж.'], ['Чаму?', 'Спытайце асістэнта «чаму?».']],
    en: [['Accepted ≠ executed', 'An accepted payment reserves money; it is debited when the core system executes it.'], ['Demo confirmation', 'Enter the code from the demo message, then confirm the payment.'], ['Why?', 'Ask the assistant “why?” to see sources, formula and assumptions.']],
  }[locale];
  return <dl className="help">{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

export function More() {
  const { t, route, go, locale } = useApp();
  const sections = [
    { id: 'profile', icon: User, label: `${t.profile} · ${t.settings}`, body: <Profile /> },
    { id: 'language', icon: Globe2, label: t.language, body: <Language /> },
    { id: 'templates', icon: Bookmark, label: {ru:'Шаблоны платежей',be:'Шаблоны плацяжоў',en:'Payment templates'}[locale], body: <PaymentTemplates/> },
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

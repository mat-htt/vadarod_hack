// Desktop-оболочка: слева сессии и разделы, в центре живой телефон, справа детали выбранной задачи.
import { Activity, FileText, Home as HomeIcon, LayoutPanelLeft, MessageSquare, MoreHorizontal, Plus, Smartphone, Sparkles } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { api, type AuditRow, type Locale } from './api';
import { traceLabel, fmtDate, fmtMoney, fmtTime, LANG_NAME, short } from './i18n';
import { MobileApp } from './MobileApp';
import { Assistant } from './screens/Assistant';
import { DocDetail } from './screens/Documents';
import { Home } from './screens/Home';
import { More } from './screens/More';
import { Documents } from './screens/Documents';
import { useApp } from './state';
import { FiberBackdrop } from './ui/FiberBackdrop';
import { BrandMark, DemoBadge, OfflineBanner, Row } from './ui/kit';

function DeviceFrame({ children }: { children: ReactNode }) {
  // Рамка по мотивам DeviceFrame Матвея (73c1787): декоративная, не фокусируется; внутри — то же приложение.
  return (
    <div className="device-frame">
      <div className="device-hardware" aria-hidden="true"><i className="device-camera" /><i className="device-home" /></div>
      <div className="device-screen">{children}</div>
    </div>
  );
}

function TopBar({ view, setView }: { view: 'phone' | 'workspace'; setView: (v: 'phone' | 'workspace') => void }) {
  const { t, locale, setLocale, newChat, serviceOk, meta } = useApp();
  return (
    <header className="topbar">
      <div className="brand"><BrandMark size={26} /><b>{t.product}</b><DemoBadge /></div>
      <div className="view-switch" role="tablist" aria-label="view">
        <button role="tab" aria-selected={view === 'phone'} className={view === 'phone' ? 'on' : ''} onClick={() => setView('phone')}><Smartphone size={15} aria-hidden="true" />{t.phone}</button>
        <button role="tab" aria-selected={view === 'workspace'} className={view === 'workspace' ? 'on' : ''} onClick={() => setView('workspace')}><LayoutPanelLeft size={15} aria-hidden="true" />{t.workspace}</button>
      </div>
      <div className="top-right">
        <span className={`svc ${serviceOk ? 'ok' : 'down'}`}><i aria-hidden="true" />{serviceOk ? t.serviceOk : t.serviceDown}{meta ? ` · AI: ${meta.model || meta.provider}` : ''}</span>
        <div className="lang" role="radiogroup" aria-label={t.language}>
          {(['be', 'ru', 'en'] as Locale[]).map(l => (
            <button key={l} role="radio" aria-checked={locale === l} className={locale === l ? 'on' : ''} onClick={() => setLocale(l)} title={LANG_NAME[l]} lang={l}>{l === 'be' ? 'BE' : l.toUpperCase()}</button>
          ))}
        </div>
        <button className="btn btn-primary sm" onClick={newChat}><Plus size={15} aria-hidden="true" />{t.newChat}</button>
      </div>
    </header>
  );
}

function LeftRail() {
  const { t, locale, conversations, convId, openChat, go, route, overview } = useApp();
  const sections = [
    { id: 'home' as const, icon: HomeIcon, label: t.home },
    { id: 'documents' as const, icon: FileText, label: t.documents, badge: overview?.to_sign.length },
    { id: 'assistant' as const, icon: Sparkles, label: t.assistant },
    { id: 'more' as const, icon: MoreHorizontal, label: t.more },
  ];
  return (
    <aside className="rail left" aria-label={t.chats}>
      <nav className="rail-sections">
        {sections.map(s => (
          <button key={s.id} className={route.tab === s.id ? 'on' : ''} onClick={() => go({ tab: s.id })}>
            <s.icon size={17} aria-hidden="true" /><span>{s.label}</span>{!!s.badge && <i className="badge">{s.badge}</i>}
          </button>
        ))}
      </nav>
      <h3>{t.chats}</h3>
      <ol className="sessions">
        {conversations.length === 0 && <li className="muted small">{t.empty}</li>}
        {conversations.map(c => (
          <li key={c.id}>
            <button className={c.id === convId ? 'on' : ''} onClick={() => void openChat(c.id)}>
              <MessageSquare size={15} aria-hidden="true" />
              <span className="s-title">{c.title || '—'}</span>
              <small>{c.state === 'awaiting_confirmation' ? '⏳ ' : ''}{fmtDate(c.updated, locale)} {fmtTime(c.updated, locale)}</small>
            </button>
          </li>
        ))}
      </ol>
      {overview && (
        <div className="rail-client">
          <small>{t.client}</small>
          <b>{overview.client.name.replace('Индивидуальный предприниматель', 'ИП')}</b>
          {overview.accounts.map(a => <div key={a.iban} className="kv"><span className="mono">{short(a.iban)}</span><b>{fmtMoney(a.balance, locale)}</b></div>)}
        </div>
      )}
    </aside>
  );
}

function RunTrace({ runId }: { runId: string }) {
  const { events, setDetail, t, locale } = useApp();
  const steps = events.filter(e => e.run_id === runId && e.type === 'step');
  const exp = [...events].reverse().find(e => e.type === 'explanation' && e.about_run === runId);
  return (
    <>
      <h3>{t.steps}</h3>
      <ol className="trace">
        {steps.map(s => (
          <li key={s.id}><button className={`step st-${s.status}`} onClick={() => setDetail({ kind: 'step', step: s as never, runId })}>
            <span className={`kind k-${s.kind}`}>{traceLabel(String(s.kind), locale)}</span><span className="st-title">{traceLabel(String(s.title), locale)}</span>
            <span className="st-sum">{traceLabel(String(s.summary), locale)}</span>{s.ms !== undefined && <span className="ms">{String(s.ms)} ms</span>}
          </button></li>
        ))}
      </ol>
      {exp && <p className="hint">{t.explanation}: {String(exp.decision || '')}</p>}
    </>
  );
}

function Details() {
  const { detail, t, events, locale, overview, convId } = useApp();
  const [audit, setAudit] = useState<AuditRow[]>([]);
  useEffect(() => { if (convId) api<AuditRow[]>(`/audit?conversation_id=${convId}`).then(setAudit).catch(() => setAudit([])); }, [convId, events.length]);
  const lastRun = [...events].reverse().find(e => e.run_id)?.run_id;
  let body: ReactNode;
  if (detail?.kind === 'doc') body = <><h3>{t.details}</h3><DocDetail id={detail.id} /></>;
  else if (detail?.kind === 'step') {
    const s = detail.step;
    body = (
      <>
        <h3>{t.steps} · {s.kind}</h3>
        <div className="card">
          <Row label="title" value={s.title} />
          <Row label="status" value={s.status} />
          <Row label="summary" value={s.summary} />
          {s.ms !== undefined && <Row label="ms" value={s.ms} />}
          {s.request_id && <Row label="X-Request-ID" value={s.request_id} mono />}
          {s.detail && <pre className="mono pre">{s.detail}</pre>}
          {s.checks && <ul className="checks">{s.checks.map((c, i) => <li key={i} className={c.ok ? 'ok' : 'bad'}>{c.text}</li>)}</ul>}
        </div>
        <RunTrace runId={detail.runId} />
      </>
    );
  } else if (detail?.kind === 'run') body = <RunTrace runId={detail.runId} />;
  else if (detail?.kind === 'explanation') {
    const e = detail.event;
    body = (
      <>
        <h3>{t.explanation}</h3>
        <ul className="facts">{(e.facts as { text: string; ref?: string; request_id?: string }[] || []).map((f, i) => <li key={i}>{f.text}{f.ref && <code>{f.ref}</code>}{f.request_id && <small className="mono">{f.request_id}</small>}</li>)}</ul>
        {!!e.formula && <p className="mono">{t.formula}: {String(e.formula)}</p>}
        {!!(e.assumptions as string[])?.length && <><h4>{t.assumptions}</h4><ul>{(e.assumptions as string[]).map((a, i) => <li key={i}>{a}</li>)}</ul></>}
        {!!(e.gaps as string[])?.length && <><h4>{t.gaps}</h4><ul>{(e.gaps as string[]).map((a, i) => <li key={i}>{a}</li>)}</ul></>}
      </>
    );
  } else {
    body = (
      <>
        {lastRun ? <RunTrace runId={lastRun} /> : <p className="muted">{t.selectStep}</p>}
        {overview && <>
          <h3>{t.accounts}</h3>
          {overview.accounts.map(a => (
            <div key={a.iban} className="card acc-mini">
              <span className="mono">{short(a.iban)}</span><b>{fmtMoney(a.balance, locale)}</b>
              {Number(a.reserved) > 0 && <small>{t.reserved}: {fmtMoney(a.reserved, locale)}</small>}
            </div>
          ))}
        </>}
      </>
    );
  }
  return (
    <aside className="rail right" aria-label={t.details}>
      {body}
      {audit.length > 0 && (
        <>
          <h3><Activity size={14} aria-hidden="true" /> {t.audit}</h3>
          <ol className="audit">{audit.slice(0, 14).map(r => <li key={r.seq}><time>{fmtTime(r.ts, locale)}</time><span className={`kind k-${r.kind}`}>{r.kind}</span><span>{r.action}{r.status ? ' · ' + r.status : ''}{r.ms != null ? ` · ${r.ms}ms` : ''}</span></li>)}</ol>
        </>
      )}
    </aside>
  );
}

export function Desktop() {
  const { route } = useApp();
  const [view, setView] = useState<'phone' | 'workspace'>(() => (localStorage.getItem('sol62.view') as 'phone' | 'workspace') || 'phone');
  useEffect(() => { localStorage.setItem('sol62.view', view); }, [view]);
  return (
    <div className="desktop-shell">
      <FiberBackdrop />
      <TopBar view={view} setView={setView} />
      <OfflineBanner />
      <div className={`desk-grid view-${view}`}>
        <LeftRail />
        {view === 'phone' ? (
          <div className="stage"><DeviceFrame><MobileApp /></DeviceFrame></div>
        ) : (
          <div className="workspace-wide">
            <section className="ws-pane">{route.tab === "assistant" ? <Assistant /> : route.tab === "documents" ? <Documents /> : route.tab === "more" ? <More /> : <Home />}</section>
          </div>
        )}
        <Details />
      </div>
    </div>
  );
}

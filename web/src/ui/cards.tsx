// Карточки событий агента: подтверждение, документ, статус «где деньги», прогноз, списки, объяснение, ошибка.
import { AlertTriangle, CheckCircle2, ChevronRight, CircleDot, FileText, Lock, ShieldCheck, XCircle } from 'lucide-react';
import { useState, useEffect } from 'react';
import { api } from "../api";
import type { AgentEvent, ConfirmCard as Card, DocView, Option } from '../api';
import { fmtDate, fmtMoney, iban4, short } from '../i18n';
import { useApp } from '../state';
import { Row, StatusChip } from './kit';

export function ConfirmCard({ card, state }: { card: Card; state?: string }) {
  const { t, locale, confirm, cancel, online, convId, go, setDetail } = useApp();
  const [busy, setBusy] = useState<'' | 'ok' | 'no'>('');
  const [result, setResult] = useState<{ ok: boolean; message: string }>();
  const final = state && state !== 'awaiting_confirmation' ? state : undefined;
  const [sms, setSms] = useState('');
  const [entered, setEntered] = useState('');
  const [clock, setClock] = useState(Date.now);
  useEffect(() => {
    if (final || Date.parse(card.expires_at) <= Date.now()) return;
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [card.expires_at, final]);
  const receive = async () => {
    try {
      const result = await api<{code:string}>('/payments/demo-sms', {method:'POST', json:{
        conversation_id:card.conversation_id || convId, document_id:card.document_id, version:card.version, document_hash:card.document_hash
      }});
      setSms(result.code);
    } catch (error) { setResult({ok:false, message:(error as Error).message}); }
  };
  const expired = !final && new Date(card.expires_at).getTime() <= clock;
  const act = async (kind: 'ok' | 'no') => {
    setBusy(kind);
    const r = kind === 'ok' ? await confirm({...card, sms_code:entered}) : await cancel(card);
    setResult(r); setBusy('');
  };
  const labels: Record<string, string> = { accepted: t.accepted, cancelled: t.cancelled, expired: t.expired, rejected: t.rejectedS };
  return (
    <section className="card confirm" aria-label={t.confirmDemo}>
      <header className="card-head">
        <ShieldCheck size={18} aria-hidden="true" />
        <div><b>№{card.number}</b><small>v{card.version} · {card.document_hash.slice(0, 10)}…</small></div>
        {final && <span className={`chip ${final === 'accepted' ? 'chip-ok' : 'chip-muted'}`}>{labels[final] || final}</span>}
      </header>
      <div className="amount-xl">{fmtMoney(card.amount, locale, card.currency)}</div>
      <Row label={t.payee} value={card.payee.name} />
      <Row label={t.unp} value={card.payee.unp} mono />
      <Row label={t.iban} value={iban4(card.payee.account)} mono />
      <Row label={t.bank} value={`${card.payee.bank} · ${card.payee.bic}`} />
      <Row label={t.payer} value={iban4(card.payer.account)} mono />
      <Row label={t.purpose} value={card.purpose} />
      <Row label={t.balanceNow} value={fmtMoney(card.balance_now, locale)} />
      <Row label={t.balanceAfter} value={fmtMoney(card.balance_after, locale)} />
      {card.source_document && (
        <button className="link-row" onClick={() => { setDetail({ kind: 'doc', id: card.source_document!.id }); go({ tab: 'documents', docId: card.source_document!.id }); }}>
          <FileText size={15} aria-hidden="true" />{t.sourceDoc}: №{card.source_document.number} · {card.source_document.date}<ChevronRight size={15} aria-hidden="true" />
        </button>
      )}
      {card.checks.length > 0 && (
        <ul className="checks" aria-label={t.checks}>
          {card.checks.map((c, i) => <li key={i} className={c.ok ? 'ok' : 'bad'}>{c.ok ? <CheckCircle2 size={14} aria-hidden="true" /> : <AlertTriangle size={14} aria-hidden="true" />}{c.text}</li>)}
        </ul>
      )}
      {card.warnings.length > 0 && (
        <ul className="warnings" aria-label={t.warnings}>
          {card.warnings.map((w, i) => <li key={i}><AlertTriangle size={14} aria-hidden="true" />{w.text}</li>)}
        </ul>
      )}
      {!final && !result?.ok && !expired && (
        <>
          <p className="hint"><Lock size={13} aria-hidden="true" />{t.confirmHint} {t.expiresIn} {new Date(card.expires_at).toLocaleTimeString(locale === 'en' ? 'en' : 'ru-BY', { hour: '2-digit', minute: '2-digit' })}</p>
          <p className="mono">{Math.max(0, Math.ceil((Date.parse(card.expires_at)-clock)/1000))} s</p>
          {sms ? <><aside className="sms-notice" role="status"><b>SMS · {t.demo}</b><p>№{card.number} · {fmtMoney(card.amount, locale)} · <strong>{sms}</strong></p></aside>
            <label>SMS<input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={entered} onChange={e => setEntered(e.target.value.replace(/[^0-9]/g,''))}/></label></> :
            <button className="btn btn-ghost" onClick={() => void receive()}>SMS · {t.demo}</button>}
          <div className="actions">
            <button className="btn btn-primary" disabled={!!busy || !online || entered.length !== 6} onClick={() => void act('ok')}>{busy === 'ok' ? '…' : t.confirmDemo}</button>
            <button className="btn btn-ghost" disabled={!!busy || !online} onClick={() => void act('no')}>{t.cancel}</button>
          </div>
        </>
      )}
      {expired && !final && <p className="hint warn"><AlertTriangle size={14} aria-hidden="true" />{t.expired}</p>}
      {result && <p className={`hint ${result.ok ? 'ok' : 'warn'}`} role="status">{result.message}</p>}
    </section>
  );
}

export function DocCard({ doc, role }: { doc: DocView; role?: string }) {
  const { t, locale, setDetail, go } = useApp();
  return (
    <button className="card doc" onClick={() => { setDetail({ kind: 'doc', id: doc.id }); go({ tab: 'documents', docId: doc.id }); }}>
      <div className="card-head">
        <FileText size={18} aria-hidden="true" />
        <div><b>{doc.counterparty}</b><small>№{doc.number} · {fmtDate(doc.date, locale)}{role === 'source' ? ' · ' + t.sourceDoc : ''}</small></div>
        <span className="amount">{fmtMoney(doc.amount, locale)}</span>
      </div>
      <p className="purpose">{doc.purpose}</p>
      <div className="card-foot"><StatusChip id={doc.status_id} label={doc.status} /><span className="src mono">{doc.source?.ref}</span></div>
    </button>
  );
}

export function StatusCard({ items }: { items: DocView[] }) {
  const { t, locale, send, setDetail, online, go } = useApp();
  const open = (id: number) => { setDetail({ kind: 'doc', id }); go({ tab: 'documents', docId: id }); };
  const where: Record<string, string> = { reserved: t.reservedHere, returned: t.returned, not_sent: t.notSent };
  return (
    <section className="card status" aria-label={t.whereMoney}>
      {items.map(d => (
        <div key={d.id} className="status-item">
          <button className="card-head plain" onClick={() => open(d.id)}>
            <CircleDot size={16} aria-hidden="true" />
            <div><b>№{d.number} → {d.counterparty}</b><small>{d.status_note || d.status}</small></div>
            <span className="amount">{fmtMoney(d.amount, locale)}</span>
          </button>
          <ol className="timeline">
            {d.timeline?.map((s, i) => <li key={i} className={s.state}><i aria-hidden="true" />{s.label}</li>)}
          </ol>
          <div className="where"><StatusChip id={d.status_id} label={d.status} /><span>{where[d.money_location || ''] || ''}</span></div>
          {!!d.actions?.length && (
            <div className="actions">
              {d.actions.map((a, i) => a.kind === 'chat'
                ? <button key={i} className="btn btn-ghost sm" disabled={!online} onClick={() => void send('', a.choice)}>{a.label}</button>
                : <button key={i} className="btn btn-ghost sm" onClick={() => open(a.document_id!)}>{a.label}</button>)}
            </div>
          )}
        </div>
      ))}
    </section>
  );
}

interface Forecast { mode: string; balance: string; left: string; known?: string; shortfall?: string | null; gap_day?: string | null; formula: string; debits?: { date: string; amount: string; name?: string; counterparty?: string; source?: string; kind?: string }[]; assumptions?: string[]; gaps?: string[]; flow?: string; period?: { from: string; to: string } }

export function ForecastCard({ f }: { f: Forecast }) {
  const { t, locale } = useApp();
  const [extra,setExtra] = useState('');
  const neg = Number(f.left) < 0;
  const max = Math.max(Number(f.balance), ...(f.debits || []).map(d => Number(d.amount)), 1);
  return (
    <section className="card forecast" aria-label={t.forecast}>
      <header className="card-head"><div><b>{t.forecast}{f.period ? ` · ${fmtDate(f.period.from, locale)} — ${fmtDate(f.period.to, locale)}` : ' · 14'}</b><small className="mono">{f.formula}</small></div></header>
      <div className="fc-grid">
        <div><small>{t.available}</small><b>{fmtMoney(f.balance, locale)}</b></div>
        {f.known && <div><small>{t.knownDebits}</small><b>−{fmtMoney(f.known, locale)}</b></div>}
        <div className={neg ? 'neg' : 'pos'}><small>{neg ? t.shortfall : t.left}</small><b>{fmtMoney(neg ? (f.shortfall || String(-Number(f.left))) : f.left, locale)}</b></div>
      </div>
      {f.gap_day && <p className="hint warn"><AlertTriangle size={14} aria-hidden="true" />{t.gapDay}: {fmtDate(f.gap_day, locale)}</p>}
      {!!f.debits?.length && (
        <div className="bars" role="table" aria-label={t.knownDebits}>
          {f.debits.map((d, i) => (
            <div className="bar-row" role="row" key={i}>
              <span role="cell">{fmtDate(d.date, locale)}</span>
              <span role="cell" className="bar"><i style={{ width: `${Math.max(4, (Number(d.amount) / max) * 100)}%` }} /></span>
              <span role="cell" className="amount">{fmtMoney(d.amount, locale)}</span>
              <span role="cell" className="muted small">{d.counterparty || d.name || d.source || d.kind}</span>
            </div>
          ))}
        </div>
      )}
      <details><summary>Что если добавить расход?</summary><label>Дополнительное списание, BYN<input type="number" min="0" step=".01" value={extra} onChange={e=>setExtra(e.target.value)}/></label>
      {extra && Number(extra)>=0 && <p>{fmtMoney(f.left,locale)} − {fmtMoney(extra,locale)} = <b>{fmtMoney(((Math.round(Number(f.left)*100)-Math.round(Number(extra)*100))/100).toFixed(2),locale)}</b></p>}</details>
      {!!f.assumptions?.length && <details><summary>{t.assumptions}</summary><ul>{f.assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul></details>}
      {!!f.gaps?.length && <details><summary>{t.gaps}</summary><ul>{f.gaps.map((a, i) => <li key={i}>{a}</li>)}</ul></details>}
    </section>
  );
}

export function ListCard({ kind, items }: { kind: string; items: Record<string, unknown>[] }) {
  const { t, locale, setDetail, go } = useApp();
  if (kind === 'balances') return (
    <section className="card list">{items.map((b, i) => (
      <div className="kv" key={i}><span className="mono">{short(String(b.account))}</span><b>{fmtMoney(String(b.balance), locale)}{Number(b.reserved) > 0 && <small> · {t.reserved} {fmtMoney(String(b.reserved), locale)}</small>}</b></div>
    ))}</section>
  );
  if (kind === 'incoming') return (
    <section className="card list">{items.map((b, i) => <div className="kv" key={i}><span>{String(b.name)}</span><b>{fmtMoney(String(b.amount), locale)}</b></div>)}</section>
  );
  if (kind === 'to_sign') return (
    <section className="card list">{(items as unknown as DocView[]).map(d => (
      <button className="kv link" key={d.id} onClick={() => { setDetail({ kind: 'doc', id: d.id }); go({ tab: 'documents', docId: d.id }); }}><span>№{d.number} · {d.counterparty}</span><b>{fmtMoney(d.amount, locale)}</b></button>
    ))}</section>
  );
  if (kind === 'quality') return (
    <section className="card list quality">
      {items.slice(0, 12).map((q, i) => <div className="q" key={i}><span className={`chip chip-${q.severity === 'gap' ? 'warn' : q.severity === 'demo' ? 'danger' : 'info'}`}>{String(q.severity)}</span><span>{String(q.message || q.text || q.field)}</span></div>)}
      {items.length > 12 && <small>+{items.length - 12}</small>}
    </section>
  );
  return null;
}

export function RuleCard({ rule }: { rule: Record<string, string> }) {
  const { t, locale } = useApp();
  return (
    <section className="card rule">
      <header className="card-head"><div><b>{rule.counterparty}</b><small>{t[rule.interval as 'monthly'] || rule.interval} · {t.next} {fmtDate(rule.next_date, locale)}</small></div><span className="amount">{fmtMoney(rule.amount, locale)}</span></header>
      <p className="purpose">{rule.purpose}</p>
      <p className="hint"><Lock size={13} aria-hidden="true" />{rule.state} · {t.rules}: {t.activate} →  {t.more}</p>
    </section>
  );
}

export function ExplanationCard({ ev }: { ev: AgentEvent }) {
  const { t, setDetail, go } = useApp();
  const facts = (ev.facts as { text: string; ref?: string; doc_id?: number }[]) || [];
  return (
    <section className="card explanation" aria-label={t.explanation}>
      <header className="card-head"><div><b>{t.explanation}</b><small>{String(ev.intent)}</small></div></header>
      <ul className="facts">
        {facts.slice(0, 8).map((f, i) => (
          <li key={i}><button className="link-row" onClick={() => { if (f.doc_id) { setDetail({ kind: 'doc', id: f.doc_id }); go({ tab: 'documents', docId: f.doc_id }); } else setDetail({ kind: 'explanation', event: ev }); }}>
            <span>{f.text}</span>{f.ref && <code>{f.ref}</code>}</button></li>
        ))}
      </ul>
      {!!(ev.decision || ev.summary) && <p>{String(ev.decision || ev.summary)}</p>}
      {(['assumptions','gaps'] as const).map(k => Array.isArray(ev[k]) && ev[k].length > 0 && <div key={k}><b>{t[k]}</b><ul>{(ev[k] as string[]).map((v,i) => <li key={i}>{v}</li>)}</ul></div>)}
      {!!ev.clarify_reason && <p>{String(ev.clarify_reason)}</p>}
      {!!ev.formula && <p className="mono formula">{t.formula}: {String(ev.formula)}</p>}
    </section>
  );
}

export function ErrorCard({ ev }: { ev: AgentEvent }) {
  const { send, online, t } = useApp();
  const choices = (ev.choices as Option[]) || [];
  return (
    <section className="card error" role="alert">
      <header className="card-head"><XCircle size={18} aria-hidden="true" /><div><b>{String(ev.code)}</b>{ev.http_status ? <small>HTTP {String(ev.http_status)}</small> : null}</div></header>
      <p>{String(ev.reason)}</p>
      {choices.length > 0 && <div className="actions">{choices.map(c => <button key={c.id} className="btn btn-ghost sm" disabled={!online} onClick={() => void send('', c.id)}>{c.label}</button>)}</div>}
      {!choices.length && (ev.options as string[] | undefined)?.length ? <small>{(ev.options as string[]).join(' · ')}</small> : null}
      {!online && <small>{t.offline}</small>}
    </section>
  );
}

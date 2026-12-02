import { ArrowUpRight, Printer, Search, Sparkles } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, type ConfirmCard as Card, type DocBrief } from '../api';
import { fmtDate, fmtMoney, iban4, short } from '../i18n';
import { useApp } from '../state';
import { SavePaymentTemplate } from '../ui/PaymentTemplates';
import { ConfirmCard } from '../ui/cards';
import { Empty, ErrorBox, Loading, Row, Segmented, Sheet, StatusChip } from '../ui/kit';

type Filter = 'queue' | 'progress' | 'done' | 'rejected' | 'all';
const GROUPS: Record<Filter, number[]> = { queue: [17000, 17010, 17015], progress: [17020], done: [17041], rejected: [17060, 17070], all: [] };

export interface DocFull extends DocBrief { attributes: { enumName: string; value: string }[] }

export function useDoc(id?: number) {
  const { docsRev } = useApp();
  const [doc, setDoc] = useState<DocFull>();
  const [err, setErr] = useState<string>();
  const load = useCallback(() => {
    if (!id) return;
    setErr(undefined);
    api<DocFull>(`/documents/${id}`).then(setDoc).catch(e => setErr((e as Error).message));
  }, [id]);
  useEffect(() => { load(); }, [load, docsRev]);
  return { doc, err, reload: load };
}

export function DocDetail({ id }: { id: number }) {
  const { t, locale, online, bump, go, send, refresh } = useApp();
  const { doc, err, reload } = useDoc(id);
  const [card, setCard] = useState<Card>();
  const [askRevoke, setAskRevoke] = useState(false);
  const [msg, setMsg] = useState<string>();
  if (err) return <ErrorBox text={err} onRetry={reload} />;
  if (!doc) return <Loading />;
  const sid = doc.status.id;
  const sign = async () => {
    try { setCard(await api<Card>(`/documents/${doc.id}/prepare-confirm`, { method: 'POST' })); }
    catch (e) { setMsg((e as Error).message); }
  };
  const revoke = async () => {
    try { await api(`/documents/${doc.id}/revoke`, { method: 'POST' }); setMsg(t.cancelled); }
    catch (e) { setMsg((e as Error).message); }
    setAskRevoke(false); bump(); void refresh(); reload();
  };
  return (
    <div className="doc-detail printable">
      <div className="amount-xl">−{fmtMoney(doc.amount, locale)}</div>
      <StatusChip id={sid} />
      {doc.status.businessDescription && <p className="hint">{doc.status.businessDescription}</p>}
      <Row label="№" value={doc.number} mono />
      <Row label={t.status} value={`${fmtDate(doc.date, locale)} · v${doc.version}`} />
      <Row label={t.payee} value={doc.payee} />
      <Row label={t.unp} value={doc.payee_unp} mono />
      <Row label={t.iban} value={iban4(doc.payee_account)} mono />
      <Row label={t.payer} value={short(doc.account)} mono />
      <Row label={t.purpose} value={doc.purpose} />
      <p className="src mono">GET /api/v1/clients/…/documents/{doc.id}{doc.origin ? ` · origin=${doc.origin}` : ''}</p>
      {msg && <p className="hint" role="status">{msg}</p>}
      {card ? <ConfirmCard card={card} /> : (
        <div className="actions">
          {(sid === 17000 || sid === 17010) && <button className="btn btn-primary" disabled={!online} onClick={() => void sign()}>{t.sign}</button>}
          {(sid === 17000 || sid === 17010 || sid === 17020) && <button className="btn btn-ghost" disabled={!online} onClick={() => setAskRevoke(true)}>{t.revoke}</button>}
          <button className="btn btn-ghost" onClick={() => { go({ tab: 'assistant' }); void send(locale === 'en' ? `Why is payment #${doc.number} in status ${doc.status.name}? Where is my money?` : locale === 'be' ? `Дзе мае грошы па плацяжы №${doc.number}?` : `Где мои деньги по платежу №${doc.number}?`); }}><Sparkles size={15} aria-hidden="true" />{t.openInChat}</button>
          <button className="btn btn-ghost" onClick={() => window.print()}><Printer size={15} aria-hidden="true" />{t.print}</button>
        </div>
      )}
      {(sid === 17020 || sid === 17041) && <SavePaymentTemplate key={doc.id} documentId={doc.id}/>}
      {askRevoke && (
        <div className="confirm-inline" role="alertdialog" aria-label={t.revoke}>
          <p>{t.revokeAsk}</p>
          <div className="actions">
            <button className="btn btn-danger" onClick={() => void revoke()}>{t.revoke}</button>
            <button className="btn btn-ghost" onClick={() => setAskRevoke(false)}>{t.cancel}</button>
          </div>
        </div>
      )}
    </div>
  );
}

export function Documents() {
  const { t, locale, route, go, docsRev } = useApp();
  const [filter, setFilter] = useState<Filter>('queue');
  const [q, setQ] = useState('');
  const [docs, setDocs] = useState<DocBrief[]>();
  const [err, setErr] = useState<string>();
  useEffect(() => {
    setErr(undefined);
    api<DocBrief[]>('/documents' + (q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '')).then(setDocs).catch(e => setErr((e as Error).message));
  }, [q, docsRev]);
  const shown = useMemo(() => (docs || []).filter(d => filter === 'all' || GROUPS[filter].includes(d.status.id)), [docs, filter]);
  return (
    <div className="screen documents">
      <header className="screen-head"><h1>{t.documents}</h1></header>
      <label className="search"><Search size={16} aria-hidden="true" /><input value={q} onChange={e => setQ(e.target.value)} placeholder={t.search} aria-label={t.search} /></label>
      <Segmented label={t.documents} value={filter} onChange={setFilter} options={[
        { id: 'queue', label: t.toSign }, { id: 'progress', label: t.inProgress }, { id: 'done', label: t.executed },
        { id: 'rejected', label: t.rejected }, { id: 'all', label: t.all }]} />
      {err ? <ErrorBox text={err} /> : !docs ? <Loading /> : shown.length === 0 ? <Empty /> : shown.map(d => (
        <button key={d.id} className="op" onClick={() => go({ tab: 'documents', docId: d.id })}>
          <span className={`op-ico ${d.status.id === 17020 ? 'wait' : 'out'}`}><ArrowUpRight size={16} /></span>
          <span className="op-main"><b>{d.payee}</b><small>№{d.number} · {fmtDate(d.date, locale)} · {d.purpose}</small></span>
          <span className="op-sum"><b>−{fmtMoney(d.amount, locale)}</b><StatusChip id={d.status.id} /></span>
        </button>
      ))}
      <Sheet open={!!route.docId} title={t.details} onClose={() => go({ tab: 'documents' })}>
        {route.docId && <DocDetail id={route.docId} />}
      </Sheet>
    </div>
  );
}

import { ArrowDownLeft, ArrowUpRight, Copy, Download, FileSignature, Receipt, Send, Sparkles } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api, type StatementLine } from '../api';
import { fmtDate, fmtMoney, iban4, short } from '../i18n';
import { useApp } from '../state';
import { DemoBadge, Empty, ErrorBox, Loading, Row, Segmented, Sheet, StatusChip } from '../ui/kit';

export function Home() {
  const { t, locale, overview, overviewError, refresh, go, setDetail, send, online, docsRev } = useApp();
  const [acc, setAcc] = useState(0);
  const [filter, setFilter] = useState<'all' | 'in' | 'out'>('all');
  const [lines, setLines] = useState<StatementLine[]>();
  const [err, setErr] = useState<string>();
  const [sheet, setSheet] = useState<'' | 'req' | 'stmt'>('');
  const [copied, setCopied] = useState('');
  const account = overview?.accounts[acc];

  useEffect(() => {
    if (!account) return;
    setErr(undefined);
    api<StatementLine[]>(`/statement?account=${account.iban}`).then(setLines).catch(e => setErr((e as Error).message));
  }, [account?.iban, docsRev]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => (lines || []).filter(l => filter === 'all' || l.direction === filter), [lines, filter]);

  if (overviewError && !overview) return <div className="screen"><ErrorBox text={overviewError} onRetry={() => void refresh()} /></div>;
  if (!overview) return <div className="screen"><Loading /></div>;

  const copy = async (value: string, label: string) => {
    try { await navigator.clipboard.writeText(value); setCopied(t.copied + ' · ' + label); }
    catch { setCopied(locale === 'en' ? 'Copy unavailable' : 'Выделите значение и скопируйте вручную'); }
  };
  const pdf = async () => {
    try {
      const [{default:writer},{default:fonts}] = await Promise.all([import('pdfmake/build/pdfmake'),import('pdfmake/build/vfs_fonts')]);
      writer.addVirtualFileSystem(fonts);
      writer.createPdf({pageSize:'A4',pageMargins:[30,36,30,36],defaultStyle:{fontSize:9},
        content:[{text:t.statement,fontSize:21,bold:true,color:'#175538',margin:[0,0,0,8]},
          overview.client.name,account?.iban || '',{text:t.demo,margin:[0,4,0,12]},
          {table:{headerRows:1,widths:[62,'*','*',70],body:[
            [locale === 'en' ? 'Date' : 'Дата',t.payee,t.purpose,'BYN'],
            ...(lines || []).map(l=>[fmtDate(l.date,locale),l.counterparty,l.purpose,(l.direction==='out'?'−':'+')+fmtMoney(l.amount,locale)])]},layout:'lightHorizontalLines'}]
      }).download('statement-'+(account?.iban.slice(-4) || '')+'.pdf');
    } catch (error) { setErr((error as Error).message); }
  };
  const csv = () => {
    const rows = [['date', 'direction', 'amount', 'counterparty', 'unp', 'purpose'], ...(lines || []).map(l => [l.date, l.direction, l.amount, l.counterparty, l.unp || '', l.purpose])];
    const blob = new Blob(['﻿' + rows.map(r => r.map(c => `"${String(c).replace(/"/g, '""')}"`).join(';')).join('\n')], { type: 'text/csv' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `statement-demo-${short(account?.iban).slice(1)}.csv`; a.click();
  };
  const reqText = account ? `${overview.client.name}\n${t.unp}: ${overview.client.unp}\nIBAN: ${account.iban}\n${overview.client.bank}\n(${t.demo})` : '';

  return (
    <div className="screen home">
      <header className="screen-head">
        <div><small>{overview.client.type} · {t.unp} {overview.client.unp}</small><h1 className="client-name">{overview.client.name.replace(/^Индивидуальный предприниматель\s+/, 'ИП ')}</h1></div>
        <DemoBadge />
      </header>

      {overview.accounts.length === 0 ? <Empty text="—" /> : (
        <section className="account-card" aria-label={t.accounts}>
          {overview.accounts.length > 1 && (
            <div className="acc-tabs" role="tablist" aria-label={t.accounts}>
              {overview.accounts.map((a, i) => (
                <button key={a.iban} role="tab" aria-selected={i === acc} className={i === acc ? 'on' : ''} onClick={() => setAcc(i)}>{short(a.iban)}</button>
              ))}
            </div>
          )}
          <small>{t.available}</small>
          <div className="balance">{fmtMoney(account?.balance, locale)}</div>
          <div className="acc-meta">
            <span>{t.ledger} {fmtMoney(account?.ledgerBalance, locale)}</span>
            {Number(account?.reserved) > 0 && <span className="reserved">{t.reserved} {fmtMoney(account?.reserved, locale)}</span>}
          </div>
          <div className="acc-iban mono">{iban4(account?.iban)}</div>

        </section>
      )}

      <nav className="quick" aria-label="quick actions">
        <button onClick={() => setSheet('req')}><Receipt size={20} aria-hidden="true" /><span>{t.requisites}</span></button>
        <button onClick={() => setSheet('stmt')}><Download size={20} aria-hidden="true" /><span>{t.statement}</span></button>
        <button disabled={!online} onClick={() => { go({ tab: 'assistant' }); void send(locale === 'en' ? 'Make a new payment' : locale === 'be' ? 'Новы плацёж' : 'Новый платёж'); }}><Send size={20} aria-hidden="true" /><span>{t.newPayment}</span></button>
        <button className="ai" onClick={() => go({ tab: 'assistant' })}><Sparkles size={20} aria-hidden="true" /><span>{t.askAi}</span></button>
      </nav>

      {overview.to_sign.length > 0 && (
        <section className="block">
          <h2><FileSignature size={16} aria-hidden="true" />{t.toSign} <span className="count">{overview.to_sign.length}</span></h2>
          {overview.to_sign.map(d => (
            <button key={d.id} className="op" onClick={() => { setDetail({ kind: 'doc', id: d.id }); go({ tab: 'documents', docId: d.id }); }}>
              <span className="op-ico out"><ArrowUpRight size={16} /></span>
              <span className="op-main"><b>{d.payee}</b><small>№{d.number} · {d.purpose}</small></span>
              <span className="op-sum"><b>−{fmtMoney(d.amount, locale)}</b><StatusChip id={d.status.id} /></span>
            </button>
          ))}
        </section>
      )}

      {overview.in_progress.length > 0 && (
        <section className="block">
          <h2>{t.inProgress} <span className="count">{overview.in_progress.length}</span></h2>
          {overview.in_progress.map(d => (
            <button key={d.id} className="op" onClick={() => { setDetail({ kind: 'doc', id: d.id }); go({ tab: 'documents', docId: d.id }); }}>
              <span className="op-ico wait"><ArrowUpRight size={16} /></span>
              <span className="op-main"><b>{d.payee}</b><small>{d.status.businessDescription || d.purpose}</small></span>
              <span className="op-sum"><b>−{fmtMoney(d.amount, locale)}</b><StatusChip id={d.status.id} /></span>
            </button>
          ))}
        </section>
      )}

      <section className="block">
        <h2>{t.recent}</h2>
        <Segmented label={t.recent} value={filter} onChange={setFilter} options={[{ id: 'all', label: t.all }, { id: 'in', label: t.incoming }, { id: 'out', label: t.outgoing }]} />
        {err ? <ErrorBox text={err} /> : !lines ? <Loading /> : shown.length === 0 ? <Empty /> : shown.slice(0, 30).map(l => (
          <button key={l.id} className="op" onClick={() => { if (l.documentId) { setDetail({ kind: 'doc', id: l.documentId }); go({ tab: 'documents', docId: l.documentId }); } }}>
            <span className={`op-ico ${l.direction}`}>{l.direction === 'in' ? <ArrowDownLeft size={16} /> : <ArrowUpRight size={16} />}</span>
            <span className="op-main"><b>{l.counterparty}</b><small>{fmtDate(l.date, locale)} · {l.purpose}</small></span>
            <span className={`op-sum ${l.direction}`}><b>{l.direction === 'in' ? '+' : '−'}{fmtMoney(l.amount, locale)}</b></span>
          </button>
        ))}
      </section>

      <Sheet open={sheet === 'req'} title={t.requisites} onClose={() => setSheet('')}>
        {[[overview.client.type, overview.client.name], [t.unp, overview.client.unp], ['IBAN', account?.iban], [t.bank, overview.client.bank]].map(([label, value]) => value && (
          <div className="req-row" key={label}>
            <Row label={String(label)} value={value} mono={label === 'IBAN' || label === t.unp} />
            <button className="icon-btn" aria-label={t.copy + ' · ' + label} onClick={() => void copy(String(value), String(label))}><Copy size={16}/></button>
          </div>
        ))}
        <p className="hint" role="status">{copied || t.demoNote}</p>
        <button className="btn btn-primary" onClick={() => void copy(reqText, t.requisites)}><Copy size={16}/>{t.copy} · {t.requisites}</button>
      </Sheet>
      <Sheet open={sheet === 'stmt'} title={t.statement} onClose={() => setSheet('')}>
        <p className="hint">{short(account?.iban)} · {lines?.length || 0}</p>
        <div className="stmt-table">
          {(lines || []).map(l => <div key={l.id} className="kv"><span>{fmtDate(l.date, locale)} · {l.counterparty}</span><b className={l.direction}>{l.direction === 'in' ? '+' : '−'}{fmtMoney(l.amount, locale)}</b></div>)}
        </div>
        <div className="actions">
          <button className="btn btn-primary" onClick={csv}><Download size={16} aria-hidden="true" />{t.exportCsv}</button>
          <button disabled={!lines} className="btn btn-ghost" onClick={() => void pdf()}><Download size={16}/>PDF</button>
        </div>
      </Sheet>
    </div>
  );
}

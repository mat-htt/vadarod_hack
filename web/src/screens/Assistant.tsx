import { ArrowUp, ChevronDown, HelpCircle, Plus, Sparkles } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import type { AgentEvent, ConfirmCard as Card, DocView, Option, Step } from '../api';
import { traceLabel, fmtTime, SUGGESTIONS } from '../i18n';
import { useApp } from '../state';
import { ConfirmCard, DocCard, ErrorCard, ExplanationCard, ForecastCard, ListCard, RuleCard, StatusCard } from '../ui/cards';
import { Voice } from '../ui/Voice';
import { SavePaymentTemplate } from '../ui/PaymentTemplates';
import { ErrorBox } from '../ui/kit';

interface RunView { id: string; user?: string; events: AgentEvent[] }

function groupRuns(events: AgentEvent[]): RunView[] {
  const runs: RunView[] = [];
  const optionLabels = new Map<string, string>();
  for (const e of events) {
    if (e.type === 'clarify' || e.type === 'error') for (const o of ((e.options || e.choices) as Option[] | string[] || [])) if (typeof o === 'object') optionLabels.set(o.id, o.label);
    if (e.type === 'error') for (const o of (e.choices as Option[] || [])) optionLabels.set(o.id, o.label);
    if (e.type === 'user') { runs.push({ id: e.id, user: String(e.text || optionLabels.get(String(e.choice)) || e.choice || ''), events: [] }); continue; }
    if (e.type === 'run') {
      const label = String(e.message || '') || optionLabels.get(String(e.choice)) || (e.choice ? String(e.choice).replace(/^\w+:/, '') : '');
      runs.push({ id: e.run_id, user: label, events: [] });
      continue;
    }
    let r = runs.find(x => x.id === e.run_id);
    if (!r) { r = { id: e.run_id, events: [] }; runs.push(r); }
    r.events.push(e);
  }
  return runs;
}

function Steps({ run }: { run: RunView }) {
  const { t, setDetail, locale } = useApp();
  const steps = run.events.filter(e => e.type === 'step') as unknown as (Step & AgentEvent)[];
  const plan = run.events.find(e => e.type === 'plan');
  const [open, setOpen] = useState(false);
  if (!steps.length) return null;
  const total = steps.reduce((s, x) => s + (x.ms || 0), 0);
  const bad = steps.some(s => s.status === 'error');
  return (
    <div className={`steps ${bad ? 'has-error' : ''}`}>
      <button className="steps-toggle" aria-expanded={open} onClick={() => { setOpen(!open); setDetail({ kind: 'run', runId: run.id }); }}>
        <Sparkles size={14} aria-hidden="true" />
        <span>{t.steps}: {steps.length}{total ? ` · ${total} ms` : ''}</span>
        <ChevronDown size={14} aria-hidden="true" className={open ? 'rot' : ''} />
      </button>
      {open && (
        <ol>
          {plan && <li className="plan">{(plan.steps as string[]).join(' → ')}</li>}
          {steps.map(s => (
            <li key={s.step_id}>
              <details><summary className={`step st-${s.status}`} onClick={() => setDetail({ kind: 'step', step: s, runId: run.id })}>
                <span className={`kind k-${s.kind}`}>{traceLabel(s.kind, locale)}</span>
                <span className="st-title">{traceLabel(s.title, locale)}</span>
                <span className="st-sum">{traceLabel(s.summary, locale)}</span>
                {s.ms !== undefined && <span className="ms">{s.ms} ms</span>}
              </summary><div className="step-evidence">{s.ref && <code>{s.ref}</code>}{s.detail && <p>{s.detail}</p>}{s.request_id && <small>ID · {s.request_id}</small>}{s.checks?.map((check,i) => <p key={i}>{check.ok ? "✓" : "!"} {check.text}</p>)}</div></details>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function RunBlock({ run, cardState, last }: { run: RunView; cardState: Map<number, string>; last: boolean }) {
  const { send, busy, online, locale, t } = useApp();
  const [why, setWhy] = useState<AgentEvent>();
  const [whyError, setWhyError] = useState('');
  const explain = async () => {
    if (why) { setWhy(undefined); return; }
    try { setWhy(await api<AgentEvent>('/explanations/'+encodeURIComponent(run.id))); }
    catch (e) { setWhyError((e as Error).message); }
  };
  const ts = run.events[0]?.ts;
  return (
    <div className="run">
      {run.user && <div className="bubble user"><p>{run.user}</p></div>}
      <Steps run={run} />
      {run.events.map(e => {
        switch (e.type) {
          case 'message': {
            const acts = (e.actions as Option[]) || [];
            const sugg = (e.suggestions as string[]) || [];
            return (
              <div key={e.id} className="bubble agent">
                <p>{String(e.text)}</p>
                {(acts.length > 0 || sugg.length > 0) && last && (
                  <div className="chips">
                    {acts.map(a => <button key={a.id} className="chip-btn" disabled={busy || !online} onClick={() => void send('', a.id)}><HelpCircle size={13} aria-hidden="true" />{a.label}</button>)}
                    {sugg.map(s => <button key={s} className="chip-btn" disabled={busy || !online} onClick={() => void send(s)}>{s}</button>)}
                  </div>
                )}
              </div>
            );
          }
          case 'clarify':
            return (
              <div key={e.id} className="bubble agent clarify">
                <p>{String(e.question)}</p>
                <div className="chips">
                  {((e.options as Option[]) || []).map(o => <button key={o.id} className="chip-btn opt" disabled={busy || !online || !last} onClick={() => void send('', o.id)}>{o.label}</button>)}
                </div>
              </div>
            );
          case 'template_offer': return last && <SavePaymentTemplate key={e.id} documentId={Number(e.document_id)} frequent={Boolean(e.frequent)}/>;
          case 'confirm_request': return <ConfirmCard key={e.id} card={e as unknown as Card} state={cardState.get(Number(e.document_id))} />;
          case 'doc_card': return <DocCard key={e.id} doc={e.document as DocView} role={e.role as string} />;
          case 'status_card': return <StatusCard key={e.id} items={e.items as DocView[]} />;
          case 'forecast_card': return <ForecastCard key={e.id} f={e as never} />;
          case 'list_card': return <ListCard key={e.id} kind={String(e.kind)} items={e.items as Record<string, unknown>[]} />;
          case 'rule_card': return <RuleCard key={e.id} rule={e.rule as Record<string, string>} />;
          case 'explanation': return <ExplanationCard key={e.id} ev={e} />;
          case 'error': return <ErrorCard key={e.id} ev={e} />;
          default: return null;
        }
      })}
      {run.events.some(e => e.type === 'done' || e.type === 'confirm_update') && !run.events.some(e => e.type === 'explanation') && <button className="chip-btn" onClick={() => void explain()}><HelpCircle size={14}/>{t.why}</button>}
      {why && <ExplanationCard ev={why}/>}
      {whyError && <p role="status">{whyError}</p>}
      {ts && <time className="ts">{fmtTime(ts, locale)}{run.events.some(e => e.type === 'done') ? '' : ' · ' + t.loading}</time>}
    </div>
  );
}

export function Assistant() {
  const { t, locale, events, send, busy, online, chatError, newChat, convId } = useApp();
  const [text, setText] = useState('');
  const end = useRef<HTMLDivElement>(null);
  const runs = useMemo(() => groupRuns(events), [events]);
  const cardState = useMemo(() => {
    const m = new Map<number, string>();
    for (const e of events) if (e.type === 'confirm_update') m.set(Number(e.document_id), String(e.status));
    return m;
  }, [events]);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: 'smooth' }); }, [events.length, busy]);
  const submit = () => { const m = text.trim(); if (!m || busy || !online) return; setText(''); void send(m); };
  return (
    <div className="assistant">
      <div className="chat-head">
        <h1>{t.assistant}</h1>
        <button className="icon-btn" onClick={newChat} aria-label={t.newChat} title={t.newChat}><Plus size={20} /></button>
      </div>
      <div className="chat-scroll" aria-live="polite">
        {!runs.length && (
          <div className="chat-empty">
            <Sparkles size={28} aria-hidden="true" />
            <p>{t.demoNote}</p>
            <div className="chips col">{SUGGESTIONS[locale].map(s => <button key={s} className="chip-btn" disabled={busy || !online} onClick={() => void send(s)}>{s}</button>)}</div>
          </div>
        )}
        {runs.map((r, i) => <RunBlock key={r.id + i} run={r} cardState={cardState} last={i === runs.length - 1} />)}
        {busy && <div className="typing" role="status" aria-label={t.loading}><i /><i /><i /></div>}
        {chatError && <ErrorBox text={chatError} />}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={e => { e.preventDefault(); submit(); }} data-conv={convId || ''}>
        <Voice onText={v => setText(current => [current,v].filter(Boolean).join(" "))}/>
        <textarea value={text} rows={1} maxLength={2000} placeholder={t.chatPlaceholder} aria-label={t.chatPlaceholder}
          onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); } }} />
        <button type="submit" className="send" disabled={!text.trim() || busy || !online} aria-label={t.send}><ArrowUp size={20} /></button>
      </form>
    </div>
  );
}

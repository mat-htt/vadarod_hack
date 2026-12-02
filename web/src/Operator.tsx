// Отдельная поверхность оператора демо: свой токен (в sessionStorage этой вкладки), сброс, сбои, стоп ИИ, профиль модели, трасса.
import { ArrowLeft, Power, RotateCcw, Server, Zap } from 'lucide-react';
import { useEffect, useState } from 'react';
import { operatorApi, type AuditRow } from './api';
import { fmtTime } from './i18n';
import { useApp } from './state';
import { BrandMark, DemoBadge, ErrorBox } from './ui/kit';

interface Status { profile: { profile: string; model?: string; base_url?: string; allow_public?: boolean }; model: Record<string, unknown>; ai_stopped: boolean; profiles: Record<string, { model: string | null; base_url: string | null }> }

export function Operator() {
  const { t, locale, refresh, go } = useApp();
  const [token, setToken] = useState(() => sessionStorage.getItem('sol62.op') || '');
  const [status, setStatus] = useState<Status>();
  const [err, setErr] = useState<string>();
  const [msg, setMsg] = useState<string>();
  const [trace, setTrace] = useState<{ agent: AuditRow[]; bank: { chainValid: boolean; items: Record<string, unknown>[] } }>();
  const [form, setForm] = useState({ profile: 'scripted', base_url: '', model: '', allow_public: false });
  const [filter, setFilter] = useState("");
  const [modelKey,setModelKey] = useState("");
  const [resetAsk, setResetAsk] = useState(false);

  const load = async (tk = token) => {
    try {
      const s = await operatorApi<Status>('/status', tk); setStatus(s); setErr(undefined);
      setForm({ profile: s.profile.profile, base_url: s.profile.base_url || '', model: s.profile.model || '', allow_public: !!s.profile.allow_public });
      setTrace(await operatorApi('/trace', tk));
    } catch (e) { setErr((e as Error).message); setStatus(undefined); }
  };
  useEffect(() => { if (token) void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const call = async (path: string, init: { method: string; json?: unknown }, done: string) => {
    try { await operatorApi(path, token, init); setMsg(done); setErr(undefined); await load(); await refresh(); }
    catch (e) { setErr((e as Error).message); }
  };

  const exportTrace = async () => {
    try {
      const records = await operatorApi('/trace?full=true',token);
      const url = URL.createObjectURL(new Blob([JSON.stringify(records,null,2)], {type:'application/json'}));
      const link=document.createElement('a'); link.href=url; link.download='bank-audit.json'; link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch (error) {setErr((error as Error).message);}
  };
  return (
    <div className="operator">
      <header className="topbar"><div className="brand"><BrandMark size={24} /><b>{t.operator}</b><DemoBadge /></div>
        <button className="btn btn-ghost sm" onClick={() => go({ tab: 'home' })}><ArrowLeft size={15} aria-hidden="true" />{t.home}</button></header>
      <main className="op-main">
        <form className="card" onSubmit={e => { e.preventDefault(); sessionStorage.setItem('sol62.op', token); void load(token); }}>
          <label>OPERATOR_TOKEN<input type="password" autoComplete="off" value={token} onChange={e => setToken(e.target.value)} /></label>
          <button className="btn btn-primary sm">OK</button>
          <small>Токен оператора задаётся на сервере переменной OPERATOR_TOKEN (.env), в браузере хранится только в этой вкладке.</small>
        </form>
        {err && <ErrorBox text={err} />}
        {msg && <p className="hint ok" role="status">{msg}</p>}
        {status && <>
          <section className="card">
            <h3><Zap size={16} aria-hidden="true" /> Сбой mock-банка</h3>
            <div className="actions">{[500, 502, 504].map(s => <button key={s} className="btn btn-ghost sm" onClick={() => void call('/fail-next', { method: 'POST', json: { status: s, count: 1 } }, `Следующий запрос вернёт ${s}`)}>HTTP {s}</button>)}</div>
          </section>
          <section className="card">
            <h3><Power size={16} aria-hidden="true" /> Стоп ИИ</h3>
            <p>{status.ai_stopped ? 'ИИ остановлен: новые задачи заблокированы, карточки завершаются вручную.' : 'ИИ работает.'}</p>
            <button className={`btn sm ${status.ai_stopped ? 'btn-primary' : 'btn-danger'}`} onClick={() => void call(`/ai-stop?stopped=${!status.ai_stopped}`, { method: 'POST' }, 'OK')}>{status.ai_stopped ? 'Включить ИИ' : 'Остановить ИИ'}</button>
          </section>
          <section className="card">
            <h3><Server size={16} aria-hidden="true" /> Профиль модели</h3>
            <p className="small">Текущий: <b>{status.profile.profile}</b> · проверка: {status.model.ok ? 'OK' : String(status.model.error || 'нет связи')}</p>
            <select className="select" aria-label="Режим модели" value={form.profile} onChange={e => { setModelKey(""); setForm({ profile: e.target.value, base_url: "", model: "", allow_public: false }); }}>
              <option value="scripted">scripted — без сети</option><option value="ollama">ollama — локально</option><option value="openai_compatible">openai_compatible</option>
            </select>
            {form.profile !== 'scripted' && <>
              <label>Ключ локального API (при необходимости)<input type="password" autoComplete="off" value={modelKey} onChange={e=>setModelKey(e.target.value)}/></label>
              <label>Адрес сервера<input value={form.base_url} placeholder={status.profiles[form.profile]?.base_url || ''} onChange={e => setForm({ ...form, base_url: e.target.value })} /></label>
              <label>Название модели<input value={form.model} placeholder={status.profiles[form.profile]?.model || ''} onChange={e => setForm({ ...form, model: e.target.value })} /></label>
            </>}
            <button className="btn btn-primary sm" onClick={() => {void call('/model', { method: 'POST', json: {...form,api_key:modelKey || undefined} }, 'Профиль сохранён');setModelKey('');}}>Сохранить</button>
            <small>Введённый ключ хранится в памяти агента до перезапуска. Для постоянной настройки используйте LLM_API_KEY в локальном .env.</small>
          </section>
          <section className="card">
            <h3><RotateCcw size={16} aria-hidden="true" /> Сброс демо-данных</h3>
            {!resetAsk ? <button className="btn btn-danger sm" onClick={() => setResetAsk(true)}>Сбросить…</button> : <div className="actions">
              <span>Все документы, чаты и журнал агента вернутся к исходным. Продолжить?</span>
              <button className="btn btn-danger sm" onClick={() => { setResetAsk(false); void call('/reset', { method: 'POST' }, 'Данные сброшены'); }}>Да, сбросить</button>
              <button className="btn btn-ghost sm" onClick={() => setResetAsk(false)}>{t.cancel}</button></div>}
          </section>
          {trace && <section className="card">
            <h3>Трасса (маскированная) · банковская цепочка аудита: {trace.bank.chainValid ? 'валидна' : 'НАРУШЕНА'}</h3>
            <label>Поиск по диалогу, запросу или документу<input value={filter} onChange={e => setFilter(e.target.value)}/></label>
            <button className="btn btn-ghost sm" onClick={() => void load()}>Обновить журнал</button>
            <button className="btn btn-ghost sm" onClick={()=>void exportTrace()}>Скачать полный журнал · JSON</button>
            <details><summary>Банковские события</summary>{trace.bank.items.filter(r => JSON.stringify(r).toLowerCase().includes(filter.toLowerCase())).map((r,i) => <pre className="pre" key={i}>{JSON.stringify(r,null,2)}</pre>)}</details>
            <ol className="audit">{trace.agent.filter(r => JSON.stringify(r).toLowerCase().includes(filter.toLowerCase())).map(r => <li key={r.seq}><time>{fmtTime(r.ts, locale)}</time><span className={`kind k-${r.kind}`}>{r.kind}</span><span>{r.action}{r.endpoint ? ' · ' + r.endpoint : ''}{r.status ? ' · ' + r.status : ''}{r.ms != null ? ` · ${r.ms} ms` : ''}{r.request_id ? ' · ' + r.request_id.slice(0, 8) : ''}<details><summary>Подробности</summary><pre className='pre'>{JSON.stringify(r,null,2)}</pre></details></span></li>)}</ol>
          </section>}
        </>}
      </main>
    </div>
  );
}

import { Bookmark, Plus, Trash2 } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { api } from '../api';
import { fmtMoney } from '../i18n';
import { useApp } from '../state';
import { Empty, ErrorBox, Loading } from './kit';

interface PaymentTemplate {
  id: string;
  name: string;
  payee: string;
  amount: string;
  purpose: string;
}

export function SavePaymentTemplate({ documentId, frequent = false }: { documentId: number; frequent?: boolean }) {
  const { online, locale } = useApp();
  const [name, setName] = useState('');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const label = { ru: 'Сохранить как шаблон', be: 'Захаваць як шаблон', en: 'Save as template' }[locale];

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setStatus('');
    try {
      const item = await api<PaymentTemplate>('/templates', { method: 'POST', json: { document_id: documentId, name } });
      setSaved(true);
      setStatus(({ru:'Шаблон сохранён',be:'Шаблон захаваны',en:'Template saved'})[locale] + ' · ' + item.name);
    } catch (error) {
      setStatus((error as Error).message);
    } finally { setBusy(false); }
  }

  return <section className="card template-offer">
    {frequent && <p>{({ru:'Вы уже подтверждали такой платёж. Сохраните его, чтобы в следующий раз сразу открыть черновик.',
      be:'Вы ўжо пацвярджалі такі плацёж. Можна захаваць яго як шаблон.',
      en:'You’ve confirmed this payment before. Save it to start from a draft next time.'})[locale]}</p>}
    {!saved && <details>
      <summary><Bookmark size={16} aria-hidden="true"/>{label}</summary>
      <form className="rule-config" onSubmit={save}>
        <label>{({ru:'Название (по желанию)',be:'Назва (неабавязкова)',en:'Name (optional)'})[locale]}
          <input value={name} onChange={e => setName(e.target.value)} maxLength={80}/></label>
        <button className="btn btn-primary sm" disabled={busy || !online}>{label}</button>
      </form>
    </details>}
    {status && <p role="status">{status}</p>}
  </section>;
}

export function PaymentTemplates() {
  const { locale, go, send, online, busy } = useApp();
  const [items, setItems] = useState<PaymentTemplate[]>();
  const [error, setError] = useState('');
  useEffect(() => {
    api<PaymentTemplate[]>('/templates').then(setItems).catch(e => setError(e.message));
  }, []);
  async function remove(id: string) {
    try {
      await api('/templates/' + id, { method: 'DELETE' });
      setItems(current => current?.filter(item => item.id !== id));
      setError('');
    } catch (e) { setError((e as Error).message); }
  }
  const labels = {
    ru: ['Сохраните принятый платёж из чата или из документа. Шаблон открывает новый черновик.', 'Подготовить черновик', 'Удалить шаблон'],
    be: ['Захавайце прыняты плацёж з чата або дакумента.', 'Падрыхтаваць чарнавік', 'Выдаліць шаблон'],
    en: ['Save an accepted payment from chat or Documents. A template opens a new draft.', 'Prepare draft', 'Delete template'],
  }[locale];
  return <div className="template-list">
    <p>{labels[0]}</p>
    {error && <ErrorBox text={error}/>}
    {!items && !error && <Loading/>}
    {items?.length === 0 && <Empty/>}
    {items?.map(item => <article className="card" key={item.id}>
      <div className="card-head"><b>{item.name}</b><span className="amount">{fmtMoney(item.amount, locale)}</span></div>
      <p>{item.payee} · {item.purpose}</p>
      <div className="actions">
        <button className="btn btn-primary sm" disabled={!online || busy} onClick={() => {
          go({tab:'assistant'}); void send(labels[1] + ' · ' + item.name, 'action:template=' + item.id);
        }}><Plus size={16}/>{labels[1]}</button>
        <button className="btn btn-ghost sm" disabled={!online} onClick={() => void remove(item.id)} aria-label={labels[2]}><Trash2 size={16}/></button>
      </div>
    </article>)}
  </div>;
}

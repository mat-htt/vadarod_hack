import { CalendarClock, Check, Pause, Plus } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { money } from './api';
import { Status } from './Chat';

export interface RuleDraft {
  recipient: string; purpose: string; amount: string; interval: 'weekly' | 'monthly'; start_date: string;
}

export interface Rule {
  id: string; name: string; amount: number; purpose: string; interval: RuleDraft['interval'];
  state: 'pending' | 'active' | 'paused'; next_date: string; last_conversation: string | null;
}

function localDate() {
  const values = new Intl.DateTimeFormat('en', {
    timeZone: 'Europe/Minsk', day: '2-digit', month: '2-digit', year: 'numeric',
  }).formatToParts(new Date());
  return ['year', 'month', 'day'].map((type) => values.find((value) => value.type === type)?.value).join('-');
}

export function Rules({ rules, busy, create, update, open }: {
  rules: Rule[]; busy: boolean; create: (rule: RuleDraft) => void;
  update: (rule: string, action: 'activate' | 'pause') => void; open: (id: string) => void;
}) {
  const [formOpen, setFormOpen] = useState(false);
  const [interval, setInterval] = useState<RuleDraft['interval']>('monthly');
  const [formError, setFormError] = useState('');
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const draft: RuleDraft = {
      recipient: String(data.get('recipient')).trim(),
      purpose: String(data.get('purpose')).trim(),
      amount: String(data.get('amount')).trim().replace(',', '.'),
      start_date: String(data.get('date')).trim(),
      interval,
    };
    if (!draft.recipient || !draft.purpose || !/^\d+(?:\.\d{1,2})?$/.test(draft.amount)
      || Number(draft.amount) <= 0 || !/^\d{4}-\d{2}-\d{2}$/.test(draft.start_date)) {
      setFormError('Укажите получателя, назначение, положительную сумму и дату в формате ГГГГ-ММ-ДД.');
      return;
    }
    setFormError('');
    create(draft);
  }
  return <section className="admin-card">
    <div className="admin-controls">
      <div><h2>Автоплатежи</h2><p>По расписанию создаётся черновик. Каждый платёж нужно подтвердить в чате.</p></div>
      <button className="button secondary" type="button" aria-expanded={formOpen} onClick={() => setFormOpen(!formOpen)}>
        <Plus size={15} />Правило
      </button>
    </div>
    {formOpen && <form className="rule-form" onSubmit={submit} noValidate>
      <label>Контрагент<input name="recipient" placeholder="Например, ООО Вектор" maxLength={200} required /></label>
      <label>Сумма, BYN<input name="amount" inputMode="decimal" placeholder="100,00" required maxLength={16} /></label>
      <label>Назначение<input name="purpose" placeholder="Оплата услуг" maxLength={240} required /></label>
      <label>Дата первого запуска<input name="date" defaultValue={localDate()} placeholder="ГГГГ-ММ-ДД"
        pattern="[0-9]{4}-[0-9]{2}-[0-9]{2}" maxLength={10} required /></label>
      <div className="admin-buttons tax-options" role="group" aria-label="Периодичность">
        {([['weekly', 'Раз в неделю'], ['monthly', 'Раз в месяц']] as const).map(([value, name]) =>
          <button type="button" className="button secondary" key={value} aria-pressed={interval === value}
            onClick={() => setInterval(value)}>{name}</button>)}
      </div>
      <button type="submit" className="button primary" disabled={busy}>Подготовить правило</button>
      {formError && <div className="chat-alert" role="alert"><Status tone="error" />{formError}</div>}
    </form>}
    {!rules.length && <p className="empty-state"><CalendarClock size={17} />Правил пока нет.</p>}
    <ul className="recurring-list">
      {rules.map((rule) => <li key={rule.id}>
        <div><strong>{rule.name} · {money(rule.amount)}</strong>
          <small>{rule.purpose} · {rule.interval === 'weekly' ? 'еженедельно' : 'ежемесячно'} · {rule.next_date}</small></div>
        <div className="recurring-actions">
          <Status tone={rule.state === 'active' ? 'success' : 'info'}>
            {rule.state === 'active' ? 'Активно' : rule.state === 'pending' ? 'Ожидает подтверждения' : 'Приостановлено'}
          </Status>
          {rule.last_conversation && <button className="button secondary" type="button" disabled={busy}
            onClick={() => open(rule.last_conversation!)}>Открыть черновик</button>}
          <button className="button secondary" type="button" disabled={busy}
            onClick={() => update(rule.id, rule.state === 'active' ? 'pause' : 'activate')}>
            {rule.state === 'active' ? <Pause size={15} /> : <Check size={15} />}
            {rule.state === 'active' ? 'Приостановить' : rule.state === 'pending' ? 'Подтвердить правило' : 'Возобновить'}
          </button>
        </div>
      </li>)}
    </ul>
  </section>;
}

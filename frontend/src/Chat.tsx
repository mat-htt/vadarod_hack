import {
  BadgeInfo, BarChart3, ChevronRight, CornerDownLeft, Layers3, List, ReceiptText, Send, Sparkles, Wallet,
} from 'lucide-react';
import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from 'react';
import { ActionCard } from './ActionCard';
import { TransactionList } from './TransactionList';
import { BrandMark, Status } from './Ui';
import { bankAccount, clockTime, money, type Action, type Message } from './api';

const quickActions = [
  { label: 'Проверить баланс', description: 'Доступный остаток', icon: Wallet, prompt: 'Сколько на расчётном счёте?' },
  { label: 'Выписка за неделю', description: 'Поступления и списания', icon: List, prompt: 'Покажи выписку за неделю' },
  { label: 'Оплатить контрагенту', description: 'Черновик платежа', icon: ReceiptText, prompt: 'Оплати аренду 1 200 рублей ИП Сидоров' },
  { label: 'Оплатить пакет', description: 'Платежи с условием остатка', icon: Layers3, prompt: 'Оплати ООО Вектор 850 рублей; ООО Орбита 450 рублей, чтобы осталось не меньше 9 000 рублей' },
];

const otherRequests = [
  ['Крупнейшие плательщики', 'Кто больше всех платит за неделю?'],
  ['Расходы по категориям', 'Покажи расходы по категориям'],
  ['Налоги за квартал', 'Рассчитай налоги за квартал'],
  ['Взносы в ФСЗН', 'Рассчитай взносы в ФСЗН за квартал'],
  ['Прогноз кассового разрыва', 'Покажи прогноз кассового разрыва'],
  ['Платёж через ЕРИП', 'Оплати через ЕРИП 85 рублей'],
];

interface ChatProps {
  messages: Message[]; busy: boolean; error: string; stopped: boolean; state: string;
  conversationId?: string; send: (text: string) => void; act: (action: Action, target: string) => void;
}

function ChatMessage({ item, current, state, busy, stopped, act, conversationId }: {
  item: Message; current: boolean; state: string; busy: boolean; stopped: boolean; conversationId?: string; act: ChatProps['act'];
}) {
  const time = item.created_at && <time dateTime={item.created_at}>{clockTime(item.created_at)}</time>;
  if (item.speaker === 'user') return <div className="message-user"><p>{item.text}</p>{time}</div>;
  const maximum = Math.max(...(item.chart || []).map((row) => row.amount), 1);
  return <article className="message-assistant">
    <div className="reply-avatar"><BrandMark /></div>
    <div className="reply-content">
      <div className="message-meta"><span>Vadarod AI</span>{time}</div>
      {(item.status === 'error' || (item.status === 'success' && !item.payment)) &&
        <Status tone={item.status === 'error' ? 'error' : 'done'} />}
      {item.transactions ? <h3 className="reply-title">{item.text}</h3> : <p className="reply-text">{item.text}</p>}
      {item.account && <dl className="inline-account">
        <div><dt>{item.account.name}</dt><dd>{bankAccount(item.account.iban)}</dd></div>
        <strong>{money(item.account.balance)}</strong>
      </dl>}
      {!!item.transactions?.length && <TransactionList items={item.transactions} />}
      {!!item.ranking?.length && <ol className="financial-list" aria-label="Крупнейшие плательщики">
        {item.ranking.map((row, index) => <li key={row.name}>
          <span className="tx-icon">{index + 1}</span><strong className="tx-description">{row.name}</strong>
          <strong className="money">{money(row.amount)}</strong>
        </li>)}
      </ol>}
      {item.chart && <div className="chart">
        {item.chart.length === 0 && <p>Расходов за период нет.</p>}
        {item.chart.map((row) => <div key={row.name} className="chart-row">
          <div><strong>{row.name}</strong><span>{money(row.amount)}</span></div>
          <div className="chart-track" aria-hidden="true"><span style={{ '--portion': (row.amount / maximum * 100) + '%' } as CSSProperties} /></div>
        </div>)}
      </div>}
      {item.calculation && <section className="calculation">
        <h4><BarChart3 size={17} />{item.calculation.label}</h4>
        <p>{item.calculation.formula} = <strong>{money(item.calculation.amount)}</strong></p>
        <small>{item.calculation.note}</small>
      </section>}
      {!!item.choices?.length && <div className="choices">
        {item.choices.map((choice, index) => <button type="button" className="choice" key={choice.id}
          disabled={busy || stopped || !current || state !== 'gather'} onClick={() => act('select', choice.id)}>
          <span className="tx-icon">{index + 1}</span>
          <span><strong>{choice.name}</strong><small>УНП {choice.unp} · {bankAccount(choice.iban)}</small></span>
          <ChevronRight size={17} />
        </button>)}
      </div>}
      {item.cancel && current && conversationId && state === 'gather' &&
        <button type="button" className="button secondary mt-3" disabled={busy} onClick={() => act('cancel', conversationId)}>
          Отменить подготовку
        </button>}
      {item.payment && <ActionCard payment={item.payment} warnings={item.warnings}
        pending={!!item.actionable && current && state === 'confirm'} busy={busy} stopped={stopped} onAction={act} />}
    </div>
  </article>;
}

export function Chat({ messages, busy, error, stopped, state, conversationId, send, act }: ChatProps) {
  const [text, setText] = useState('');
  const [examples, setExamples] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const activePayment = messages.findLastIndex((item) => item.actionable);
  useEffect(() => {
    const area = scroll.current;
    const items = transcript.current;
    if (!area || !items) return;
    if (busy || error) {
      area.scrollTop = area.scrollHeight;
      return;
    }
    const last = items.lastElementChild;
    if (last instanceof HTMLElement) {
      const offset = last.getBoundingClientRect().top - area.getBoundingClientRect().top;
      area.scrollTop += offset - 14;
    }
  }, [messages, busy, error]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (text.trim() && !busy) {
      send(text.trim());
      setText('');
      setExamples(false);
    }
  }
  return <section id="chat-panel" className="chat-column" aria-label="Чат с ассистентом">
    <div className="chat-scroll" ref={scroll}>
      {!messages.length && <div className="welcome">
        <div className="assistant-mark"><BrandMark /></div>
        <h2>AI-агент для <span>бизнес-банка</span></h2>
        <p>Проверьте баланс, запросите выписку или подготовьте платёж прямо в чате.</p>
        <div className="quick-grid">
          {quickActions.map(({ label, description, icon: Icon, prompt }) => <button type="button" key={label}
            className="quick-card" disabled={busy} onClick={() => send(prompt)}>
            <span className="quick-icon"><Icon size={20} strokeWidth={1.7} /></span>
            <span><strong>{label}</strong><small>{description}</small></span>
            <ChevronRight className="quick-chevron" size={16} />
          </button>)}
        </div>
      </div>}
      {messages.length > 0 && <div className="messages" ref={transcript} aria-live="polite">
        {messages.map((item, index) => <ChatMessage key={index} item={item}
          current={index === (state === 'confirm' ? activePayment : messages.length - 1)}
          state={state} busy={busy} stopped={stopped} act={act} conversationId={conversationId} />)}
      </div>}
      {busy && messages.length > 0 && <p className="working" role="status"><span className="spinner" />Обрабатываю запрос</p>}
      {error && <div className="chat-alert" role="alert"><Status tone="error" />{error}</div>}
    </div>
    <div className="composer-dock">
      <div className="composer-wrap">
        {examples && <div className="examples" id="more-requests">
          {otherRequests.map(([label, prompt]) => <button type="button" className="button secondary" key={label}
            disabled={busy} onClick={() => { send(prompt); setExamples(false); }}>{label}</button>)}
        </div>}
        <form className="composer" onSubmit={submit}>
          <label className="sr-only" htmlFor="chat-input">Сообщение ассистенту</label>
          <textarea id="chat-input" rows={1} maxLength={2000} value={text} placeholder="Напишите, что нужно сделать..."
            onChange={(event) => setText(event.target.value)} onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }} />
          <div className="composer-controls">
            <button type="button" className="examples-button" aria-controls={examples ? 'more-requests' : undefined}
              aria-expanded={examples} onClick={() => setExamples(!examples)}><Sparkles size={15} />Примеры запросов</button>
            <span className="key-hint" aria-hidden="true"><CornerDownLeft size={13} />Enter</span>
          </div>
          <button type="submit" className="send-button" aria-label="Отправить" disabled={busy || !text.trim()}><Send size={18} /></button>
        </form>
        <p className="composer-note"><BadgeInfo size={13} /> Списание требует подтверждения</p>
      </div>
      <img className="composer-mascot" src="/mascot.webp" alt="" width="162" height="162" />
    </div>
  </section>;
}

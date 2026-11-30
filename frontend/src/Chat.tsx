import {
  AlertCircle, ArrowDownLeft, ArrowUpRight, BadgeInfo, BarChart3, Check, ChevronRight, CircleHelp,
  CornerDownLeft, Layers3, List, ReceiptText, Send, Sparkles, Wallet,
} from 'lucide-react';
import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from 'react';
import { bankAccount, money, operationTime, type Action, type Message, type Reply, type Tone } from './api';

const QUICK_ACTIONS = [
  { label: 'Проверить баланс', description: 'Остаток на расчётном счёте', icon: Wallet, prompt: 'Сколько на расчётном счёте?' },
  { label: 'Выписка за неделю', description: 'Поступления и списания', icon: List, prompt: 'Покажи выписку за неделю' },
  { label: 'Оплатить контрагенту', description: 'Найти получателя и создать черновик', icon: ReceiptText, prompt: 'Оплати аренду 1 200 рублей ИП Сидоров' },
  { label: 'Оплатить пакет', description: 'Несколько платежей с условием остатка', icon: Layers3, prompt: 'Оплати ООО Вектор 850 рублей; ООО Орбита 450 рублей, чтобы осталось не меньше 9 000 рублей' },
];

const OTHER_REQUESTS = [
  ['Крупнейшие плательщики', 'Кто больше всех платит за неделю?'],
  ['Расходы по категориям', 'Покажи расходы по категориям'],
  ['Налоги за квартал', 'Рассчитай налоги за квартал'],
  ['Взносы в ФСЗН', 'Рассчитай взносы в ФСЗН за квартал'],
  ['Прогноз кассового разрыва', 'Покажи прогноз кассового разрыва'],
  ['Платёж через ЕРИП', 'Оплати через ЕРИП 85 рублей'],
];

export function Status({ tone, children }: { tone: Tone; children?: string }) {
  const icon = { success: Check, error: AlertCircle, info: BadgeInfo }[tone];
  const Icon = icon;
  return <span className={'status status-' + tone}><Icon size={15} />{children || {
    success: 'Выполнено', error: 'Ошибка', info: 'Информация',
  }[tone]}</span>;
}

interface ChatProps {
  messages: Message[]; busy: boolean; error: string; stopped: boolean; state: string;
  conversationId?: string; send: (text: string) => void; act: (action: Action, target: string) => void;
}

function ReplyContent({ reply, current, state, busy, stopped, act, conversationId }: {
  reply: Reply; current: boolean; state: string; busy: boolean; stopped: boolean;
  act: ChatProps['act']; conversationId?: string;
}) {
  const payment = reply.payment;
  const maximum = Math.max(...(reply.chart || []).map((item) => item.amount), 1);
  return <>
    {reply.status && <Status tone={reply.status} />}
    <p className="reply-text">{reply.text}</p>
    {reply.account && <dl className="inline-account">
      <div><dt>{reply.account.name}</dt><dd>{bankAccount(reply.account.iban)}</dd></div>
      <strong>{money(reply.account.balance)}</strong>
    </dl>}
    {!!reply.transactions?.length && <ul className="financial-list" aria-label="Операции">
      {reply.transactions.map((tx) => <li key={tx.id}>
        <span className="tx-icon">{tx.amount > 0 ? <ArrowDownLeft size={17} /> : <ArrowUpRight size={17} />}</span>
        <span><strong>{tx.name}</strong><small>{tx.purpose} · {operationTime(tx.date)}</small></span>
        <strong className="money">{tx.amount > 0 ? '+' : '−'}{money(Math.abs(tx.amount))}</strong>
      </li>)}
    </ul>}
    {!!reply.ranking?.length && <ol className="financial-list" aria-label="Крупнейшие плательщики">
      {reply.ranking.map((row, index) => <li key={row.name}>
        <span className="tx-icon">{index + 1}</span><strong>{row.name}</strong><strong className="money">{money(row.amount)}</strong>
      </li>)}
    </ol>}
    {!!reply.chart && <div className="chart">
      {reply.chart.length === 0 && <p>Расходов за период нет.</p>}
      {reply.chart.map((row) => <div key={row.name} className="chart-row">
        <div><strong>{row.name}</strong><span>{money(row.amount)}</span></div>
        <div className="chart-track" aria-hidden="true"><span style={{ '--portion': (row.amount / maximum * 100) + '%' } as CSSProperties} /></div>
      </div>)}
    </div>}
    {reply.calculation && <section className="calculation">
      <BarChart3 size={18} /><h4>{reply.calculation.label}</h4>
      <p>{reply.calculation.formula} = <strong>{money(reply.calculation.amount)}</strong></p>
      <small>{reply.calculation.note}</small>
    </section>}
    {!!reply.choices?.length && <div className="choices">
      {reply.choices.map((choice, index) => <button type="button" className="choice" key={choice.id}
        disabled={busy || stopped || !current || state !== 'gather'} onClick={() => act('select', choice.id)}>
        <span className="tx-icon">{index + 1}</span>
        <span><strong>{choice.name}</strong><small>УНП {choice.unp} · {bankAccount(choice.iban)}</small></span>
        <ChevronRight size={18} />
      </button>)}
    </div>}
    {reply.cancel && current && conversationId && state === 'gather' &&
      <button type="button" className="button secondary mt-3" disabled={busy} onClick={() => act('cancel', conversationId)}>Отменить подготовку</button>}
    {payment && <section className="payment-card" aria-label={payment.items.length > 1 ? 'Карточка пакета' : 'Карточка платежа'}>
      <div className="payment-title">
        <div><strong>{payment.items.length > 1 ? 'Пакет платежей' : 'Платёжное поручение'}</strong><small>Расчётный счёт · {payment.items.length > 1 ? payment.items.length + ' получателя' : 'BYN'}</small></div>
        <Status tone={payment.status === 'executed' ? 'success' : payment.status === 'failed' ? 'error' : 'info'}>
          {payment.status === 'executed' ? 'Проведено' : payment.status === 'failed' ? 'Отклонено' : 'Черновик'}
        </Status>
      </div>
      <ul className="payment-items">
        {payment.items.map((item, index) => <li key={index}>
          <div><strong>{item.name}</strong><small>{item.purpose} · {item.method === 'erip' ? 'ЕРИП' : 'Банковский перевод'}</small>
            <small>УНП {item.unp} · {bankAccount(item.iban)}</small></div><strong>{money(item.amount)}</strong>
        </li>)}
      </ul>
      <dl className="payment-totals">
        <div><dt>Всего к списанию</dt><dd>{money(payment.total)}</dd></div>
        {payment.reserve > 0 && <div><dt>Минимальный остаток</dt><dd>{money(payment.reserve)}</dd></div>}
        {payment.status === 'executed' && payment.total_after != null && <div><dt>Остаток после списания</dt><dd>{money(payment.total_after)}</dd></div>}
        {payment.status === 'draft' && payment.validation && <div><dt>Расчётный остаток</dt><dd>{money(payment.validation.balance_after)}</dd></div>}
      </dl>
      {reply.warnings?.map((warning) => <p className="payment-warning" key={warning}><CircleHelp size={16} />{warning}</p>)}
      {reply.actionable && current && state === 'confirm' && <div className="payment-actions">
        <button type="button" className="button primary" disabled={busy} onClick={() => act('confirm', payment.id)}>
          <Check size={16} />{stopped ? 'Подтвердить вручную' : 'Подтвердить'}
        </button>
        <button type="button" className="button secondary" disabled={busy} onClick={() => act('decline', payment.id)}>Отказаться</button>
      </div>}
    </section>}
  </>;
}

export function Chat({ messages, busy, error, stopped, state, conversationId, send, act }: ChatProps) {
  const [text, setText] = useState('');
  const [examples, setExamples] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const activePayment = messages.findLastIndex((item) => item.actionable);
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'end' }); }, [messages, busy, error]);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (text.trim() && !busy) {
      send(text.trim());
      setText('');
      setExamples(false);
    }
  }
  return <section id="chat-panel" className="chat-column" aria-label="Чат с ассистентом">
    <div className="chat-scroll">
      {!messages.length && <div className="welcome">
        <div className="assistant-mark"><Sparkles size={29} strokeWidth={1.7} /></div>
        <h1>Чем помочь вашему бизнесу?</h1>
        <p>Проверьте счёт, найдите операции или подготовьте платёж. Ассистент проведёт вас по шагам.</p>
        <div className="quick-grid">
          {QUICK_ACTIONS.map(({ label, description, icon: Icon, prompt }) => <button type="button" key={label}
            className="quick-card" disabled={busy} onClick={() => send(prompt)}>
            <span className="quick-icon"><Icon size={19} strokeWidth={1.8} /></span>
            <span><strong>{label}</strong><small>{description}</small></span>
            <ChevronRight className="quick-chevron" size={17} />
          </button>)}
        </div>
      </div>}
      {messages.length > 0 && <div className="messages" aria-live="polite">
        {messages.map((item, index) => item.speaker === 'user'
          ? <div className="message-user" key={index}><p>{item.text}</p></div>
          : <article className="message-assistant" key={index}>
            <div className="reply-icon"><Sparkles size={17} /></div>
            <div className="reply-content"><ReplyContent reply={item} current={index === (state === 'confirm' ? activePayment : messages.length - 1)}
              state={state} busy={busy} stopped={stopped} act={act} conversationId={conversationId} /></div>
          </article>)}
        {busy && <p className="working" role="status"><span className="spinner" />Ассистент обрабатывает запрос</p>}
      </div>}
      {error && <div className="chat-alert" role="alert"><Status tone="error" />{error}</div>}
      {messages.length > 0 && <div ref={end} />}
    </div>
    <div className="composer-wrap">
      {examples && <div className="examples" id="more-requests">
        {OTHER_REQUESTS.map(([label, prompt]) => <button type="button" className="button secondary" key={label}
          disabled={busy} onClick={() => { send(prompt); setExamples(false); }}>{label}</button>)}
      </div>}
      <form className="composer" onSubmit={submit}>
        <label className="sr-only" htmlFor="chat-input">Сообщение ассистенту</label>
        <textarea id="chat-input" rows={2} maxLength={2000} value={text} placeholder="Напишите, что нужно сделать…"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }} />
        <div className="composer-controls">
          <button type="button" className="examples-button" aria-controls={examples ? 'more-requests' : undefined}
            aria-expanded={examples} onClick={() => setExamples(!examples)}><Sparkles size={15} />Примеры запросов</button>
          <div><span className="key-hint"><CornerDownLeft size={12} /> Enter</span>
            <button type="submit" className="send-button" aria-label="Отправить" disabled={busy || !text.trim()}><Send size={18} /></button></div>
        </div>
      </form>
      <p className="composer-note">Демонстрационный банк · Платежи требуют подтверждения</p>
    </div>
  </section>;
}

import { AlertCircle, Check, ChevronRight, Circle, Layers3, Minus, Wallet } from 'lucide-react';
import { bankAccount, money, type Action, type Payment, type Reply } from './api';
import { Status } from './Ui';

type StepState = 'done' | 'pending' | 'blocked' | 'error';

export interface OperationStep {
  title: string;
  detail: string;
  state: StepState;
}

const stepStatus = {
  done: ['Выполнено', Check],
  pending: ['Ожидает', Circle],
  blocked: ['Пропущено', Minus],
  error: ['Ошибка', AlertCircle],
} as const;

export function paymentSteps(payment: Payment, pending: boolean): OperationStep[] {
  const submitted = payment.status !== 'draft';
  const carriedOut = payment.status === 'executed';
  const refused = payment.reason === 'USER_DECLINED';
  const ready = payment.validation != null;
  let approval: OperationStep;
  if (submitted) {
    approval = { title: 'Подтверждение', detail: 'Получено согласие пользователя.', state: 'done' };
  } else if (pending) {
    approval = { title: 'Подтверждение', detail: 'Пользователь проверяет и подтверждает поручение.', state: 'pending' };
  } else {
    approval = { title: 'Подтверждение', detail: refused ? 'Пользователь отказался от проведения.'
      : ready ? 'Этот черновик больше не ожидает решения.' : 'Запрос не отправлен из-за ошибки проверки.', state: 'blocked' };
  }
  return [
    { title: 'Реквизиты получателей', detail: payment.items.length === 1 ? 'УНП и IBAN получателя проверены.'
      : 'УНП и IBAN всех получателей проверены.', state: 'done' },
    { title: 'Лимит и остаток', detail: ready
      ? 'Расчётный остаток — ' + money(payment.validation!.balance_after) + '.'
      : 'Сумма или условие остатка не прошли проверку.', state: ready ? 'done' : 'error' },
    approval,
    { title: 'Исполнение', detail: carriedOut ? 'Списание отражено по счёту.'
      : submitted ? 'Списание отклонено банком.' : pending ? 'Банк повторит проверку после подтверждения.'
      : 'Деньги остались на счёте.', state: carriedOut ? 'done' : submitted ? 'error' : pending ? 'pending' : 'blocked' },
  ];
}

export function PaymentStatus({ payment, pending }: { payment: Payment; pending: boolean }) {
  if (payment.status === 'executed') return <Status tone="done">Проведено</Status>;
  if (payment.status === 'failed' || !payment.validation) return <Status tone="error">Отклонено</Status>;
  if (payment.reason === 'USER_DECLINED') return <Status tone="info">Отменено</Status>;
  return <Status tone="waiting">{pending ? 'Черновик' : 'В истории'}</Status>;
}

export function PaymentSteps({ steps, compact = false }: { steps: OperationStep[]; compact?: boolean }) {
  return <ol className={'payment-steps' + (compact ? ' steps-compact' : '')} aria-label="Шаги операции">
    {steps.map((step) => {
      const [label, Icon] = stepStatus[step.state];
      return <li key={step.title} className={'step-' + step.state}>
        <span className="step-marker"><Icon size={14} aria-hidden="true" /></span>
        <div><strong>{step.title}</strong><p>{step.detail}</p></div>
        {!compact && <span className="step-label">{label}</span>}
        {compact && <span className="sr-only">{label}</span>}
      </li>;
    })}
  </ol>;
}

export function ActionCard({ payment, warnings, pending, busy, stopped, onAction }: {
  payment: Payment; warnings?: Reply['warnings']; pending: boolean; busy: boolean; stopped: boolean;
  onAction: (action: Action, target: string) => void;
}) {
  const isBatch = payment.items.length > 1;
  return <section className="action-card" aria-label={isBatch ? 'Карточка пакета' : 'Карточка платежа'}>
    <header className="action-card-heading">
      <div className="card-title"><span className="card-icon"><Layers3 size={17} /></span>
        <div><h3>Цепочка действий</h3><p>{isBatch ? 'Пакет платежей' : 'Платёжное поручение'}</p></div>
      </div>
      <PaymentStatus payment={payment} pending={pending} />
    </header>
    <dl className="transfer-summary">
      <div><dt>Со счёта</dt><dd><Wallet size={14} />Расчётный</dd></div>
      <ChevronRight className="transfer-arrow" size={16} aria-hidden="true" />
      <div><dt>{isBatch ? 'Получателей' : 'Получатель'}</dt>
        <dd>{isBatch ? payment.items.length : payment.items[0]?.name}</dd></div>
      <div><dt>Сумма</dt><dd className="transfer-amount">{money(payment.total)}</dd></div>
    </dl>
    <PaymentSteps steps={paymentSteps(payment, pending)} />
    <details className="requisites">
      <summary><ChevronRight size={13} aria-hidden="true" /><span>Реквизиты {isBatch ? 'и суммы' : 'платежа'}</span></summary>
      <ul className="payment-items">
        {payment.items.map((item, index) => <li key={index}>
          <div><strong>{item.name}</strong><small>{item.purpose} · {item.method === 'erip' ? 'ЕРИП' : 'Банковский перевод'}</small>
            <small>УНП {item.unp} · {bankAccount(item.iban)}</small></div><strong>{money(item.amount)}</strong>
        </li>)}
      </ul>
    </details>
    {(payment.reserve > 0 || payment.total_after != null) && <dl className="payment-totals">
      {payment.reserve > 0 && <div><dt>Минимальный остаток</dt><dd>{money(payment.reserve)}</dd></div>}
      {payment.total_after != null && <div><dt>Остаток после списания</dt><dd>{money(payment.total_after)}</dd></div>}
    </dl>}
    {warnings?.map((warning) => <p className="payment-warning" key={warning}><AlertCircle size={16} />{warning}</p>)}
    {pending && <footer className="payment-actions">
      <button type="button" className="button primary" disabled={busy} onClick={() => onAction('confirm', payment.id)}>
        <Check size={17} />{stopped ? 'Подтвердить вручную' : 'Подтвердить'}
      </button>
      <button type="button" className="button secondary" disabled={busy} onClick={() => onAction('decline', payment.id)}>Отказаться</button>
    </footer>}
  </section>;
}

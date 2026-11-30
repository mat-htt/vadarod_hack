import { Activity, BadgeInfo, CreditCard, FileText, Info, RotateCcw, Wallet } from 'lucide-react';
import { PaymentStatus, PaymentSteps, paymentSteps } from './ActionCard';
import { TraceRows } from './Admin';
import { TransactionList } from './TransactionList';
import { amount, bankAccount, money, type Account, type AuditRow, type Model, type Payment, type Transaction } from './api';

export function DetailsPanel({ account, transactions, payment, pending, busy, showStatement }: {
  account?: Account; transactions: Transaction[]; payment?: Payment; pending: boolean; busy: boolean; showStatement: () => void;
}) {
  return <div className="details-content">
    <div className="rail-heading"><div><Wallet size={19} /><h2>Бизнес-счёт</h2></div></div>
    <section className="account-card" aria-label="Доступный остаток">
      <div className="account-card-heading"><span className="account-icon"><CreditCard size={18} /></span><span>Расчётный счёт</span></div>
      <p>Доступный остаток</p>
      <div className="balance">{account ? amount(account.balance) : '—'} <small>BYN</small></div>
      {account && <div className="account-number" title={bankAccount(account.iban)}>•••• {account.iban.slice(-4)}</div>}
    </section>
    {payment && <>
      <section className="detail-card">
        <h3><FileText size={17} />Детали операции</h3>
        <dl className="detail-table">
          <div><dt>Операция</dt><dd>{payment.items.length > 1 ? 'Пакет платежей' : 'Платёж'}</dd></div>
          <div><dt>Сумма</dt><dd>{money(payment.total)}</dd></div>
          <div><dt>Откуда</dt><dd>{account ? 'Расчётный · ' + account.iban.slice(-4) : 'Расчётный счёт'}</dd></div>
          <div><dt>Получатель</dt><dd>{payment.items.length > 1 ? payment.items.length + ' получателя' : payment.items[0]?.name}</dd></div>
          {payment.reserve > 0 && <div><dt>Порог остатка</dt><dd>{money(payment.reserve)}</dd></div>}
          <div><dt>Статус</dt><dd><PaymentStatus payment={payment} pending={pending} /></dd></div>
        </dl>
      </section>
      <section className="detail-card">
        <h3><Info size={17} />Объяснение</h3>
        <PaymentSteps steps={paymentSteps(payment, pending)} compact />
      </section>
    </>}
    <section className="detail-card recent-operations">
      <h3><Activity size={17} />Последние операции</h3>
      {transactions.length > 0 ? <TransactionList items={transactions} compact label="Недавние операции по счёту" />
        : <p className="empty-state">Операций пока нет.</p>}
      <button type="button" className="rail-link" disabled={busy} onClick={showStatement}>Открыть выписку</button>
    </section>
  </div>;
}

export function TracePanel({ rows, model, busy, refresh }: {
  rows: AuditRow[]; model?: Model; busy: boolean; refresh: () => void;
}) {
  return <div className="details-content trace-content">
    <div className="rail-heading">
      <div><Activity size={19} /><h2>Трассировка</h2></div>
      <button type="button" className="icon-button" aria-label="Обновить трассировку" onClick={refresh} disabled={busy}><RotateCcw size={17} /></button>
    </div>
    {model && <div className="model-meta"><BadgeInfo size={15} />{model.model} · {model.prompt_version}</div>}
    <TraceRows rows={rows} />
  </div>;
}

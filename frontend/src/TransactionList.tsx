import { ArrowDownLeft, ArrowUpRight } from 'lucide-react';
import { money, operationTime, type Transaction } from './api';

export function TransactionList({ items, compact = false, label = 'Операции' }: {
  items: Transaction[]; compact?: boolean; label?: string;
}) {
  return <ul className={'financial-list' + (compact ? ' financial-compact' : '')} aria-label={label}>
    {items.map((item) => {
      const incoming = item.amount > 0;
      const Icon = incoming ? ArrowDownLeft : ArrowUpRight;
      return <li key={item.id}>
        <span className={'tx-icon' + (incoming ? ' tx-incoming' : '')}><Icon size={compact ? 14 : 17} /></span>
        <span className="tx-description">
          <strong>{item.name}</strong>
          <small>{compact ? item.category : item.purpose + ' · ' + operationTime(item.date)}</small>
        </span>
        <strong className={'money' + (incoming ? ' money-incoming' : '')}>{incoming ? '+' : '−'}{money(Math.abs(item.amount))}</strong>
      </li>;
    })}
  </ul>;
}

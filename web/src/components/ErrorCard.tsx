const TITLES: Record<string, string> = {
  INSUFFICIENT_FUNDS: 'Не хватает средств',
  DAILY_LIMIT_EXCEEDED: 'Превышен дневной лимит',
  INVALID_UNP: 'Неверный УНП',
  INVALID_IBAN: 'Неверный IBAN',
  INVALID_AMOUNT: 'Неверная сумма',
  TOKEN_INVALID: 'Подтверждение недействительно',
  TOKEN_EXPIRED: 'Подтверждение устарело',
  DUPLICATE_PAYMENT: 'Такой платёж уже был',
  BANK_UNAVAILABLE: 'Банк не отвечает',
  NOT_FOUND: 'Не найдено',
}

interface Props {
  code?: string
  title?: string
  reason: string
  options?: string[]
}

export function ErrorCard({ code, title, reason, options = [] }: Props) {
  return (
    <section role="alert" className="rounded-card bg-danger-soft p-5">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-[16px] font-semibold text-danger">
          {title ?? (code && TITLES[code]) ?? 'Не получилось'}
        </h3>
        {code && <code className="rounded-full bg-surface px-2.5 py-0.5 font-mono text-[11px] text-muted">{code}</code>}
      </div>
      <p className="mt-1.5 text-[14px] text-text">{reason}</p>
      {options.length > 0 && (
        <>
          <p className="mt-3 text-[13px] font-medium text-muted">Что можно сделать</p>
          <ul className="mt-1.5 grid gap-1.5">
            {options.map((o, i) => (
              <li key={i} className="rounded-ctl bg-surface px-3.5 py-2.5 text-[14px]">
                {o}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

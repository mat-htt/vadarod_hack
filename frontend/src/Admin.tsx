import { Activity, BadgeInfo, CircleHelp, PanelRightClose, Play, RotateCcw, Shield, X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { Status } from './Chat';
import { money, operationTime, type AdminPayment, type AuditRow, type Model } from './api';

const SCENARIOS = [
  ['balance', 'Баланс'], ['ambiguous', 'Два получателя'], ['batch', 'Пакет с остатком'],
  ['shortage', 'Нехватка средств'], ['unknown', 'Неизвестный контрагент'], ['declined', 'Отказ банка'],
];
export const STATE_NAMES: Record<string, string> = {
  intent: 'Распознавание', gather: 'Сбор данных', validate: 'Проверка', confirm: 'Подтверждение',
  execute: 'Исполнение', done: 'Завершено', failed: 'Ошибка',
};

export function TraceRows({ rows }: { rows: AuditRow[] }) {
  if (!rows.length) return <p className="empty-state"><Activity size={20} />Шаги появятся после запроса.</p>;
  return <ol className="trace-rows">
    {[...rows].reverse().map((row, index) => <li key={row.id}>
      <details>
        <summary>
          <span className="step-number">{index + 1}</span>
          <span><strong>{STATE_NAMES[row.state] || row.state}</strong><small>{row.tool}</small></span>
          <Status tone={row.outcome === 'error' ? 'error' : 'success'}>{row.outcome === 'error' ? 'Ошибка' : 'Записано'}</Status>
        </summary>
        <div className="trace-detail">
          <p>{row.decision}</p>
          <h4>Аргументы</h4><pre>{JSON.stringify(row.arguments, null, 2)}</pre>
          <h4>Результат</h4><pre>{JSON.stringify(row.result, null, 2)}</pre>
          <small>{row.model_name} · {row.prompt_version} · {operationTime(row.timestamp)}</small>
          <small>Токены: {JSON.stringify(row.token_usage)}</small>
          <small>Ключ: {row.idempotency_key}</small>
        </div>
      </details>
    </li>)}
  </ol>;
}

interface TraceProps { rows: AuditRow[]; model?: Model; close: () => void; refresh: () => void; loading: boolean }

function TraceContents({ rows, model, close, refresh, loading }: TraceProps) {
  return <>
    <div className="rail-heading">
      <div><Activity size={18} /><h2 id="trace-heading">Трассировка</h2></div>
      <button type="button" className="icon-button" aria-label="Обновить трассировку" onClick={refresh} disabled={loading}><RotateCcw size={16} /></button>
      <button type="button" className="icon-button" aria-label="Закрыть трассировку" onClick={close}><PanelRightClose size={18} /></button>
    </div>
    {!!model && <div className="model-meta"><BadgeInfo size={15} />{model.model} · {model.prompt_version}</div>}
    <TraceRows rows={rows} />
  </>;
}

export function Trace({ open, ...props }: TraceProps & { open: boolean }) {
  const sheet = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const media = window.matchMedia('(max-width: 860px)');
    const update = () => {
      if (open && media.matches && !sheet.current?.open) sheet.current?.showModal();
      if ((!open || !media.matches) && sheet.current?.open) sheet.current.close();
    };
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, [open]);
  return <>
    {open && <aside className="rail trace-desktop" aria-label="Трассировка"><TraceContents {...props} /></aside>}
    <dialog ref={sheet} className="trace-sheet" aria-label="Трассировка"
      onCancel={(event) => { event.preventDefault(); props.close(); }}
      onClick={(event) => { if (event.target === event.currentTarget) props.close(); }}>
      <section><TraceContents {...props} /></section>
    </dialog>
  </>;
}

interface AdminProps {
  model?: Model; rows: AuditRow[]; payments: AdminPayment[]; stopped: boolean; busy: boolean; error: string;
  toggle: () => void; run: (scenario: string) => void; reset: () => void; canReset: boolean; refresh: () => void;
}

export function Admin(props: AdminProps) {
  return <section className="admin-column" aria-label="Администрирование">
    <header className="page-heading"><Shield size={25} /><div><h1>Администрирование</h1><p>Действия ассистента, платежи и журнал аудита.</p></div></header>
    {props.error && <div className="chat-alert" role="alert"><Status tone="error" />{props.error}</div>}
    <section className="admin-card">
      <div className="admin-controls">
        <div><h2>Работа ассистента</h2><p>{props.stopped ? 'Создание черновиков остановлено. Готовые операции подтверждаются кнопкой.' : 'Ассистент обрабатывает запросы и готовит черновики.'}</p></div>
        <button type="button" className="button secondary" onClick={props.toggle} disabled={props.busy}>
          {props.stopped ? <Play size={16} /> : <X size={16} />}{props.stopped ? 'Возобновить ИИ' : 'Стоп ИИ'}
        </button>
      </div>
      <Status tone={props.stopped ? 'info' : 'success'}>{props.stopped ? 'ИИ остановлен' : 'ИИ активен'}</Status>
      {props.model && <dl className="model-detail">
        <div><dt>Провайдер</dt><dd>{props.model.provider}</dd></div>
        <div><dt>Модель</dt><dd>{props.model.model}</dd></div>
        <div><dt>Промпт</dt><dd>{props.model.prompt_version}</dd></div>
      </dl>}
    </section>
    <section className="admin-card">
      <h2>Демонстрационные сценарии</h2>
      <div className="admin-buttons">
        {SCENARIOS.map(([value, name]) => <button type="button" className="button secondary" key={value}
          onClick={() => props.run(value)} disabled={props.busy}><Play size={14} />{name}</button>)}
      </div>
      <button type="button" className="button subtle" disabled={props.busy || !props.canReset} onClick={props.reset}>
        <RotateCcw size={16} />Сбросить ожидание в текущем диалоге
      </button>
    </section>
    <section className="admin-card">
      <h2>Последние платежи</h2>
      {props.payments.length ? <ul className="admin-payments">
        {props.payments.map((payment) => <li key={payment.id}><div>
          <strong>{money(payment.total)}</strong><small>{operationTime(payment.created)} · {payment.id.slice(0, 8)}</small>
        </div><Status tone={payment.status === 'executed' ? 'success' : payment.status === 'failed' ? 'error' : 'info'}>
          {payment.status === 'executed' ? 'Проведено' : payment.status === 'failed' ? 'Отклонено' : 'Черновик'}
        </Status></li>)}
      </ul> : <p className="empty-state"><CircleHelp size={17} />Платежей пока нет.</p>}
    </section>
    <section className="admin-card">
      <div className="admin-controls"><h2>Журнал аудита</h2>
        <button type="button" className="button secondary" onClick={props.refresh} disabled={props.busy}><RotateCcw size={15} />Обновить</button>
      </div><TraceRows rows={props.rows} />
    </section>
  </section>;
}

import { Workflow } from 'lucide-react';
import { useId } from 'react';
import { PaymentSteps, paymentSteps, type OperationStep } from './ActionCard';
import type { Payment, Reply } from './api';

export type TaskActivity = 'request' | 'action';

interface TaskProps {
  reply?: Reply; payment?: Payment; pending: boolean; state: string; activity?: TaskActivity;
}

function requestSteps({ reply, state, activity }: TaskProps): OperationStep[] {
  const submitted = !!reply || activity === 'request';
  const gathering = state === 'gather' && reply?.status !== 'error';
  const failed = reply?.status === 'error';
  const finished = !!reply && !gathering && !failed && !activity;
  return [
    { title: 'Запрос', detail: submitted ? 'Запрос передан ассистенту.' : 'Напишите в чат или выберите действие.',
      state: submitted ? 'done' : 'pending' },
    { title: 'Обработка', detail: failed ? 'Ассистент остановил обработку.'
      : gathering ? 'Нужны дополнительные данные.' : finished ? 'Запрос обработан.' : 'Ассистент проверит данные запроса.',
      state: failed ? 'error' : finished ? 'done' : 'pending' },
    { title: 'Результат', detail: failed ? 'Подробности доступны в чате.' : finished ? 'Ответ доступен в чате.' : 'Результат появится после обработки.',
      state: failed ? 'blocked' : finished ? 'done' : 'pending' },
  ];
}

export function TaskProgress(props: TaskProps) {
  const headingId = useId();
  const { reply, payment, pending, state, activity } = props;
  const steps = payment ? paymentSteps(payment, pending) : requestSteps(props);
  const completed = steps.filter((step) => step.state === 'done').length;

  let label = 'Готов к запросу';
  if (activity) label = 'В работе';
  else if (pending) label = 'Требуется подтверждение';
  else if (reply?.status === 'error') label = 'Операция остановлена';
  else if (payment?.reason === 'USER_DECLINED') label = 'Операция отменена';
  else if (state === 'gather') label = 'Требуется уточнение';
  else if (reply) label = 'Готово';

  return <section className="task-progress" aria-labelledby={headingId}>
    <div className="task-heading">
      <span className="task-icon"><Workflow size={19} aria-hidden="true" /></span>
      <h2 id={headingId}>Ход выполнения</h2>
      <span className="task-count" aria-label={'Выполнено ' + completed + ' из ' + steps.length}>{completed} / {steps.length}</span>
    </div>
    <div className="task-meter" role="progressbar" aria-label="Выполнено шагов" aria-valuemin={0}
      aria-valuemax={steps.length} aria-valuenow={completed}>
      {steps.map((step) => <span key={step.title} className={'meter-' + step.state} />)}
    </div>
    <p className="task-caption" aria-live="polite">
      <span className={activity ? 'task-dot is-running' : 'task-dot'} aria-hidden="true" />{label}
    </p>
    <PaymentSteps steps={steps} />
  </section>;
}

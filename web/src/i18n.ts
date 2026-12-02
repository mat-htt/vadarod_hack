import type { Locale } from './api';

export const LANG_TAG: Record<Locale, string> = { ru: 'ru-BY', be: 'be-BY', en: 'en' };
export const LANG_NAME: Record<Locale, string> = { be: 'Беларуская', ru: 'Русский', en: 'English' };

const D = {
  ru: {
    product: 'Бизнес · Демо', demo: 'Демо-симулятор', demoNote: 'Учебный банк: данные синтетические, подписи имитируются',
    home: 'Главная', documents: 'Документы', assistant: 'Ассистент', more: 'Ещё',
    available: 'Доступно', reserved: 'В резерве', ledger: 'На счёте', accounts: 'Счета',
    requisites: 'Реквизиты', statement: 'Выписка', newPayment: 'Новый платёж', askAi: 'Спросить AI',
    toSign: 'На подпись', inProgress: 'В обработке', recent: 'Операции', all: 'Все', incoming: 'Поступления', outgoing: 'Списания',
    empty: 'Пока пусто', loading: 'Загружаю…', error: 'Не удалось загрузить', retry: 'Повторить',
    offline: 'Нет подключения. Просмотр доступен, операции заблокированы до восстановления связи.', reconnect: 'Повторить подключение',
    search: 'Поиск по получателю, номеру, назначению', drafts: 'Черновики', history: 'История', executed: 'Исполненные', rejected: 'Отклонённые',
    sign: 'Подписать', revoke: 'Отозвать', revokeAsk: 'Отозвать документ? Резерв снимется, платёж не уйдёт.', details: 'Детали', print: 'Печать',
    payee: 'Получатель', payer: 'Счёт списания', amount: 'Сумма', purpose: 'Назначение', unp: 'УНП', iban: 'Счёт (IBAN)', bank: 'Банк',
    balanceNow: 'Остаток сейчас', balanceAfter: 'Остаток после', checks: 'Проверки', warnings: 'Предупреждения',
    confirmDemo: 'Подтвердить демо-платёж', cancel: 'Отменить', confirmHint: 'Демо-подтверждение: имитация подписи, не ЭЦП и не SMS.',
    expiresIn: 'Действует до', sourceDoc: 'Источник', status: 'Статус',
    chatPlaceholder: 'Напишите, что нужно сделать…', send: 'Отправить', newChat: 'Новый чат', chats: 'Чаты',
    why: 'Почему?', steps: 'Ход агента', sources: 'Источники', explanation: 'Объяснение', formula: 'Формула', assumptions: 'Допущения', gaps: 'Чего не хватает',
    products: 'Продукты и сервисы', profile: 'Профиль', settings: 'Настройки', language: 'Язык', rules: 'Регулярные платежи', help: 'Помощь и термины',
    operator: 'Оператор демо', activate: 'Включить', pause: 'Пауза', resume: 'Возобновить', next: 'Следующий', monthly: 'ежемесячно', weekly: 'еженедельно',
    workspace: 'Рабочее пространство', phone: 'Телефон', serviceOk: 'Сервис работает', serviceDown: 'Сервис недоступен',
    selectStep: 'Выберите шаг, источник или документ — детали появятся здесь.', client: 'Демо-клиент',
    accepted: 'Принят банком', confirmed: 'Подтверждено', cancelled: 'Отменено', expired: 'Время вышло', rejectedS: 'Отклонено',
    forecast: 'Прогноз', shortfall: 'Дефицит', left: 'Останется', gapDay: 'Первый день разрыва', knownDebits: 'Известные списания',
    copy: 'Копировать', copied: 'Скопировано', exportCsv: 'Экспорт CSV', taxDue: 'Учебный налог до', acceptTime: 'Приём документов: 08:30–20:00 (учебный статус)',
    whereMoney: 'Где деньги', reservedHere: 'Зарезервированы на вашем счёте', returned: 'Возвращены', notSent: 'Не отправлены',
    audit: 'Журнал', exportJsonl: 'Экспорт JSONL', quality: 'Качество данных',
    available_soon: 'Учебная витрина: заявка создаёт демо-документ', apply: 'Оставить заявку',
    favorites: 'Избранное', openInChat: 'Спросить ассистента', switchClient: 'Сменить демо-клиента',
  },
  be: {
    product: 'Бізнес · Дэма', demo: 'Дэма-сімулятар', demoNote: 'Навучальны банк: даныя сінтэтычныя, подпісы імітуюцца',
    home: 'Галоўная', documents: 'Дакументы', assistant: 'Асістэнт', more: 'Яшчэ',
    available: 'Даступна', reserved: 'У рэзерве', ledger: 'На рахунку', accounts: 'Рахункі',
    requisites: 'Рэквізіты', statement: 'Выпіска', newPayment: 'Новы плацёж', askAi: 'Спытаць AI',
    toSign: 'На подпіс', inProgress: 'У апрацоўцы', recent: 'Аперацыі', all: 'Усе', incoming: 'Паступленні', outgoing: 'Спісанні',
    empty: 'Пакуль пуста', loading: 'Загружаю…', error: 'Не ўдалося загрузіць', retry: 'Паўтарыць',
    offline: 'Няма падключэння. Прагляд даступны, аперацыі заблакаваны да аднаўлення сувязі.', reconnect: 'Паўтарыць падключэнне',
    search: 'Пошук па атрымальніку, нумары, прызначэнні', drafts: 'Чарнавікі', history: 'Гісторыя', executed: 'Выкананыя', rejected: 'Адхіленыя',
    sign: 'Падпісаць', revoke: 'Адклікаць', revokeAsk: 'Адклікаць дакумент? Рэзерв знімецца, плацёж не пойдзе.', details: 'Падрабязнасці', print: 'Друк',
    payee: 'Атрымальнік', payer: 'Рахунак спісання', amount: 'Сума', purpose: 'Прызначэнне', unp: 'УНП', iban: 'Рахунак (IBAN)', bank: 'Банк',
    balanceNow: 'Рэшта зараз', balanceAfter: 'Рэшта пасля', checks: 'Праверкі', warnings: 'Папярэджанні',
    confirmDemo: 'Пацвердзіць дэма-плацёж', cancel: 'Адмяніць', confirmHint: 'Дэма-пацвярджэнне: імітацыя подпісу, не ЭЛП і не SMS.',
    expiresIn: 'Дзейнічае да', sourceDoc: 'Крыніца', status: 'Статус',
    chatPlaceholder: 'Напішыце, што трэба зрабіць…', send: 'Адправіць', newChat: 'Новы чат', chats: 'Чаты',
    why: 'Чаму?', steps: 'Ход агента', sources: 'Крыніцы', explanation: 'Тлумачэнне', formula: 'Формула', assumptions: 'Дапушчэнні', gaps: 'Чаго не хапае',
    products: 'Прадукты і сэрвісы', profile: 'Профіль', settings: 'Налады', language: 'Мова', rules: 'Рэгулярныя плацяжы', help: 'Дапамога і тэрміны',
    operator: 'Аператар дэма', activate: 'Уключыць', pause: 'Паўза', resume: 'Аднавіць', next: 'Наступны', monthly: 'штомесяц', weekly: 'штотыдзень',
    workspace: 'Працоўная прастора', phone: 'Тэлефон', serviceOk: 'Сэрвіс працуе', serviceDown: 'Сэрвіс недаступны',
    selectStep: 'Абярыце крок, крыніцу ці дакумент — падрабязнасці з’явяцца тут.', client: 'Дэма-кліент',
    accepted: 'Прыняты банкам', confirmed: 'Пацверджана', cancelled: 'Адменена', expired: 'Час скончыўся', rejectedS: 'Адхілена',
    forecast: 'Прагноз', shortfall: 'Дэфіцыт', left: 'Застанецца', gapDay: 'Першы дзень разрыву', knownDebits: 'Вядомыя спісанні',
    copy: 'Капіяваць', copied: 'Скапіявана', exportCsv: 'Экспарт CSV', taxDue: 'Навучальны падатак да', acceptTime: 'Прыём дакументаў: 08:30–20:00 (навучальны статус)',
    whereMoney: 'Дзе грошы', reservedHere: 'Зарэзерваваны на вашым рахунку', returned: 'Вернуты', notSent: 'Не адпраўлены',
    audit: 'Журнал', exportJsonl: 'Экспарт JSONL', quality: 'Якасць даных',
    available_soon: 'Навучальная вітрына: заяўка стварае дэма-дакумент', apply: 'Пакінуць заяўку',
    favorites: 'Абранае', openInChat: 'Спытаць асістэнта', switchClient: 'Змяніць дэма-кліента',
  },
  en: {
    product: 'Business · Demo', demo: 'Demo simulator', demoNote: 'Training bank: synthetic data, signatures are simulated',
    home: 'Home', documents: 'Documents', assistant: 'Assistant', more: 'More',
    available: 'Available', reserved: 'Reserved', ledger: 'Ledger', accounts: 'Accounts',
    requisites: 'Details', statement: 'Statement', newPayment: 'New payment', askAi: 'Ask AI',
    toSign: 'To sign', inProgress: 'In progress', recent: 'Transactions', all: 'All', incoming: 'Incoming', outgoing: 'Outgoing',
    empty: 'Nothing here yet', loading: 'Loading…', error: 'Could not load', retry: 'Retry',
    offline: 'You are offline. Viewing works; operations are blocked until the connection is back.', reconnect: 'Reconnect',
    search: 'Search by payee, number, purpose', drafts: 'Drafts', history: 'History', executed: 'Executed', rejected: 'Rejected',
    sign: 'Sign', revoke: 'Withdraw', revokeAsk: 'Withdraw this document? The reserve is released and the payment will not go.', details: 'Details', print: 'Print',
    payee: 'Payee', payer: 'Debit account', amount: 'Amount', purpose: 'Purpose', unp: 'UNP', iban: 'Account (IBAN)', bank: 'Bank',
    balanceNow: 'Balance now', balanceAfter: 'Balance after', checks: 'Checks', warnings: 'Warnings',
    confirmDemo: 'Confirm demo payment', cancel: 'Cancel', confirmHint: 'Demo confirmation: simulated signature, not a digital key or SMS.',
    expiresIn: 'Valid until', sourceDoc: 'Source', status: 'Status',
    chatPlaceholder: 'Type what you need…', send: 'Send', newChat: 'New chat', chats: 'Chats',
    why: 'Why?', steps: 'Agent steps', sources: 'Sources', explanation: 'Explanation', formula: 'Formula', assumptions: 'Assumptions', gaps: 'Missing data',
    products: 'Products & services', profile: 'Profile', settings: 'Settings', language: 'Language', rules: 'Recurring payments', help: 'Help & glossary',
    operator: 'Demo operator', activate: 'Activate', pause: 'Pause', resume: 'Resume', next: 'Next', monthly: 'monthly', weekly: 'weekly',
    workspace: 'Workspace', phone: 'Phone', serviceOk: 'Service online', serviceDown: 'Service unavailable',
    selectStep: 'Select a step, source or document to see details here.', client: 'Demo client',
    accepted: 'Accepted by bank', confirmed: 'Confirmed', cancelled: 'Cancelled', expired: 'Expired', rejectedS: 'Rejected',
    forecast: 'Forecast', shortfall: 'Shortfall', left: 'Will remain', gapDay: 'First gap day', knownDebits: 'Known debits',
    copy: 'Copy', copied: 'Copied', exportCsv: 'Export CSV', taxDue: 'Training tax due', acceptTime: 'Documents accepted 08:30–20:00 (training status)',
    whereMoney: 'Where the money is', reservedHere: 'Reserved in your account', returned: 'Returned', notSent: 'Not sent',
    audit: 'Log', exportJsonl: 'Export JSONL', quality: 'Data quality',
    available_soon: 'Training showcase: an application creates a demo document', apply: 'Apply',
    favorites: 'Favourites', openInChat: 'Ask the assistant', switchClient: 'Switch demo client',
  },
} as const;

export type Key = keyof typeof D.ru;
export const dict = (l: Locale) => D[l];

export function fmtMoney(v: string | number | null | undefined, l: Locale, cur = 'BYN'): string {
  if (v === null || v === undefined || v === '') return '—';
  const n = typeof v === 'number' ? v : Number(v);
  if (!Number.isFinite(n)) return String(v);
  return new Intl.NumberFormat(LANG_TAG[l], { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n) + ' ' + cur;
}

export function fmtDate(v: string | null | undefined, l: Locale): string {
  if (!v) return '—';
  let d: Date | null = null;
  const ru = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(v);
  if (ru) d = new Date(Number(ru[3]), Number(ru[2]) - 1, Number(ru[1]));
  else if (/^\d{4}-\d{2}-\d{2}$/.test(v)) { const [y, m, dd] = v.split('-').map(Number); d = new Date(y, m - 1, dd); }
  else { const t = new Date(v); if (!isNaN(t.getTime())) d = t; }
  if (!d) return v;
  return new Intl.DateTimeFormat(LANG_TAG[l], { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Europe/Minsk' }).format(d);
}

export function fmtTime(v: string | null | undefined, l: Locale): string {
  if (!v) return '';
  const d = new Date(v);
  if (isNaN(d.getTime())) return '';
  return new Intl.DateTimeFormat(LANG_TAG[l], { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Minsk' }).format(d);
}

export const iban4 = (s?: string | null) => (s ? s.replace(/(.{4})/g, '$1 ').trim() : '—');
export const short = (s?: string | null) => (s ? '…' + s.slice(-4) : '—');

export const STATUS_NAMES: Record<Locale, Record<number, string>> = {
  ru: { 17000: 'Черновик', 17010: 'Готов к подписанию', 17015: 'Ожидает вторую подпись', 17020: 'Принят банком', 17041: 'Исполнен', 17060: 'Отклонён', 17070: 'Отозван' },
  be: { 17000: 'Чарнавік', 17010: 'Гатовы да подпісу', 17015: 'Чакае другі подпіс', 17020: 'Прыняты банкам', 17041: 'Выкананы', 17060: 'Адхілены', 17070: 'Адкліканы' },
  en: { 17000: 'Draft', 17010: 'Ready to sign', 17015: 'Awaiting 2nd signature', 17020: 'Accepted by bank', 17041: 'Executed', 17060: 'Rejected', 17070: 'Withdrawn' },
};

export function statusTone(id: number): 'ok' | 'info' | 'warn' | 'danger' | 'muted' {
  if (id === 17041) return 'ok';
  if (id === 17020 || id === 17015) return 'info';
  if (id === 17000 || id === 17010) return 'warn';
  if (id === 17060) return 'danger';
  return 'muted';
}

export const SUGGESTIONS: Record<Locale, string[]> = {
  ru: ['Найди мой последний платёж поставщику', 'Хватит ли денег до конца месяца?', 'Где мои деньги?', 'Повтори последний платёж Альфе', 'Что на подпись?', 'Почему?'],
  be: ['Знайдзі мой апошні плацёж пастаўшчыку', 'Хопіць грошай да канца месяца?', 'Дзе мае грошы?', 'Паўтары апошні плацёж Альфе', 'Што на подпіс?'],
  en: ['Find my last supplier payment', 'Will I have enough money until the end of the month?', 'Where is my money?', 'Repeat my last payment to Alfa', 'What is there to sign?'],
};

const TRACE_LABELS: Record<string,[string,string,string]> = {
  router:['Ассистент','Асістэнт','Assistant'], llm:['Модель','Мадэль','Model'], guard:['Проверка','Праверка','Check'],
  intent:['Распознавание запроса','Распазнаванне запыту','Understand the request'],
  greeting:['Приветствие','Прывітанне','Greeting'], balance:['Остаток на счетах','Астатак на рахунках','Account balance'],
  find_payment:['Поиск операции','Пошук аперацыі','Find a payment'], repeat_payment:['Повтор операции','Паўтор аперацыі','Repeat payment'],
  new_payment:['Новый платёж','Новы плацёж','New payment'], where_money:['Статус денег','Стан грошай','Payment status'],
  forecast:['Прогноз остатка','Прагноз астатку','Balance forecast'], help:['Помощь','Дапамога','Help'],
  unknown:['Нужно уточнение','Патрэбна ўдакладненне','Clarification needed'], choice:['Выбор пользователя','Выбар карыстальніка','Selected option'],
  why:['Объяснение','Тлумачэнне','Explanation'], rule:['Регулярный платёж','Рэгулярны плацёж','Scheduled payment'],
  'GET counterparties':['Поиск в справочнике','Пошук у даведніку','Look up recipients'],
  'GET client':['Счета клиента','Рахункі кліента','Find client accounts'], 'GET balance':['Проверка остатка','Праверка астатку','Read balance'],
  'GET documents':['Поиск документов','Пошук дакументаў','Search documents'], 'GET document':['Исходный документ','Зыходны дакумент','Read source document'],
  'POST documents':['Создание черновика','Стварэнне чарнавіка','Create draft'], 'PATCH document':['Заполнение реквизитов','Запаўненне рэквізітаў','Fill in payment details'],
  'POST confirmation':['Подготовка подтверждения','Падрыхтоўка пацвярджэння','Request confirmation'],
  'GET statement':['Чтение выписки','Атрыманне выпіскі','Read statement'], 'GET rules':['Проверка расписания','Праверка раскладу','Read schedule'],
  'POST revoke':['Отзыв черновика','Адкліканне чарнавіка','Revoke draft'], 'POST rule':['Сохранение правила','Захаванне правіла','Save rule'],
  checks:['Проверка перед подписью','Праверка перад подпісам','Pre-signing checks'], funds:['Достаточность средств','Дастатковасць сродкаў','Available funds'],
  amount:['Проверка суммы','Праверка сумы','Validate amount'], check_recipient:['Проверка получателя','Праверка атрымальніка','Validate recipient'],
  reserve:['Минимальный остаток','Мінімальны астатак','Minimum balance'], daily_limit:['Суточный лимит','Сутачны ліміт','Daily limit'],
  limits:['Лимит операции','Ліміт аперацыі','Payment limit'], api:['Банк','Банк','Bank']
};
export function traceLabel(value:string, locale:Locale) {
  return TRACE_LABELS[value]?.[{ru:0,be:1,en:2}[locale]] || value;
}

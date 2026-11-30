# События агент → UI

Поток `text/event-stream` из `POST /api/chat`. Каждое событие — одна строка `data: {json}` и пустая строка после.
Последнее событие в потоке — `done`. Пути и формы остальных запросов — в `CLAUDE.md`.

## Общие поля

| Поле | Тип | Что это |
|---|---|---|
| `type` | string | тип события, см. ниже |
| `id` | string | уникален в пределах потока, `e1`, `e2`, … |
| `ts` | string | время ISO 8601 с часовым поясом |

Деньги всегда строкой с двумя знаками: `"2400.00"`. Форматирует их фронт.

## Типы

### `plan`
| Поле | Тип |
|---|---|
| `steps` | string[] — шаги плана для пользователя |

### `step` — один шаг в панели «Ход агента»
Шаг с тем же `step_id` может прийти дважды: сначала `running`, потом итоговый статус. Фронт заменяет его по `step_id`.

| Поле | Тип | Что это |
|---|---|---|
| `step_id` | string | `s1`, `s2`, … |
| `kind` | `router` \| `llm` \| `api` \| `guard` \| `check` | метка шага |
| `title` | string | заголовок: `get_balance`, «Проверка контрагентов» |
| `summary` | string | итог одной строкой |
| `detail` | string? | раскрываемый текст, моноширинный: запрос/ответ, формула |
| `ms` | number? | длительность |
| `status` | `running` \| `done` \| `warn` \| `error` | |
| `confidence` | `{label, value}[]`? | для `router` и `check`, value от 0 до 1 |
| `checks` | `{ok, text}[]`? | для `guard`; `ok: false` — замечание или отказ |

### `message` — реплика агента в чате
| Поле | Тип |
|---|---|
| `text` | string |
| `sources` | `{ref, label}[]` — `ref` это `step_id`, откуда взяты данные |

### `clarify` — агент не уверен и спрашивает
| Поле | Тип |
|---|---|
| `question` | string |
| `options` | `{id, label}[]` — по клику фронт шлёт `POST /api/chat` с `message = label`, `choice_id = id` |

### `confirm_request` — карточка подтверждения
| Поле | Тип |
|---|---|
| `draft_id`, `token` | string — передаются в `POST /api/payments/confirm` |
| `payments` | `{counterparty, purpose, invoice?, due?, amount}[]` |
| `skipped` | `{counterparty, invoice?, amount, reason}[]` — что не вошло и почему |
| `total` | string — к списанию |
| `balance_after` | string — останется на счёте |
| `min_balance` | string? — лимит остатка, который задал пользователь |
| `warnings` | `{kind, text}[]` — `kind`: `anomaly`, `injection`, `other` |

### `error`
| Поле | Тип |
|---|---|
| `code` | string — коды из `CLAUDE.md` |
| `reason` | string — понятное объяснение |
| `options` | string[] — что можно сделать |

### `audit` — запись в журнал аудита
| Поле | Тип |
|---|---|
| `text` | string |

### `done` — конец потока, без полей.

## Примеры

`fixtures/*.jsonl` — по одному событию на строку, в том порядке, в котором их шлёт агент.
Фронт в режиме `VITE_MOCK=1` проигрывает их с задержкой.

| Файл | Сценарий |
|---|---|
| `batch.jsonl` | «Оплати все счета поставщиков, оставь не меньше 3000» |

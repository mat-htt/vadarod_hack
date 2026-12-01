"""Тексты агента на трёх языках. Результаты структурированы, текст собирается из словаря.

Названия контрагентов, номера документов, реквизиты и текст пользователя не переводим.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ipcore.money import money

LOCALES = ("ru", "be", "en")

T: dict[str, dict[str, str]] = {
    # --- общее
    "plan.find": {"ru": "Найти получателя|Запросить документы с фильтром|Выбрать операцию|Показать источник",
                  "be": "Знайсці атрымальніка|Запытаць дакументы з фільтрам|Выбраць аперацыю|Паказаць крыніцу",
                  "en": "Find the recipient|Query documents with a filter|Pick the operation|Show the source"},
    "plan.repeat": {"ru": "Найти исходный платёж|Взять реквизиты из документа|Проверить получателя, сумму и остаток|Создать черновик|Запросить подтверждение",
                    "be": "Знайсці зыходны плацёж|Узяць рэквізіты з дакумента|Праверыць атрымальніка, суму і рэшту|Стварыць чарнавік|Запытаць пацвярджэнне",
                    "en": "Find the original payment|Take details from the document|Check recipient, amount and balance|Create a draft|Ask for confirmation"},
    "plan.pay": {"ru": "Определить получателя и сумму|Проверить реквизиты и остаток|Создать черновик|Запросить подтверждение",
                 "be": "Вызначыць атрымальніка і суму|Праверыць рэквізіты і рэшту|Стварыць чарнавік|Запытаць пацвярджэнне",
                 "en": "Identify recipient and amount|Check details and balance|Create a draft|Ask for confirmation"},
    "plan.forecast": {"ru": "Получить остатки счетов|Собрать известные будущие списания|Проверить ожидаемые поступления|Посчитать и отделить факты от допущений",
                      "be": "Атрымаць рэшту на рахунках|Сабраць вядомыя будучыя спісанні|Праверыць чаканыя паступленні|Палічыць і аддзяліць факты ад дапушчэнняў",
                      "en": "Get account balances|Collect known upcoming debits|Check expected income|Calculate and separate facts from assumptions"},
    "plan.status": {"ru": "Найти платежи в работе и возвраты|Проверить статус каждого в банке|Объяснить, где деньги сейчас",
                    "be": "Знайсці плацяжы ў працы і вяртанні|Праверыць статус кожнага ў банку|Растлумачыць, дзе грошы зараз",
                    "en": "Find payments in progress and returns|Check each status at the bank|Explain where the money is now"},
    "plan.balance": {"ru": "Получить профиль клиента|Запросить остаток по каждому счёту",
                     "be": "Атрымаць профіль кліента|Запытаць рэшту па кожным рахунку",
                     "en": "Get the client profile|Query each account balance"},
    "plan.incoming": {"ru": "Получить выписку по счетам|Отобрать поступления за период|Посчитать итоги и плательщиков",
                      "be": "Атрымаць выпіску па рахунках|Адабраць паступленні за перыяд|Палічыць вынікі і плацельшчыкаў",
                      "en": "Get account statements|Select incoming payments|Sum up totals and payers"},
    # --- уточнения
    "clarify.recipient": {"ru": "Уточните получателя — для кого искать платёж?", "be": "Удакладніце атрымальніка — для каго шукаць плацёж?",
                          "en": "Which recipient should I look for?"},
    "clarify.recipient_pay": {"ru": "Кому перевести? Без получателя я не смогу подготовить платёж.",
                              "be": "Каму пералічыць? Без атрымальніка я не змагу падрыхтаваць плацёж.",
                              "en": "Who should receive the payment? I can't prepare it without a recipient."},
    "clarify.both": {"ru": "Укажите сумму и получателя — без этого я не смогу подготовить платёж.",
                     "be": "Укажыце суму і атрымальніка — без гэтага я не змагу падрыхтаваць плацёж.",
                     "en": "Please give me the amount and the recipient — I can't prepare a payment without them."},
    "clarify.amount": {"ru": "Какую сумму перевести {name}? Например: 480 BYN.", "be": "Якую суму пералічыць {name}? Напрыклад: 480 BYN.",
                       "en": "How much should I send to {name}? For example: 480 BYN."},
    "clarify.purpose": {"ru": "Укажите назначение платежа для {name}. Можно выбрать одно из прошлых:",
                        "be": "Укажыце прызначэнне плацяжу для {name}. Можна выбраць адно з мінулых:",
                        "en": "What is the payment purpose for {name}? You can pick a previous one:"},
    "clarify.ambiguous": {"ru": "Нашлось несколько подходящих получателей. Кого вы имели в виду?",
                          "be": "Знайшлося некалькі атрымальнікаў. Каго вы мелі на ўвазе?",
                          "en": "Several recipients match. Which one did you mean?"},
    "clarify.which_doc": {"ru": "Какой платёж повторить?", "be": "Які плацёж паўтарыць?", "en": "Which payment should I repeat?"},
    "clarify.why_recipient": {"ru": "Я спрашиваю, потому что в запросе нет имени, УНП или счёта получателя, а у вас {n} контрагентов — угадывать, когда речь о деньгах, нельзя.",
                              "be": "Пытаюся, бо ў запыце няма імя, УНП ці рахунку атрымальніка, а ў вас {n} контрагентаў — угадваць, калі гаворка пра грошы, нельга.",
                              "en": "I'm asking because the request has no recipient name, UNP or account, and you have {n} counterparties — I don't guess when money is involved."},
    "clarify.why_amount": {"ru": "Сумма не указана, а брать её «из головы» я не буду.", "be": "Сума не ўказана, а браць яе «з галавы» я не буду.",
                           "en": "The amount wasn't given, and I won't make one up."},
    # --- поиск
    "find.result": {"ru": "Последний платёж {name}: {date}, {amount}, «{purpose}». Статус: {status}. Источник — {source}.",
                    "be": "Апошні плацёж {name}: {date}, {amount}, «{purpose}». Статус: {status}. Крыніца — {source}.",
                    "en": "Last payment to {name}: {date}, {amount}, “{purpose}”. Status: {status}. Source: {source}."},
    "find.more": {"ru": "Всего найдено {n} документов по этому получателю{period}.", "be": "Усяго знойдзена {n} дакументаў па гэтым атрымальніку{period}.",
                  "en": "{n} documents found for this recipient{period}."},
    "find.empty": {"ru": "Операции не найдены: у {name}{period} нет платёжных документов. Уточните контрагента или измените период.",
                   "be": "Аперацыі не знойдзены: у {name}{period} няма плацежных дакументаў. Удакладніце контрагента ці змяніце перыяд.",
                   "en": "No operations found for {name}{period}. Try another counterparty or change the period."},
    "find.no_cp": {"ru": "Получатель «{q}» не найден в справочнике контрагентов. Проверьте написание или выберите из списка.",
                   "be": "Атрымальнік «{q}» не знойдзены ў даведніку. Праверце напісанне ці выберыце са спісу.",
                   "en": "Recipient “{q}” isn't in your counterparty list. Check the spelling or pick one below."},
    "opt.all_time": {"ru": "За всё время", "be": "За ўвесь час", "en": "All time"},
    "opt.other_cp": {"ru": "Другой получатель", "be": "Іншы атрымальнік", "en": "Another recipient"},
    "opt.retry": {"ru": "Повторить", "be": "Паўтарыць", "en": "Retry"},
    "opt.repeat": {"ru": "Повторить этот платёж", "be": "Паўтарыць гэты плацёж", "en": "Repeat this payment"},
    "opt.why": {"ru": "Почему ты так решил?", "be": "Чаму ты так вырашыў?", "en": "Why did you decide that?"},
    # --- платёж
    "pay.ready": {"ru": "Черновик платежа подготовлен. Подтвердите отправку кнопкой ниже — без неё деньги не уйдут.",
                  "be": "Чарнавік плацяжу падрыхтаваны. Пацвердзіце адпраўку кнопкай ніжэй — без яе грошы не пойдуць.",
                  "en": "The payment draft is ready. Confirm sending with the button below — nothing leaves without it."},
    "pay.yes_text": {"ru": "Чтобы отправить платёж, нажмите «Подтвердить демо-платёж» на карточке. Слово «да» в чате платёж не отправляет — так безопаснее.",
                     "be": "Каб адправіць плацёж, націсніце «Пацвердзіць дэма-плацёж» на картцы. Слова «так» у чаце плацёж не адпраўляе — так бяспечней.",
                     "en": "To send it, press “Confirm demo payment” on the card. Typing “yes” doesn't send money — that's on purpose."},
    "pay.cancelled": {"ru": "Остановился. Платёж не отправлен, черновик №{number} отозван, деньги не списывались.",
                      "be": "Спыніўся. Плацёж не адпраўлены, чарнавік №{number} адкліканы, грошы не спісваліся.",
                      "en": "Stopped. Nothing was sent, draft #{number} was withdrawn, no money moved."},
    "pay.nothing_pending": {"ru": "Сейчас нет платежа, который ждёт подтверждения. Ничего не отправлялось.",
                            "be": "Зараз няма плацяжу, які чакае пацвярджэння. Нічога не адпраўлялася.",
                            "en": "There is no payment waiting for confirmation. Nothing was sent."},
    "pay.accepted": {"ru": "Подтверждение получено и записано в журнал. Документ №{number} принят банком: {amount} зарезервировано, списание — после исполнения АБС.",
                     "be": "Пацвярджэнне атрымана і запісана ў журнал. Дакумент №{number} прыняты банкам: {amount} зарэзервавана, спісанне — пасля выканання АБС.",
                     "en": "Confirmation received and logged. Document #{number} was accepted by the bank: {amount} is reserved, the debit happens after core banking executes it."},
    "pay.expired": {"ru": "Время на подтверждение истекло — платёж не отправлен. Могу подготовить его заново.",
                    "be": "Час на пацвярджэнне скончыўся — плацёж не адпраўлены. Магу падрыхтаваць яго нанова.",
                    "en": "The confirmation window expired — nothing was sent. I can prepare it again."},
    "pay.purpose_default": {"ru": "Оплата по договору", "be": "Аплата па дагаворы", "en": "Payment under contract"},
    # --- прогноз
    "fc.enough": {"ru": "Хватит: на конец {end} останется {left}. Остаток сейчас {balance}, известные списания до конца месяца {debits}.",
                  "be": "Хопіць: на канец {end} застанецца {left}. Рэшта зараз {balance}, вядомыя спісанні да канца месяца {debits}.",
                  "en": "Yes: {left} will remain on {end}. Balance now {balance}, known debits until month end {debits}."},
    "fc.short": {"ru": "Не хватит: известных списаний {debits}, а доступно {balance}. Дефицит {gap}, первый день разрыва — {day}.",
                 "be": "Не хопіць: вядомых спісанняў {debits}, а даступна {balance}. Дэфіцыт {gap}, першы дзень разрыву — {day}.",
                 "en": "Not enough: known debits are {debits} while {balance} is available. Shortfall {gap}, first gap day {day}."},
    "fc.assumption": {"ru": "Допущение: других списаний до конца месяца не будет; поступления не учтены — данных о них нет.",
                      "be": "Дапушчэнне: іншых спісанняў да канца месяца не будзе; паступленні не ўлічаны — даных пра іх няма.",
                      "en": "Assumption: no other debits until month end; income isn't counted — there is no data about it."},
    "fc14.result": {"ru": "Прогноз на 14 дней по среднему чистому потоку за 7 дней: {flow} в день → через 14 дней {end_balance}.",
                    "be": "Прагноз на 14 дзён па сярэднім чыстым патоку за 7 дзён: {flow} у дзень → праз 14 дзён {end_balance}.",
                    "en": "14-day forecast from the 7-day average net flow: {flow} per day → {end_balance} in 14 days."},
    "fc14.thin": {"ru": "Истории мало: за последние 7 дней {days} дн. с операциями — оценка ненадёжна.",
                  "be": "Гісторыі мала: за апошнія 7 дзён {days} дз. з аперацыямі — ацэнка ненадзейная.",
                  "en": "Thin history: only {days} day(s) with operations in the last 7 — the estimate is unreliable."},
    # --- где деньги
    "wm.calm": {"ru": "Спокойно, деньги не потерялись. Вот что с ними сейчас:", "be": "Спакойна, грошы не згубіліся. Вось што з імі зараз:",
                "en": "Don't worry, the money isn't lost. Here's where it is now:"},
    "wm.none": {"ru": "Платежей в работе и возвратов нет: все документы исполнены. Последнее списание — {last}.",
                "be": "Плацяжоў у працы і вяртанняў няма: усе дакументы выкананы. Апошняе спісанне — {last}.",
                "en": "No payments in progress or returned: everything is executed. Last debit: {last}."},
    "wm.reserved": {"ru": "№{number} → {name}, {amount}: принят банком, но ещё не исполнен ({why}). Деньги на вашем счёте, зарезервированы, не списаны.",
                    "be": "№{number} → {name}, {amount}: прыняты банкам, але яшчэ не выкананы ({why}). Грошы на вашым рахунку, зарэзерваваны, не спісаны.",
                    "en": "#{number} → {name}, {amount}: accepted, not executed yet ({why}). The money is still in your account, reserved, not debited."},
    "wm.returned": {"ru": "№{number} → {name}, {amount}: отклонён. {why}", "be": "№{number} → {name}, {amount}: адхілены. {why}",
                    "en": "#{number} → {name}, {amount}: rejected. {why}"},
    "wm.draft": {"ru": "№{number} → {name}, {amount}: черновик, не отправлен — ждёт вашей подписи.",
                 "be": "№{number} → {name}, {amount}: чарнавік, не адпраўлены — чакае вашага подпісу.",
                 "en": "#{number} → {name}, {amount}: draft, not sent — waiting for your signature."},
    "wm.executed_note": {"ru": "Важно: «исполнен» значит, что деньги ушли из нашего банка. Зачисление у получателя может занять время в его банке.",
                         "be": "Важна: «выкананы» значыць, што грошы пайшлі з нашага банка. Залічэнне ў атрымальніка можа заняць час у яго банку.",
                         "en": "Note: “executed” means the money left our bank. Crediting at the recipient's bank can take a little longer."},
    # --- остальное
    "bal.result": {"ru": "Доступно {total} на {n} счетах.", "be": "Даступна {total} на {n} рахунках.", "en": "{total} available across {n} accounts."},
    "bal.reserved": {"ru": " Из них {reserved} зарезервировано под платежи в работе.", "be": " З іх {reserved} зарэзервавана пад плацяжы ў працы.",
                     "en": " {reserved} of it is reserved for payments in progress."},
    "bal.no_accounts": {"ru": "У клиента нет открытых счетов — баланс и платежи недоступны. Это пробел в данных банка, а не ошибка агента.",
                        "be": "У кліента няма адкрытых рахункаў — баланс і плацяжы недаступныя. Гэта прабел у даных банка.",
                        "en": "This client has no open accounts — balance and payments are unavailable. It's a gap in the bank data."},
    "inc.result": {"ru": "Поступления{period}: {total} от {n} плательщиков. Больше всех — {top} ({top_amount}).",
                   "be": "Паступленні{period}: {total} ад {n} плацельшчыкаў. Больш за ўсіх — {top} ({top_amount}).",
                   "en": "Income{period}: {total} from {n} payers. Top payer: {top} ({top_amount})."},
    "inc.empty": {"ru": "Поступлений{period} нет в выписке. Измените период или проверьте другой счёт.",
                  "be": "Паступленняў{period} няма ў выпісцы. Змяніце перыяд.", "en": "No income{period} in the statement. Try another period."},
    "sign.list": {"ru": "На подпись {n}: {items}. Подписать можно кнопкой в карточке или в разделе «Документы».",
                  "be": "На подпіс {n}: {items}. Падпісаць можна кнопкай у картцы ці ў раздзеле «Дакументы».",
                  "en": "{n} to sign: {items}. Sign with the card button or in Documents."},
    "sign.none": {"ru": "Документов на подпись нет.", "be": "Дакументаў на подпіс няма.", "en": "Nothing to sign."},
    "rule.ready": {"ru": "Правило подготовлено, но не включено: {amount} → {name}, {interval}, первый платёж {date}. Включите его кнопкой — каждое списание всё равно потребует отдельного подтверждения.",
                   "be": "Правіла падрыхтавана, але не ўключана: {amount} → {name}, {interval}, першы плацёж {date}. Уключыце яго кнопкай — кожнае спісанне ўсё роўна запатрабуе асобнага пацвярджэння.",
                   "en": "The rule is prepared but not active: {amount} → {name}, {interval}, first payment {date}. Turn it on with the button — every debit still needs its own confirmation."},
    "monthly": {"ru": "ежемесячно", "be": "штомесяц", "en": "monthly"},
    "weekly": {"ru": "еженедельно", "be": "штотыдзень", "en": "weekly"},
    "help": {"ru": "Я помогаю с банком: найти платёж, повторить его, подготовить новый, проверить, хватит ли денег до конца месяца, и объяснить, где деньги, если платёж завис. Платёж уходит только после вашей кнопки.",
             "be": "Я дапамагаю з банкам: знайсці плацёж, паўтарыць яго, падрыхтаваць новы, праверыць, ці хопіць грошай да канца месяца, і растлумачыць, дзе грошы, калі плацёж завіс. Плацёж ідзе толькі пасля вашай кнопкі.",
             "en": "I help with banking: find a payment, repeat it, prepare a new one, check if money lasts until month end, and explain where money is if a payment is stuck. Nothing is sent without your button."},
    "unknown": {"ru": "Я не понял запрос. Попробуйте одну из подсказок или сформулируйте иначе.",
                "be": "Я не зразумеў запыт. Паспрабуйце адну з падказак ці сфармулюйце інакш.",
                "en": "I didn't get that. Try one of the suggestions or rephrase."},
    "why.none": {"ru": "Пока нечего объяснять: в этом чате ещё не было результата.", "be": "Пакуль няма чаго тлумачыць: у гэтым чаце яшчэ не было выніку.",
                 "en": "Nothing to explain yet: there's no result in this chat."},
    "why.head": {"ru": "Вот как я пришёл к выводу.", "be": "Вось як я прыйшоў да высновы.", "en": "Here is how I reached that conclusion."},
    "dq.result": {"ru": "В данных банка {fixed} исправлений, {gaps} пробелов и {demo} запись оставлена невалидной намеренно (для демо проверки реквизитов).",
                  "be": "У даных банка {fixed} выпраўленняў, {gaps} прабелаў і {demo} запіс пакінуты невалідным наўмысна.",
                  "en": "The bank data has {fixed} fixes, {gaps} gaps and {demo} record left invalid on purpose (to demo detail checks)."},
    # --- ошибки
    "err.INVALID_AMOUNT": {"ru": "Сумма должна быть больше нуля — {raw} не подходит. Укажите сумму ещё раз, например 480 BYN.",
                           "be": "Сума павінна быць больш за нуль — {raw} не падыходзіць. Укажыце суму яшчэ раз.",
                           "en": "The amount must be above zero — {raw} won't work. Please give the amount again, e.g. 480 BYN."},
    "err.UNSUPPORTED_CURRENCY": {"ru": "Платёжное поручение PAYDOCBY идёт только в BYN, а вы указали {currency}. Конвертировать молча я не буду — укажите сумму в BYN.",
                                 "be": "Плацежнае даручэнне PAYDOCBY ідзе толькі ў BYN, а вы ўказалі {currency}. Укажыце суму ў BYN.",
                                 "en": "PAYDOCBY payment orders are BYN-only, and you gave {currency}. I won't convert silently — please give the amount in BYN."},
    "err.INVALID_IBAN": {"ru": "Счёт получателя {name} не проходит проверку контрольных разрядов IBAN ({iban}). Банк не примет такой документ, поэтому черновик не создан. Уточните реквизиты у получателя.",
                         "be": "Рахунак атрымальніка {name} не праходзіць праверку кантрольных разрадаў IBAN ({iban}). Банк не прыме такі дакумент, чарнавік не створаны.",
                         "en": "{name}'s account fails the IBAN check digits ({iban}). The bank would reject it, so no draft was created. Please verify the details with the recipient."},
    "err.INSUFFICIENT_FUNDS": {"ru": "Не хватает средств: нужно {need}, доступно {available}. Дефицит {gap}. Можно уменьшить сумму или выбрать другой счёт.",
                               "be": "Не хапае сродкаў: трэба {need}, даступна {available}. Дэфіцыт {gap}.",
                               "en": "Not enough funds: {need} needed, {available} available. Shortfall {gap}. Reduce the amount or pick another account."},
    "err.LIMIT": {"ru": "Сумма {need} выше лимита одной операции {limit}. Разбейте платёж или уменьшите сумму.",
                  "be": "Сума {need} вышэй за ліміт адной аперацыі {limit}.", "en": "{need} is above the single-payment limit of {limit}."},
    "err.RESERVE": {"ru": "После платежа останется {after} — меньше вашего минимума {reserve}. Платёж не готовлю.",
                    "be": "Пасля плацяжу застанецца {after} — менш за ваш мінімум {reserve}.",
                    "en": "Only {after} would remain — below your minimum of {reserve}. I won't prepare it."},
    "err.BANK_UNAVAILABLE": {"ru": "Банк не ответил ({code}). Я не смог {what}. {changed} Можно повторить через минуту.",
                             "be": "Банк не адказаў ({code}). Я не змог {what}. {changed} Можна паўтарыць праз хвіліну.",
                             "en": "The bank didn't respond ({code}). I couldn't {what}. {changed} You can retry in a minute."},
    "err.changed_nothing": {"ru": "Ничего не изменилось: деньги не списывались, документы не создавались.",
                            "be": "Нічога не змянілася: грошы не спісваліся, дакументы не ствараліся.",
                            "en": "Nothing changed: no money moved, no documents were created."},
    "err.changed_draft": {"ru": "Черновик №{number} создан, но не заполнен — он не будет отправлен без вас.",
                          "be": "Чарнавік №{number} створаны, але не запоўнены — ён не будзе адпраўлены без вас.",
                          "en": "Draft #{number} exists but is incomplete — it won't be sent without you."},
    "err.reconciled": {"ru": "Ответ банка не дошёл, поэтому я сверился по ID документа №{number}: сейчас он в статусе «{status}».",
                       "be": "Адказ банка не дайшоў, таму я звярыўся па ID дакумента №{number}: зараз ён у статусе «{status}».",
                       "en": "The bank's reply was lost, so I reconciled by document ID #{number}: it's now “{status}”."},
    "err.AI_STOPPED": {"ru": "Оператор демо поставил ИИ на паузу. Новые задачи агента не запускаются; уже подготовленные карточки можно подтвердить или отменить вручную.",
                       "be": "Аператар дэма спыніў ШІ. Новыя задачы агента не запускаюцца; падрыхтаваныя карткі можна пацвердзіць ці адмяніць уручную.",
                       "en": "The demo operator paused the AI. No new agent tasks start; existing cards can still be confirmed or cancelled manually."},
    "err.MODEL_UNAVAILABLE": {"ru": "Модель не ответила, поэтому запрос разобран встроенным сценарным режимом. Банковские действия от этого не меняются.",
                              "be": "Мадэль не адказала, таму запыт разабраны ўбудаваным сцэнарным рэжымам.",
                              "en": "The model didn't answer, so the built-in scripted mode handled the request. Banking actions are unaffected."},
    "err.NO_ACCOUNTS": {"ru": "У этого клиента нет открытых счетов — списать деньги не с чего.", "be": "У гэтага кліента няма адкрытых рахункаў.",
                        "en": "This client has no open accounts to pay from."},
    "err.generic": {"ru": "Банк отклонил запрос: {message}", "be": "Банк адхіліў запыт: {message}", "en": "The bank rejected the request: {message}"},
    "what.read": {"ru": "получить данные", "be": "атрымаць даныя", "en": "fetch the data"},
    "what.create": {"ru": "создать черновик", "be": "стварыць чарнавік", "en": "create the draft"},
    "what.fill": {"ru": "заполнить черновик", "be": "запоўніць чарнавік", "en": "fill in the draft"},
    "what.sign": {"ru": "передать подтверждение в банк", "be": "перадаць пацвярджэнне ў банк", "en": "pass the confirmation to the bank"},
}


def t(locale: str, key: str, **params) -> str:
    entry = T.get(key, {})
    text = entry.get(locale) or entry.get("ru") or key
    try:
        return text.format(**params)
    except (KeyError, IndexError):
        return text


def steps(locale: str, key: str) -> list[str]:
    return t(locale, key).split("|")


def fmt_money(value, locale: str = "ru", currency: str = "BYN") -> str:
    amount = money(value if not isinstance(value, float) else str(value))
    sign = "−" if amount < 0 else ""
    whole, frac = f"{abs(amount):.2f}".split(".")
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    if locale == "en":
        return f"{sign}{','.join(groups)}.{frac} {currency}"
    return f"{sign}{' '.join(groups)},{frac} {currency}"


def fmt_date(d: date | str, locale: str = "ru") -> str:
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    if locale == "en":
        return d.strftime("%d %b %Y")
    return d.strftime("%d.%m.%Y")


def period_text(period: dict | None, locale: str) -> str:
    if not period:
        return ""
    joiner = {"ru": " за {a}–{b}", "be": " за {a}–{b}", "en": " for {a}–{b}"}[locale]
    return joiner.format(a=fmt_date(period["from"], locale), b=fmt_date(period["to"], locale))


def dec(value) -> Decimal:
    return money(value)

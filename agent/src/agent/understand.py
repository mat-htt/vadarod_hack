"""Сценарный разбор запроса (BE / RU / EN): намерение и параметры без модели.

Возвращает Intent: что хочет пользователь, какие параметры извлечены и насколько мы уверены.
Получателя по имени разбирает композитор по справочнику банка — здесь только текстовые признаки.
Модель (если подключена) возвращает тот же Intent; дальше работает один и тот же код.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

INTENTS = ("why", "cancel", "yes", "where_money", "repeat_payment", "find_payment", "forecast", "new_payment",
           "to_sign", "rule", "incoming", "statement", "balance", "data_quality", "help", "greeting", "unknown")


@dataclass
class Intent:
    name: str
    confidence: float
    slots: dict = field(default_factory=dict)
    lang: str = "ru"
    matched: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {"intent": self.name, "confidence": self.confidence, "slots": self.slots, "lang": self.lang,
                "matched": self.matched}


def norm(text: str) -> str:
    text = text.casefold().replace("ё", "е").replace("’", "'").replace("ʼ", "'")
    return re.sub(r"[«»\"“”„!?;:()]", " ", text)


# Ключевые основы по намерениям. Порядок важен: «почему» и «нет» сильнее остальных.
KEYWORDS: dict[str, list[str]] = {
    "why": [r"\bпочему\b", r"\bпачему\b", r"\bчаму\b", r"\bwhy\b", r"\bобъясни", r"\bрастлумач", r"\bexplain\b",
            r"на каком основании", r"как ты (это )?(посчитал|решил|получил)", r"how did you"],
    "cancel": [r"^\s*(нет|не надо|не нужно|не|no|nope|не трэба|не, дзякуй|адмена|отмена|cancel|stop|стоп)\b",
               r"\bотмени", r"\bадмяні", r"\bcancel\b", r"\bне отправляй", r"\bне адпраўляй", r"\bdon'?t send"],
    "yes": [r"^\s*(да|ага|угу|так|yes|yep|ok|ок|окей|подтверждаю|пацвярджаю|confirm|отправляй|адпраўляй)\b"],
    "where_money": [r"где (мои )?деньги", r"куда (делись|пропали|ушли)", r"деньги (пропали|не пришли|не дошли|зависли)",
                    r"не (пришли|дошли|дошел|дошёл|зачислил)", r"(завис|застрял|висит|висят)", r"статус (платеж|документ)",
                    r"дзе (мае )?грошы", r"грошы (знiклi|зніклі|не прыйшлі)", r"where('?s| is| are)? my money",
                    r"money (is )?(missing|gone|stuck)", r"payment (status|stuck)", r"почему не (исполн|провед|ушел|ушёл)",
                    r"что с (моим )?платеж", r"паник", r"помогите", r"\bsos\b", r"списал[иа]? .*не", r"вернули"],
    "repeat_payment": [r"\bповтор", r"\bпаўтар", r"\bпавтар", r"\brepeat\b", r"\b(оплати|заплати|отправь|переведи) (его |это |тот же платеж )?(еще раз|снова)\b", r"\bтот же платеж\b", r"\bеще раз так", r"\bсделай так же",
                       r"\bsame (payment|again)\b", r"\bagain\b"],
    "find_payment": [r"\bнайди", r"\bнайти", r"\bпокажи .*плат", r"\bзнайдз", r"\bпакажы", r"\bfind\b", r"\bshow\b.*payment",
                     r"последн\w* (платеж|плат|оплат)", r"апошн\w* плац", r"last (supplier )?payment", r"\bкогда (я )?плат",
                     r"\bкакой платеж"],
    "forecast": [r"\bхватит", r"\bхопiць", r"\bхопіць", r"\benough\b", r"до конца месяца", r"да канца месяца",
                 r"end of (the )?month", r"\bпрогноз", r"\bforecast\b", r"кассов\w* разрыв", r"касав\w* разрыў",
                 r"\bcash gap\b", r"на 14 дней", r"две недели", r"\b14 days\b", r"два тыдні"],
    "new_payment": [r"\bпереведи", r"\bперевести", r"\bзаплати", r"\bоплати", r"\bоплатить", r"\bотправь", r"\bперечисли",
                    r"\bпералічы", r"\bзаплаці", r"\bаплаці", r"\bпераведзі", r"\bpay\b", r"\btransfer\b", r"\bsend\b",
                    r"\b(новый платеж|оформи платеж|новы плацеж|новы плацёж|make a new payment)", r"\bсделай платеж", r"\bплатеж на\b", r"\bподготовь (платеж|плат)"],
    "to_sign": [r"на подпис", r"на подпіс", r"\bподпиши", r"\bпадпішы", r"\bto sign\b", r"\bsign\b", r"\bчерновик",
                r"\bчарнавік", r"\bdrafts?\b", r"ждут подтвержд"],
    "rule": [r"регулярн", r"каждый (месяц|недел)", r"кожны (месяц|тыдзень)", r"штомесяц", r"ежемесячн", r"еженедельн",
             r"\bevery (month|week)\b", r"\bmonthly\b", r"\bweekly\b", r"\bрасписани", r"\bschedule", r"автоплат"],
    "incoming": [r"поступлен", r"\bпришло\b", r"\bпрыйшло", r"\bпаступлен", r"\bincoming\b", r"\breceived\b",
                 r"кто (больше всех )?(заплатил|платит)", r"плательщик", r"\bpayers?\b"],
    "statement": [r"\bвыписк", r"\bвыпiск", r"\bвыпіск", r"\bstatement\b", r"\bоперации\b", r"\bаперацы", r"\btransactions\b",
                  r"\bистори"],
    "balance": [r"\bбаланс", r"\bостат", r"\bрэшт", r"\bbalance\b", r"сколько (у меня )?денег", r"колькі грошай",
                r"how much (money|do i have)", r"на счет", r"на рахунк"],
    "data_quality": [r"качеств\w* данн", r"провер\w* данн", r"невалидн", r"\bdata quality\b", r"ошибк\w* в данных"],
    "help": [r"что (ты )?можешь", r"какие платежи .*доступны", r"\bпомощь\b", r"\bчто (ты )?умеешь", r"\bшто ўмееш", r"\bwhat can you", r"\bhelp\b", r"\bдапамо"],
    "greeting": [r"\b(скажи привет|поздоров|поздоровася)", r"^\s*(привет|здравствуй|добрый|прывітанне|добры дзень|hi|hello|hey)\b"],
}
_REGEX = {k: [re.compile(p) for p in v] for k, v in KEYWORDS.items()}

BE_MARKERS = re.compile(r"[іў]|\b(грошы|грошай|плацёж|плацеж|калі|што|дзе|чаму|хопіць|знайдзі|апошні)\b")
EN_MARKERS = re.compile(r"\b(the|my|is|find|pay|what|why|how|money|payment|month)\b")

CURRENCIES = {"byn": "BYN", "бел": "BYN", "руб": "BYN", "р": "BYN", "br": "BYN", "бр": "BYN",
              "usd": "USD", "$": "USD", "долл": "USD", "dollar": "USD", "eur": "EUR", "€": "EUR", "евро": "EUR",
              "euro": "EUR", "rub": "RUB", "росс": "RUB", "₽": "RUB", "cny": "CNY", "юан": "CNY"}
_AMOUNT = re.compile(
    r"(?P<sign>[-−–]\s*)?(?<![\w№#./])(?P<num>\d{1,3}(?:[  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    r"(?![\d.]*\.\d{2,4}\b)\s*(?P<cur>byn|бел\w*|руб\w*|br\b|бр\b|р\.?(?=\s|$)|usd|\$|долл\w*|dollars?|eur|€|евро|euros?"
    r"|rub\b|₽|росс\w* руб\w*|cny|юан\w*)?", re.IGNORECASE)
_DOCNUM = re.compile(r"(?:№|#|номер\w*|нумар\w*|number)\s*(\d{1,10})")
_UNP = re.compile(r"(?<!\d)(\d{9})(?!\d)")
_IBAN = re.compile(r"\bBY\d{2}[A-Z0-9]{24}\b", re.IGNORECASE)
_DATE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?(?!\d)")

MONTHS = {
    1: ("январ", "студзен", "january", "jan"), 2: ("феврал", "лют", "february", "feb"),
    3: ("март", "сакавік", "сакавiк", "march"), 4: ("апрел", "красавік", "april"), 5: ("ма[йя]", "траўн", "may"),
    6: ("июн", "чэрвен", "june"), 7: ("июл", "ліпен", "july"), 8: ("август", "жнiўн", "жнівен", "жніўн", "august"),
    9: ("сентябр", "верасн", "september"), 10: ("октябр", "кастрычнік", "october"), 11: ("ноябр", "лістапад", "november", "nov"),
    12: ("декабр", "снеж", "december", "dec"),
}

SUPPLIER = re.compile(r"поставщик|пастаўшчык|supplier|vendor|контрагент|получател|атрымальнік|recipient")
REMAIN = re.compile(r"(оставь|оставить|пакінь|leave|keep)\D{0,25}(\d[\d  ]*(?:[.,]\d{1,2})?)")


def detect_lang(text: str) -> str:
    t = norm(text)
    if re.search(r"[a-z]{3,}", t) and not re.search(r"[а-яіў]", t):
        return "en"
    if BE_MARKERS.search(t):
        return "be"
    return "ru"


def parse_amount(text: str, loose: bool = False) -> dict | None:
    """Первая сумма в тексте: {'value': '480.00', 'currency': 'BYN', 'negative': bool, 'raw': '480 BYN'}.

    Номера документов (№ 12), даты (12.11) и УНП не считаются суммами.
    """
    t = norm(text)
    docs = {m.group(1) for m in _DOCNUM.finditer(t)}
    for m in _AMOUNT.finditer(t):
        num = m.group("num").replace(" ", "").replace(" ", "")
        if num in docs or len(num.replace(",", "").replace(".", "")) == 9 and num.isdigit():
            continue
        start = m.start("num")
        if _DATE.match(t, start) and _DATE.match(t, start).group(2) and "." in m.group(0) and not m.group("cur"):
            continue
        cur_raw = (m.group("cur") or "").strip()
        has_marker = loose or bool(cur_raw) or re.search(r"(сумм|на|amount|of|за|на суму)\s*$", t[:start]) or \
            re.fullmatch(r"\s*[-−–]?\s*\d[\d  ]*(?:[.,]\d{1,2})?\s*(byn|руб\w*|р\.?)?\s*", t)
        if not has_marker:
            continue
        try:
            value = Decimal(num.replace(",", "."))
        except InvalidOperation:
            continue
        currency = "BYN"
        for key, code in CURRENCIES.items():
            if cur_raw.startswith(key):
                currency = code
                break
        return {"value": f"{value:.2f}", "currency": currency, "negative": bool(m.group("sign")) or value == 0,
                "zero": value == 0, "raw": m.group(0).strip()}
    return None


def parse_period(text: str, today: date) -> dict | None:
    t = norm(text)
    dates = list(_DATE.finditer(t))
    if len(dates) >= 2:
        a, b = (_mkdate(m, today) for m in dates[:2])
        if a and b:
            return {"from": min(a, b).isoformat(), "to": max(a, b).isoformat(), "label": f"{a:%d.%m.%Y}–{b:%d.%m.%Y}"}
    if re.search(r"прошл\w* месяц|мінул\w* месяц|last month|previous month", t):
        first = today.replace(day=1)
        prev_last = first - timedelta(days=1)
        return {"from": prev_last.replace(day=1).isoformat(), "to": prev_last.isoformat(), "label": "last_month"}
    if re.search(r"этот месяц|этом месяце|гэты месяц|this month|текущ\w* месяц", t):
        return {"from": today.replace(day=1).isoformat(), "to": today.isoformat(), "label": "this_month"}
    if re.search(r"недел|тыдзен|тыдня|week", t):
        return {"from": (today - timedelta(days=6)).isoformat(), "to": today.isoformat(), "label": "week"}
    for month, stems in MONTHS.items():
        if any(re.search(rf"\b{s}", t) for s in stems):
            year = today.year if month <= today.month else today.year - 1
            explicit_year = re.search(r"\b(19\d{2}|20\d{2})\b", t)
            if explicit_year:
                year = int(explicit_year.group(1))
            start = date(year, month, 1)
            end = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1))
            return {"from": start.isoformat(), "to": end.isoformat(), "label": f"month:{month}"}
    if len(dates) == 1 and (d := _mkdate(dates[0], today)):
        return {"from": d.isoformat(), "to": d.isoformat(), "label": f"{d:%d.%m.%Y}"}
    return None


def _mkdate(m: re.Match, today: date) -> date | None:
    day, month = int(m.group(1)), int(m.group(2))
    year = m.group(3)
    year = int(year) + (2000 if year and len(year) == 2 else 0) if year else today.year
    try:
        return date(year, month, day)
    except ValueError:
        return None


def extract_slots(text: str, today: date, loose: bool = False) -> dict:
    t = norm(text)
    slots: dict = {}
    if (amount := parse_amount(text, loose)):
        slots["amount"] = amount
    if (period := parse_period(text, today)):
        slots["period"] = period
    if (m := _DOCNUM.search(t)):
        slots["doc_number"] = m.group(1)
    if (m := _IBAN.search(text.replace(" ", ""))):
        slots["iban"] = m.group(0).upper()
    if (m := _UNP.search(t)):
        slots["unp"] = m.group(1)
    if SUPPLIER.search(t):
        slots["generic_recipient"] = True
    if (m := REMAIN.search(t)):
        slots["min_balance"] = f"{Decimal(m.group(2).replace(' ', '').replace(' ', '').replace(',', '.')):.2f}"
    if re.search(r"14 (дн|дзён|days)|две недели|два тыдні|two weeks", t):
        slots["horizon"] = "14d"
    words = re.findall(r"[a-zа-яіў0-9'-]{3,}", t)
    slots["words"] = words
    return slots


def understand(text: str, today: date, awaiting: str | None = None) -> Intent:
    """Намерение по ключевым словам. awaiting — чего ждём в диалоге (amount, recipient, purpose, confirmation)."""
    lang = detect_lang(text)
    t = norm(text)
    slots = extract_slots(text, today)
    scores: dict[str, list[str]] = {}
    for name, regexes in _REGEX.items():
        hits = [rx.pattern for rx in regexes if rx.search(t)]
        if hits:
            scores[name] = hits
    order = ["why", "where_money", "cancel", "yes", "repeat_payment", "forecast", "rule", "to_sign", "find_payment",
             "new_payment", "incoming", "statement", "balance", "data_quality", "help", "greeting"]
    # «Оплати … каждый месяц» — правило, а не разовый платёж; «найди и повтори» — повтор.
    for name in order:
        if name in scores:
            if name in ("cancel", "yes") and len(t.split()) > 4 and awaiting != "confirmation":
                continue
            if name == "yes" and awaiting not in ("confirmation", "rule_activation"):
                continue
            if name in ("new_payment", "rule", "repeat_payment") and "amount" not in slots:
                slots = extract_slots(text, today, loose=True)
            return Intent(name, 0.9 if len(scores[name]) > 1 else 0.8, slots, lang, scores[name])
    if awaiting and (slots.get("amount") or slots.get("words")):
        return Intent("continue", 0.7, slots, lang, [f"awaiting:{awaiting}"])
    return Intent("unknown", 0.2, slots, lang, [])

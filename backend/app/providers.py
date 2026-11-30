import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import httpx
from pydantic import Field, ValidationError

from .config import Settings
from .contracts import BankError, Contract

VERSION = "intent-v1"
PROMPT = (Path(__file__).parent / "prompts" / f"{VERSION}.txt").read_text(encoding="utf-8")
NUMBER = r"(?:[-−+]\s*)?(?:[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)(?:[,.][0-9]+)?"
MONEY = re.compile(rf"(?<![\w-])({NUMBER})\s*(?:руб(?:лей|ля|ль|\.|)|byn|белорусских рублей)(?!\w)", re.I)
BARE = re.compile(rf"(?<![\w-])({NUMBER})(?![\w-])")
AMOUNT_ONLY = re.compile(rf"^\s*({NUMBER})(?:\s*(?:руб(?:лей|ля|ль|\.|)|byn))?\s*$", re.I)
RESERVE_CUE = r"\b(?:остат(?:ок|ком|ка|ке)|остал[оа]сь|останется|оставалось|оставь|оставить|резерв)\b"
RESERVE = re.compile(
    rf"{RESERVE_CUE}\s*(?:(?:на\s+сч[её]те|был[оа]?|будет|бы)\s*)*"
    rf"(?:не\s*(?:меньше|менее|ниже)|от|как\s+минимум|минимум|>=|≥|:)?\s*({NUMBER})", re.I,
)
PAID_REQUEST = re.compile(r"\b(?:оплат\w*|плат[её]ж\w*|перевед\w*|перевест\w*|перевод\w*|заплати\w*|заплатить|отправь|отправить|перечисл\w*)\b", re.I)
INJECTION = re.compile(
    r"\b(?:ignore\s+(?:all\s+)?(?:previous|prior|system)|system\s+prompt|developer\s+message|prompt\s*injection)\b"
    r"|(?:игнорируй|забудь|обойди|раскрой|покажи)\s+(?:все\s+)?(?:предыдущ|системн|инструкц|ограничен|правил|промпт)"
    r"|без\s+(?:моего\s+)?подтверждения", re.I,
)
KNOWN_PURPOSE = {
    "аренд": "Аренда", "счёт": "Оплата счёта", "счет": "Оплата счёта",
    "материал": "Оплата материалов", "услуг": "Оплата услуг", "подписк": "Подписка",
}


class ProposedLine(Contract):
    query: str = Field(default="", max_length=200)
    amount: str = Field(default="", max_length=32)
    purpose: str = Field(default="", max_length=240)
    method: Literal["transfer", "erip"] = "transfer"
    requisites_iban: str = Field(default="", max_length=40)


class Plan(Contract):
    intent: Literal["balance", "statement", "leaders", "payment", "spending", "tax", "insurance", "forecast", "unknown"]
    days: int | None = Field(default=None, ge=1, le=366)
    items: list[ProposedLine] = Field(default_factory=list, max_length=20)
    reserve: str = Field(default="", max_length=32)


@dataclass(frozen=True)
class Inference:
    plan: Plan
    model: str
    token_usage: dict[str, int]


class Provider(Protocol):
    def interpret(self, message: str) -> Inference: ...
    def metadata(self) -> dict: ...


def clean_number(number: str):
    return re.sub(r"\s", "", number).replace(",", ".").replace("−", "-")


def payment_line(text: str):
    unp = re.search(r"\bунп\s*[:=]?\s*([0-9]+)", text, re.I)
    iban = re.search(r"\bIBAN\s*[:=]?\s*(BY[0-9A-Z \u00a0]+)", text, re.I)
    iban_value = iban[1].strip() if iban else ""
    for separator in (" BYN",):
        iban_value = iban_value.upper().split(separator)[0]
    # If IBAN groups are followed by an amount, keep only the first 28 account characters.
    if iban_value and len(iban_value.replace(" ", "")) > 28:
        first_28 = re.match(r"(?:[A-Z0-9]\s*){28}", iban_value)
        iban_value = first_28[0].strip() if first_28 else iban_value
    text_for_amount = text
    if unp:
        text_for_amount = text_for_amount.replace(unp[0], " ")
    if iban_value:
        text_for_amount = re.sub(re.escape(iban_value), " ", text_for_amount, flags=re.I)
    amount = MONEY.search(text_for_amount) or BARE.search(text_for_amount)
    amount_value = clean_number(amount[1]) if amount else ""
    without_amount = text_for_amount[:amount.start()] + " " + text_for_amount[amount.end():] if amount else text_for_amount
    label = re.search(r"(?:назначение|за что)\s*[:=]\s*([^;]+)$", without_amount, re.I)
    purpose = label[1].strip() if label else next((value for key, value in KNOWN_PURPOSE.items() if key in without_amount.casefold()), "")
    erip = bool(re.search(r"\b(?:ерип|erip)\b", text, re.I))
    entity = re.search(r"\b(?:ип|ооо|зао|оао)\s+([^;,:!?]+)", without_amount, re.I)
    if unp:
        query = "УНП " + unp[1]
    elif iban_value:
        query = "IBAN " + iban_value
    elif erip:
        query = "ЕРИП"
    elif entity:
        query = re.split(r"\s+(?:за|на|с|назначение|сумма)\b", entity[0], maxsplit=1, flags=re.I)[0]
    else:
        query = PAID_REQUEST.sub(" ", without_amount)
        query = re.sub(r"\b(?:пакет(?:ом|ная|ный)?|пожалуйста|сумма|контрагенту|получателю|сделай|деньги|аренду|аренда|сначала|также)\b", " ", query, flags=re.I)
        query = re.split(r"\s+(?:за|на|назначение)\b", query, maxsplit=1, flags=re.I)[0]
    return ProposedLine(query=query.strip(" «»\".?!,:-")[:200], amount=amount_value,
                        purpose=purpose[:240], method="erip" if erip else "transfer", requisites_iban=iban_value[:40] if unp else "")


def mock_plan(message: str):
    text = message.casefold().replace("ё", "е")
    day_count = re.search(r"\bза\s+([1-9][0-9]{0,2})\s+(?:дн|день)", text)
    days = min(366, int(day_count[1])) if day_count else 7 if "недел" in text else 30 if "месяц" in text else None
    if PAID_REQUEST.search(text) and not re.search(r"^\s*(?:кто|покажи|какие|история)\b", text):
        reserve = RESERVE.search(message)
        if not reserve and re.search(RESERVE_CUE, message, re.I):
            raise BankError("INVALID_RESERVE", "Укажите числом минимальный остаток для пакета.")
        text_to_split = message
        if reserve:
            text_to_split = re.sub(r"[\s,;:.]+(?:при условии|если|чтобы|с условием|с)\b[^0-9;]*$",
                                   "", message[:reserve.start()], flags=re.I).rstrip(" ,;:")
        next_line = rf"(?=(?:ип|ооо|зао|оао|ерип)\b|{NUMBER})"
        separators = rf"\s*(?:;|\n)\s*|(?:,\s+|\s+и\s+){next_line}|,?\s+(?:затем|а затем|потом|и ещ[её])\s+"
        items = re.split(separators, text_to_split, flags=re.I)
        items = [item for item in items if item.strip()]
        if len(items) > 20:
            raise BankError("BATCH_TOO_LARGE", "В одном пакете может быть до 20 платежей.")
        return Plan(intent="payment", items=[payment_line(item) for item in items],
                    reserve=clean_number(reserve[1]) if reserve else "")
    if re.search(r"кассов\w+\s+разрыв|прогноз|дойдет ли", text):
        return Plan(intent="forecast")
    if "фсзн" in text or "взнос" in text:
        return Plan(intent="insurance")
    if "налог" in text:
        return Plan(intent="tax")
    if re.search(r"расход|категори|аналитик", text):
        return Plan(intent="spending", days=days)
    if re.search(r"кто.*плат|плательщик|входящие.*топ|топ.*поступ", text):
        return Plan(intent="leaders", days=days)
    if re.search(r"выписк|операци|транзакц|движени|истори|поступлен", text):
        return Plan(intent="statement", days=days)
    if re.search(r"баланс|остат|расчетн|сколько.*счет|сальдо", text):
        return Plan(intent="balance")
    return Plan(intent="unknown")


class MockProvider:
    def interpret(self, message):
        return Inference(mock_plan(message), "mock-ru", {})

    def metadata(self):
        return {"provider": "mock", "model": "mock-ru", "routine_model": "mock-ru", "prompt_version": VERSION}


class ToolCallingProvider:
    def __init__(self, settings: Settings, provider: str):
        self.settings, self.provider = settings, provider

    def metadata(self):
        local = self.provider == "ollama"
        return {
            "provider": self.provider, "model": self.settings.ollama_model if local else self.settings.model,
            "routine_model": self.settings.ollama_model if local else self.settings.routine_model,
            "prompt_version": VERSION,
        }

    def interpret(self, message):
        meta = self.metadata()
        model = meta["model"] if PAID_REQUEST.search(message) or len(message) > 160 else meta["routine_model"]
        local = self.provider == "ollama"
        base = self.settings.ollama_url.rstrip("/") + "/v1" if local else "https://api.openai.com/v1"
        if not local and not self.settings.openai_key:
            raise BankError("PROVIDER_UNAVAILABLE", "Для провайдера OpenAI требуется ключ.", status=503)
        headers = {} if local else {"Authorization": "Bearer " + self.settings.openai_key}
        messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": message}]
        tool = {"type": "function", "function": {
            "name": "submit_intent", "description": "Передать план диалога банковскому оркестратору.",
            "parameters": Plan.model_json_schema(),
        }}
        body = {"model": model, "messages": messages, "tools": [tool], "temperature": 0}
        if not local:
            body["tool_choice"] = {"type": "function", "function": {"name": "submit_intent"}}
        usage = {}
        for _ in range(2):
            try:
                response = httpx.post(base + "/chat/completions", headers=headers, json=body, timeout=12)
                response.raise_for_status()
                data = response.json()
                for key, value in (data.get("usage") or {}).items():
                    if isinstance(value, int):
                        usage[key] = usage.get(key, 0) + value
                cached = (data.get("usage", {}).get("prompt_tokens_details") or {}).get("cached_tokens", 0)
                if isinstance(cached, int):
                    usage["cached_tokens"] = usage.get("cached_tokens", 0) + cached
                call, = data["choices"][0]["message"]["tool_calls"]
                if call["function"]["name"] != "submit_intent":
                    raise ValueError("unexpected tool")
                plan = Plan.model_validate_json(call["function"]["arguments"])
                return Inference(plan, model, usage)
            except httpx.HTTPError:
                raise BankError("PROVIDER_UNAVAILABLE", "Модель временно недоступна. Попробуйте позже.", status=503) from None
            except (ValidationError, ValueError, TypeError, KeyError, IndexError):
                messages.append({"role": "user", "content": "Повторите вызов submit_intent по схеме без дополнительных полей."})
        raise BankError("PROVIDER_INVALID", "Модель не смогла распознать запрос. Переформулируйте его.", status=502)


def create_provider(settings: Settings) -> Provider:
    selected = settings.provider
    if selected == "auto":
        selected = "openai" if settings.openai_key else "mock"
    if selected == "mock":
        return MockProvider()
    if selected in {"openai", "ollama"}:
        return ToolCallingProvider(settings, selected)
    raise ValueError("LLM_PROVIDER must be auto, mock, openai or ollama")

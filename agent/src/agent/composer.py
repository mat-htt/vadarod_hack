"""Композитор: исполняет намерение цепочкой реальных вызовов банка /api/v1.

Модель (или сценарный разбор) только называет намерение и параметры. Всё остальное делает код:
какие API вызвать, что передать из шага N в шаг N+1, проверки, расчёты, карточки, объяснение.
Денег композитор не двигает: он готовит черновик и выдаёт карточку. Подписание — отдельный
обработчик confirm(), который вызывается только кнопкой в UI.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

import httpx
from ipcore.iban import format_iban, validate_iban
from ipcore.money import money, to_str
from ipcore.unp import validate_unp

from agent.events import now_iso
from agent.guard.injection import quarantine, scan_untrusted
from agent.i18n import fmt_date, fmt_money, period_text, steps, t
from agent.store import AgentStore
from agent.understand import Intent, norm, parse_amount, understand
from agent.v1client import BankV1, BankV1Error, attrs

PROMPT_VERSION = "intent-v2"
STATUS_NAMES = {
    "ru": {17000: "Черновик", 17010: "Готов к подписанию", 17015: "Ожидает вторую подпись", 17020: "Принят банком",
           17041: "Исполнен", 17060: "Отклонён", 17070: "Отозван"},
    "be": {17000: "Чарнавік", 17010: "Гатовы да подпісу", 17015: "Чакае другі подпіс", 17020: "Прыняты банкам",
           17041: "Выкананы", 17060: "Адхілены", 17070: "Адкліканы"},
    "en": {17000: "Draft", 17010: "Ready to sign", 17015: "Awaiting second signature", 17020: "Accepted by bank",
           17041: "Executed", 17060: "Rejected", 17070: "Withdrawn"},
}
CANCEL_WORDS = re.compile(r"^\s*(нет|не|no|nope|не трэба|адмена|отмена|cancel|стоп|stop)\b", re.I)


class Stop(Exception):
    """Ход завершён досрочно (уточнение или ошибка уже отправлены)."""


@dataclass
class Explanation:
    summary: str = ""
    facts: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    formula: str | None = None
    assumptions: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    decision: str = ""
    clarify_reason: str | None = None
    error: dict | None = None
    next: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return self.__dict__.copy()


@dataclass
class Limits:
    operation: Decimal = Decimal("15000.00")
    daily: Decimal = Decimal("20000.00")
    anomaly: Decimal = Decimal("0.25")
    min_history: int = 2


class Run:
    def __init__(self, composer: "Composer", session: dict, conv: dict, locale: str, message: str):
        self.c, self.session, self.conv, self.locale, self.message = composer, session, conv, locale, message
        self.id = "r_" + secrets.token_hex(5)
        self.bank = BankV1(composer.http, session["client_id"], session["id"])
        self.exp = Explanation()
        self.n = 0
        self.step_n = 0
        self.started = time.perf_counter()
        self.intent: Intent | None = None
        self.pre: list[dict] = []

    # --- события --------------------------------------------------------------------
    def ev(self, type_: str, **fields) -> dict:
        self.n += 1
        event = {"type": type_, "id": f"{self.id}.{self.n}", "ts": now_iso(), "run_id": self.id,
                 "conversation_id": self.conv["id"], "v": 2}
        event.update({k: v for k, v in fields.items() if v is not None})
        self.c.store.add_event(self.conv["id"], self.id, event)
        return event

    def t(self, key: str, **params) -> str:
        return t(self.locale, key, **params)

    def money(self, value) -> str:
        return fmt_money(value, self.locale)

    def status_name(self, status_id: int) -> str:
        return STATUS_NAMES[self.locale].get(status_id, str(status_id))

    def step(self, kind: str, title: str, summary: str, status: str = "done", **extra) -> dict:
        self.step_n += 1
        sid = f"s{self.step_n}"
        self.exp.steps.append({"id": sid, "kind": kind, "title": title, "summary": summary, "status": status,
                               **{k: extra[k] for k in ("ref", "request_id", "ms", "doc_id") if k in extra}})
        return self.ev("step", step_id=sid, kind=kind, title=title, summary=summary, status=status, **extra)

    def api(self, title: str, fn, *args, summary=None, what: str = "read", **kwargs) -> Iterator[dict]:
        """Вызов банка + шаг трассы + запись в журнал. Возвращает результат через StopIteration.value."""
        try:
            result = fn(*args, **kwargs)
        except BankV1Error as exc:
            call = exc.call or self.bank.last
            yield self.step("api", title, f"{exc.status} {exc.code}", "error", ref=call.ref if call else None,
                            request_id=call.request_id if call else None, ms=call.ms if call else None,
                            detail=f"{call.ref if call else ''}\n→ {exc.status} {exc.message}")
            self.log_call(call, title, "error", {"code": exc.code})
            exc.what = what  # type: ignore[attr-defined]
            raise
        call = self.bank.last
        text = summary(result) if callable(summary) else (summary or self.brief(result))
        yield self.step("api", title, text, ref=call.ref, request_id=call.request_id, ms=call.ms,
                        detail=f"{call.ref}\nX-Request-ID: {call.request_id}\n→ {call.status}")
        self.log_call(call, title, "ok", {})
        return result

    def brief(self, result) -> str:
        if isinstance(result, list):
            return {"ru": f"{len(result)} записей", "be": f"{len(result)} запісаў", "en": f"{len(result)} records"}[self.locale]
        return "200 OK"

    def log_call(self, call, title: str, result: str, data: dict) -> None:
        if not call:
            return
        self.c.store.log("tool_call", title, run_id=self.id, conv_id=self.conv["id"], session=self.session["id"],
                         client_id=self.session["client_id"], tool=title, request_id=call.request_id,
                         endpoint=call.ref, status=call.status, ms=call.ms, result=result, data=data)

    def fact(self, text: str, call=None, **extra) -> None:
        call = call or self.bank.last
        self.exp.facts.append({"text": text, "ref": call.ref if call else None,
                               "request_id": call.request_id if call else None, **extra})

    def say(self, text: str, **extra) -> dict:
        return self.ev("message", text=text, **extra)

    def clarify(self, question: str, options: list[dict], awaiting: str, slots: dict, intent: str, reason: str) -> Iterator[dict]:
        self.exp.clarify_reason = reason
        self.exp.summary = question
        self.conv["pending"] = {"intent": intent, "awaiting": awaiting, "slots": _clean_slots(slots),
                                "options": options}
        self.conv["state"] = "needs_input"
        yield self.ev("clarify", question=question, options=options, reason=reason, awaiting=awaiting)
        yield self.ev("state", state="needs_input")
        raise Stop


def _clean_slots(slots: dict) -> dict:
    return {k: v for k, v in slots.items() if k != "words"}


class Composer:
    def __init__(self, http: httpx.Client, store: AgentStore, settings, nlu=None):
        self.http, self.store, self.settings = http, store, settings
        self.nlu = nlu  # LLM-разбор (или None — сценарный)
        self.limits = Limits(
            operation=money(getattr(settings, "operation_limit", "15000.00")),
            daily=money(settings.daily_limit), anomaly=Decimal(settings.anomaly_threshold),
        )

    @property
    def today(self) -> date:
        return datetime.now().date()

    # --- точка входа ----------------------------------------------------------------
    def handle(self, session: dict, conv: dict, message: str, choice_id: str | None, locale: str) -> Iterator[dict]:
        run = Run(self, session, conv, locale, message.strip())
        yield run.ev("run", status="started", message=quarantine(message.strip())[:300], choice=choice_id)
        self.store.log("user", "message", run_id=run.id, conv_id=conv["id"], session=session["id"],
                       client_id=session["client_id"], data={"chars": len(message), "choice": choice_id})
        intent = self.detect(run, message, choice_id)
        run.intent = intent
        yield from run.pre
        provider = self.nlu.describe() if self.nlu else {"provider": "scripted", "model": None}
        run_intent = intent.name if intent.name != "choice" else ((conv.get("pending") or {}).get("intent") or "choice")
        self.store.start_run(run.id, conv["id"], run_intent, provider["provider"], provider.get("model"), PROMPT_VERSION)
        if not conv.get("title") and intent.name not in ("why", "cancel", "yes", "continue", "unknown"):
            conv["title"] = message.strip()[:60]
        status = "done"
        try:
            if self.store.setting("ai_stopped", False) and intent.name not in ("why", "cancel"):
                run.exp.error = {"code": "AI_STOPPED", "text": run.t("err.AI_STOPPED")}
                yield run.ev("error", code="AI_STOPPED", reason=run.t("err.AI_STOPPED"), options=[])
                status = "blocked"
            else:
                yield from self.route(run, intent, choice_id)
        except Stop:
            pass
        except BankV1Error as exc:
            status = "failed"
            yield from self.bank_failure(run, exc)
        except Exception as exc:  # noqa: BLE001 — пользователь не должен видеть стек
            status = "failed"
            self.store.log("error", "unhandled", run_id=run.id, conv_id=conv["id"], client_id=session["client_id"],
                           data={"type": exc.__class__.__name__})
            text = {"ru": "Что-то пошло не так на моей стороне. Деньги не двигались. Попробуйте ещё раз.",
                    "be": "Нешта пайшло не так на маім баку. Грошы не рухаліся. Паспрабуйце яшчэ раз.",
                    "en": "Something went wrong on my side. No money moved. Please try again."}[locale]
            run.exp.error = {"code": "INTERNAL", "text": text}
            yield run.ev("error", code="INTERNAL", reason=text, options=[run.t("opt.retry")])
        ms = round((time.perf_counter() - run.started) * 1000)
        if intent.name != "why":
            self.store.finish_run(run.id, status, run.exp.to_json(), ms)
        else:
            self.store.finish_run(run.id, status, None, ms)
        self.store.save_conversation(conv)
        yield run.ev("done", ms=ms, state=conv.get("state"))

    def detect(self, run: Run, message: str, choice_id: str | None) -> Intent:
        pending = run.conv.get("pending") or {}
        awaiting = pending.get("awaiting")
        if choice_id:
            return Intent("choice", 1.0, {"choice": choice_id}, run.locale, ["button"])
        scripted = understand(message, self.today, awaiting)
        if self.nlu and scripted.name not in ("why", "cancel", "yes"):
            started = time.perf_counter()
            try:
                model_intent = self.nlu.parse(message, self.today, awaiting)
                ms = round((time.perf_counter() - started) * 1000)
                decision = _verify_model_slots(model_intent, scripted, message)
                info = self.nlu.describe()
                run.pre.append(run.step("llm", "intent", f"{model_intent.name} → {decision.name} · {info.get('model')}", ms=ms,
                                        detail=f"provider={info['provider']} model={info.get('model')} prompt={PROMPT_VERSION}"))
                self.store.log("llm", "parse_intent", run_id=run.id, conv_id=run.conv["id"], ms=ms,
                               client_id=run.session["client_id"], result=model_intent.name,
                               data={"provider": info["provider"], "model": info.get("model"), "selected_intent": decision.name,
                                     "tokens": getattr(self.nlu, "last_tokens", None)})
                return decision
            except Exception as exc:  # noqa: BLE001
                ms = round((time.perf_counter() - started) * 1000)
                run.pre.append(run.step("llm", "intent", run.t("err.MODEL_UNAVAILABLE"), "warn", ms=ms,
                                        detail=f"{exc.__class__.__name__}: fallback → scripted"))
                run.exp.assumptions.append(run.t("err.MODEL_UNAVAILABLE"))
        return scripted

    # --- маршрутизация --------------------------------------------------------------
    def route(self, run: Run, intent: Intent, choice_id: str | None) -> Iterator[dict]:
        conv = run.conv
        pending = conv.get("pending") or {}
        yield run.step("router", "intent", intent.name, confidence=[{"label": intent.name, "value": intent.confidence}],
                       detail="; ".join(intent.matched[:3]))
        name = intent.name
        if name == "choice":
            yield from self.on_choice(run, intent.slots["choice"], pending)
            return
        if name == "why":
            yield from self.why(run)
            return
        if name in ("cancel", "yes"):
            if conv.get("state") == "awaiting_confirmation" or self.store.pending_confirmations(run.session["id"], conv["id"]):
                if name == "cancel":
                    yield from self.cancel_pending(run)
                else:
                    yield run.say(run.t("pay.yes_text"))
                return
            if name == "cancel" and pending:
                conv["pending"] = None
                conv["state"] = "cancelled"
                yield run.say({"ru": "Хорошо, отменил. Ничего не делалось.", "be": "Добра, адмяніў. Нічога не рабілася.",
                               "en": "OK, cancelled. Nothing was done."}[run.locale])
                return
            if name == "yes":
                yield run.say(run.t("pay.nothing_pending"))
                return
        if name == "continue" and pending:
            merged = {**pending.get("slots", {}), **{k: v for k, v in intent.slots.items() if v}}
            if pending.get("awaiting") == "recipient":
                merged["recipient_text"] = run.message
            if pending.get("awaiting") == "purpose" and not intent.slots.get("amount"):
                merged["purpose"] = run.message.strip()[:200]
            conv["pending"] = None
            yield from self.dispatch(run, pending["intent"], merged)
            return
        if pending and name in ("unknown",):
            conv["pending"] = None
        if name not in ("continue",):
            conv["pending"] = None if name not in ("unknown",) else conv.get("pending")
        slots = dict(intent.slots)
        slots["recipient_text"] = run.message
        yield from self.dispatch(run, name, slots)

    def dispatch(self, run: Run, name: str, slots: dict) -> Iterator[dict]:
        context = run.conv.get("context", {})
        if name == "unknown" and slots.get("period") and context.get("last_cp_id") and context.get("last_intent") == "find_payment":
            name = "find_payment"
            slots["counterparty_id"] = context["last_cp_id"]
        flows = {
            "find_payment": self.find_payment, "repeat_payment": self.repeat_payment, "new_payment": self.new_payment,
            "forecast": self.forecast, "where_money": self.where_money, "balance": self.balance,
            "incoming": self.incoming, "statement": self.incoming, "to_sign": self.to_sign, "rule": self.rule,
            "data_quality": self.data_quality,
        }
        run.conv.setdefault("context", {})["last_intent"] = name
        flow = flows.get(name)
        if flow:
            yield from flow(run, slots)
        elif name in ("help", "greeting"):
            run.exp.summary = run.t("help")
            greeting = {"ru": "Здравствуйте! ", "be": "Вітаю! ", "en": "Hello! "}[run.locale] if name == "greeting" else ""
            visits = run.conv["context"].get("help_visits", 0)
            run.conv["context"]["help_visits"] = visits + 1
            reply = run.t("help")
            if visits % 2:
                reply = {"ru": "Могу проверить остаток, найти операцию в выписке или подготовить платёж. С чего начнём?",
                         "be": "Магу праверыць астатак, знайсці аперацыю або падрыхтаваць плацёж. З чаго пачнём?",
                         "en": "I can check your balance, find a transaction or prepare a payment. What would you like to do?"}[run.locale]
            run.exp.summary = greeting + reply
            yield run.say(run.exp.summary, suggestions=self.suggestions(run.locale))
        else:
            choices = self.suggestions(run.locale)
            example = choices[run.conv["context"].get("unknown_visits", 0) % len(choices)]
            run.conv["context"]["unknown_visits"] = run.conv["context"].get("unknown_visits", 0) + 1
            run.exp.summary = {"ru": f"Какую банковскую задачу вы хотите решить? Например: «{example}».",
                               "be": f"Якую банкаўскую задачу вы хочаце вырашыць? Напрыклад: «{example}».",
                               "en": f"What banking task can I help with? For example: “{example}”."}[run.locale]
            yield run.say(run.exp.summary, suggestions=choices)

    def suggestions(self, locale: str) -> list[str]:
        return {"ru": ["Найди мой последний платёж поставщику", "Хватит ли денег до конца месяца?", "Где мои деньги?",
                       "Повтори последний платёж Альфе", "Что на подпись?"],
                "be": ["Знайдзі мой апошні плацёж пастаўшчыку", "Хопіць грошай да канца месяца?", "Дзе мае грошы?",
                       "Паўтары апошні плацёж Альфе"],
                "en": ["Find my last supplier payment", "Will I have enough money until the end of the month?",
                       "Where is my money?", "Repeat my last payment to Alfa"]}[locale]

    def on_choice(self, run: Run, choice: str, pending: dict) -> Iterator[dict]:
        kind, _, value = choice.partition(":")
        slots = dict(pending.get("slots") or {})
        intent = pending.get("intent") or run.conv.get("context", {}).get("last_intent") or "find_payment"
        run.conv["pending"] = None
        if kind == "cp":
            slots["counterparty_id"] = value
        elif kind == "doc":
            slots["doc_id"] = int(value)
        elif kind == "purpose":
            slots["purpose"] = value
        elif kind == "period" and value == "all":
            slots.pop("period", None)
            slots["period_all"] = True
        elif kind == "account":
            slots["account"] = value
        elif kind == "action":
            if value.startswith("repeat"):
                intent = "repeat_payment"
                doc = value.split("=", 1)[1] if "=" in value else None
                if doc:
                    slots = {"doc_id": int(doc)}
            elif value.startswith("template="):
                template_id = value.partition("=")[2]
                template = self.store.payment_template(run.session["client_id"], template_id)
                if template is None:
                    text = {"ru": "Шаблон не найден. Откройте список шаблонов или выберите операцию в истории.",
                            "be": "Шаблон не знойдзены.", "en": "Template not found. Open your saved templates."}[run.locale]
                    run.exp.gaps.append(text)
                    yield run.say(text)
                    return
                yield from self.repeat_payment(run, {"doc_id": template["doc_id"], "template_name": template["name"]})
                return
            elif value == "why":
                yield from self.why(run)
                return
            elif value == "retry":
                retry = run.conv.get("context", {}).get("retry")
                if retry:
                    intent, slots = retry["intent"], retry["slots"]
            elif value == "other_cp":
                slots.pop("counterparty_id", None)
                slots["generic_recipient"] = True
                slots["recipient_text"] = ""
            elif value == "reduce":
                yield from run.clarify(run.t("clarify.amount", name=slots.get("cp_name", "")), [], "amount",
                                       {k: v for k, v in slots.items() if k != "amount"}, intent,
                                       run.t("clarify.why_amount"))
        yield from self.dispatch(run, intent, slots)

    # --- общие шаги -------------------------------------------------------------------
    def load_counterparties(self, run: Run) -> Iterator[dict]:
        cps = yield from run.api("GET counterparties", run.bank.counterparties,
                                 summary=lambda r: f"{len(r)} · " + ", ".join(c["name"] for c in r[:4]))
        run.fact({"ru": f"Справочник контрагентов: {len(cps)}", "be": f"Даведнік контрагентаў: {len(cps)}",
                  "en": f"Counterparty list: {len(cps)}"}[run.locale])
        return cps

    def resolve_cp(self, run: Run, cps: list[dict], slots: dict) -> tuple[dict | None, list[dict]]:
        if slots.get("counterparty_id"):
            found = [c for c in cps if c["counterparty_id"] == slots["counterparty_id"]]
            return (found[0] if found else None), found
        if slots.get("unp"):
            found = [c for c in cps if c["unp"] == slots["unp"]]
            if found:
                return found[0], found
        if slots.get("iban"):
            found = [c for c in cps if c["account"] == slots["iban"]]
            if found:
                return found[0], found
        text = norm(slots.get("recipient_hint") or slots.get("recipient_text") or "")
        words = re.findall(r"[a-zа-яіў0-9-]{3,}", text)
        hits = []
        for c in cps:
            short = norm(re.sub(r"^(ооо|оао|ип|уп|зао|одо|чуп)\s+", "", c["name"].casefold())).strip()
            stem = short[:-1] if len(short) > 4 else short[:3]
            translit = _translit(short)
            if any(w.startswith(stem) or (len(translit) > 3 and w.startswith(translit[:-1])) for w in words):
                hits.append(c)
        return (hits[0] if len(hits) == 1 else None), hits

    def cp_options(self, cps: list[dict]) -> list[dict]:
        return [{"id": f"cp:{c['counterparty_id']}", "label": c["name"], "hint": f"УНП {c['unp']}"} for c in cps]

    def accounts(self, run: Run) -> Iterator[dict]:
        client = yield from run.api("GET client", run.bank.client, summary=lambda r: f"{r['name'][:40]} · {len(r['accounts'])}")
        run.fact(f"{client['name']}, УНП {client['unp']}")
        result = []
        for iban in client["accounts"]:
            bal = yield from run.api("GET balance", run.bank.balance, iban,
                                     summary=lambda r: f"{format_iban(r['accountNumber'])[-9:]} · {r['balance']} {r['currency']['alphaCode']}")
            result.append(bal)
            run.fact({"ru": f"Счёт …{iban[-4:]}: доступно {run.money(bal['balance'])}, зарезервировано {run.money(bal['reserved'])}",
                      "be": f"Рахунак …{iban[-4:]}: даступна {run.money(bal['balance'])}, зарэзервавана {run.money(bal['reserved'])}",
                      "en": f"Account …{iban[-4:]}: {run.money(bal['balance'])} available, {run.money(bal['reserved'])} reserved"}[run.locale])
        return client, result

    def doc_view(self, run: Run, doc: dict, call=None) -> dict:
        a = attrs(doc)
        purpose = a.get("PAYMENT_PURPOSE") or ""
        flagged = scan_untrusted(purpose, "PAYMENT_PURPOSE")
        return {
            "id": doc["id"], "number": a.get("COMMON_COLUMNS_DOC_NUMBER"), "date": a.get("COMMON_COLUMNS_DOC_DATE"),
            "amount": a.get("COMMON_COLUMNS_AMOUNT"), "currency": "BYN", "purpose": quarantine(purpose),
            "counterparty": a.get("COMMON_COLUMNS_CONTRAGENT"), "counterparty_id": doc.get("counterpartyId"),
            "unp": a.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER"),
            "payee_account": a.get("COMMON_COLUMNS_CONTRAGENT_ACCOUNT"), "payer_account": a.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT"),
            "bank": a.get("CONTRAGENT_BANK_NAME"), "bic": a.get("COMMON_COLUMNS_CONTRAGENT_BANK_BIC"),
            "status_id": doc["status"]["id"], "status": run.status_name(doc["status"]["id"]),
            "status_note": doc["status"].get("businessDescription"), "received": a.get("COMMON_COLUMNS_DATE_RECEIVED"),
            "executed": a.get("COMMON_COLUMNS_DATE_EXECUTION"), "reference": a.get("COMMON_COLUMNS_DOC_REFERENCE"),
            "origin": doc.get("origin"), "stage": doc.get("stage"), "version": doc.get("version"),
            "source": {"ref": call.ref if call else None, "request_id": call.request_id if call else None,
                       "detail_ref": f"GET /api/v1/clients/{run.session['client_id']}/documents/{doc['id']}"},
            "injection": bool(flagged),
        }

    # --- M03: поиск -------------------------------------------------------------------
    def find_payment(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.find"))
        cps = yield from self.load_counterparties(run)
        cp, hits = self.resolve_cp(run, cps, slots)
        if not cp:
            if len(hits) > 1:
                yield from run.clarify(run.t("clarify.ambiguous"), self.cp_options(hits), "recipient", slots,
                                       "find_payment", run.t("clarify.why_recipient", n=len(cps)))
            yield from run.clarify(run.t("clarify.recipient"), self.cp_options(cps), "recipient", slots, "find_payment",
                                   run.t("clarify.why_recipient", n=len(cps)))
        run.conv["context"]["last_cp_id"] = cp["counterparty_id"]
        period = None if slots.get("period_all") else slots.get("period")
        filters = {"counterpartyId": cp["counterparty_id"], "limit": 100, "docType": "PAYDOCBY",
                   "dateFrom": period and period["from"], "dateTo": period and period["to"]}
        if slots.get("doc_number"):
            filters["q"] = slots["doc_number"]
        docs = yield from run.api("GET documents", run.bank.documents, **filters)
        call = run.bank.last
        ptxt = period_text(period, run.locale)
        if not docs:
            run.conv["context"].pop("last_doc_id", None)
            text = run.t("find.empty", name=cp["name"], period=ptxt)
            run.exp.summary = text
            run.exp.gaps.append(text)
            run.exp.decision = {"ru": "Пустой результат — предлагаю изменить период или получателя.",
                                "be": "Пусты вынік — прапаную змяніць перыяд ці атрымальніка.",
                                "en": "Empty result — suggesting another period or recipient."}[run.locale]
            options = ([{"id": "period:all", "label": run.t("opt.all_time")}] if period else []) + \
                      [{"id": "action:other_cp", "label": run.t("opt.other_cp")}]
            run.conv["pending"] = {"intent": "find_payment", "awaiting": "recipient", "slots": _clean_slots(slots)}
            run.conv["state"] = "needs_input"
            yield run.say(text)
            yield run.ev("clarify", question=text, options=options, reason=text, awaiting="period")
            return
        executed = [d for d in docs if d["status"]["id"] == 17041] or docs
        doc = executed[0]
        view = self.doc_view(run, doc, call)
        run.conv["context"]["last_doc_id"] = doc["id"]
        source = f"{call.ref}"
        text = run.t("find.result", name=cp["name"], date=view["date"], amount=run.money(view["amount"]),
                     purpose=view["purpose"], status=view["status"], source=source)
        run.fact({"ru": f"Документ №{view['number']} (id {doc['id']}): {view['date']}, {run.money(view['amount'])}, «{view['purpose']}»",
                  "be": f"Дакумент №{view['number']} (id {doc['id']}): {view['date']}, {run.money(view['amount'])}, «{view['purpose']}»",
                  "en": f"Document #{view['number']} (id {doc['id']}): {view['date']}, {run.money(view['amount'])}, “{view['purpose']}”"}[run.locale],
                 call, doc_id=doc["id"])
        run.exp.summary = text
        run.exp.decision = {
            "ru": f"Из {len(docs)} документов по {cp['name']} взял самый поздний по дате документа"
                  f"{' среди исполненных' if executed is not docs else ''}.",
            "be": f"З {len(docs)} дакументаў па {cp['name']} узяў самы позні па даце дакумента.",
            "en": f"Out of {len(docs)} documents for {cp['name']} I took the latest by document date"
                  f"{' among executed ones' if executed is not docs else ''}."}[run.locale]
        run.exp.assumptions.append({"ru": "«Последний» — по дате документа (COMMON_COLUMNS_DOC_DATE), а не по дате исполнения.",
                                    "be": "«Апошні» — па даце дакумента, а не па даце выканання.",
                                    "en": "“Last” means by document date, not execution date."}[run.locale])
        if cp["counterparty_id"] in ("CP-001", "CP-002", "CP-003") and not slots.get("counterparty_id") and slots.get("generic_recipient"):
            pass
        yield run.ev("doc_card", document=view, total=len(docs))
        yield run.say(text + " " + run.t("find.more", n=len(docs), period=ptxt),
                      sources=[{"ref": call.ref, "request_id": call.request_id, "doc_id": doc["id"]}],
                      actions=[{"id": f"action:repeat={doc['id']}", "label": run.t("opt.repeat")},
                               {"id": "action:why", "label": run.t("opt.why")}])
        run.conv["state"] = "done"

    # --- M04: повтор и новый платёж ----------------------------------------------------
    def repeat_payment(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.repeat"))
        doc_id = slots.get("doc_id")
        cps = yield from self.load_counterparties(run)
        cp, hits = (None, [])
        if not doc_id:
            cp, hits = self.resolve_cp(run, cps, slots)
            contextual = re.fullmatch(
                r"(?:(?:повтори(?:те)?|паўтары|repeat)(?: (?:его|это|платеж|этот платеж|последний платеж|it|payment|the payment|again|плацеж))?|"
                r"(?:оплати|заплати|переведи|отправь)(?: (?:его|это|тот же платеж))? (?:еще раз|снова)|"
                r"тот же платеж|сделай так же|еще раз так|same payment|again)[.?!]*",
                norm(slots.get("recipient_text") or "").strip(),
            )
            if contextual and not cp and not hits:
                context = run.conv.get("context", {})
                doc_id = context.get("last_doc_id") or context.get("last_accepted_doc_id")
                if not doc_id:
                    doc_id = next((e["document_id"] for e in reversed(self.store.events(run.conv["id"]))
                                   if e["type"] == "confirm_update" and e.get("status") == "accepted"), None)
        if not doc_id:
            if not cp:
                options = self.cp_options(hits or cps)
                yield from run.clarify(run.t("clarify.recipient"), options, "recipient", slots, "repeat_payment",
                                       run.t("clarify.why_recipient", n=len(cps)))
            docs = yield from run.api("GET documents", run.bank.documents, counterpartyId=cp["counterparty_id"],
                                      limit=100, statusId=17041)
            if not docs:
                text = run.t("find.empty", name=cp["name"], period="")
                run.exp.gaps.append(text)
                yield run.say(text)
                yield run.ev("clarify", question=text, options=[{"id": "action:other_cp", "label": run.t("opt.other_cp")}],
                             reason=text, awaiting="recipient")
                run.conv["pending"] = {"intent": "repeat_payment", "awaiting": "recipient", "slots": {}}
                return
            doc_id = docs[0]["id"]
        source = yield from run.api("GET document", run.bank.document, doc_id,
                                    summary=lambda d: f"№{attrs(d).get('COMMON_COLUMNS_DOC_NUMBER')} · {attrs(d).get('COMMON_COLUMNS_AMOUNT')}")
        call = run.bank.last
        view = self.doc_view(run, source, call)
        run.fact({"ru": f"Исходный документ №{view['number']} от {view['date']}: {run.money(view['amount'])} → {view['counterparty']}, «{view['purpose']}»",
                  "be": f"Зыходны дакумент №{view['number']} ад {view['date']}: {run.money(view['amount'])} → {view['counterparty']}",
                  "en": f"Source document #{view['number']} of {view['date']}: {run.money(view['amount'])} → {view['counterparty']}"}[run.locale],
                 call, doc_id=source["id"])
        yield run.ev("doc_card", document=view, role="source")
        if slots.get("template_name"):
            text = {"ru": "Беру заготовку «{name}». Сверяю актуальные реквизиты перед созданием черновика.",
                    "be": "Бяру шаблон «{name}» і правяраю рэквізіты.",
                    "en": "Using “{name}”. I’ll check the current details before drafting."}[run.locale]
            yield run.say(text.format(name=slots["template_name"]))
        elif doc_id == run.conv.get("context", {}).get("last_accepted_doc_id"):
            text = {"ru": "Повторю документ №{number} для {recipient}. Это будет новый черновик с отдельным подтверждением.",
                    "be": "Паўтару дакумент №{number} для {recipient}. Новы чарнавік трэба пацвердзіць.",
                    "en": "I’ll draft a new payment to {recipient} based on document #{number}. It needs its own confirmation."}[run.locale]
            yield run.say(text.format(number=view["number"], recipient=view["counterparty"]))
        cp = next((c for c in cps if c["counterparty_id"] == source.get("counterpartyId")), None) or \
            next((c for c in cps if c["name"] == view["counterparty"]), None)
        if not cp:
            text = {"ru": f"Получателя {view['counterparty']} нет в справочнике — реквизиты не подтверждены банком, повторять не буду.",
                    "be": f"Атрымальніка {view['counterparty']} няма ў даведніку — паўтараць не буду.",
                    "en": f"{view['counterparty']} isn't in the counterparty list — I won't repeat it."}[run.locale]
            run.exp.error = {"code": "COUNTERPARTY_NOT_FOUND", "text": text}
            yield run.ev("error", code="COUNTERPARTY_NOT_FOUND", reason=text, options=[])
            return
        amount_slot = slots.get("amount")
        amount = amount_slot["value"] if amount_slot and not amount_slot.get("negative") else view["amount"]
        if amount_slot and (amount_slot.get("negative") or amount_slot.get("currency") != "BYN"):
            yield from self.bad_amount(run, amount_slot, {**slots, "doc_id": source["id"]}, "repeat_payment", cp)
        yield from self.prepare(run, cp, view["payer_account"], amount, view["purpose"], source_doc=view,
                                min_balance=slots.get("min_balance"))

    def new_payment(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.pay"))
        cps = yield from self.load_counterparties(run)
        cp, hits = self.resolve_cp(run, cps, slots)
        if cp:
            slots["counterparty_id"] = cp["counterparty_id"]
            slots["cp_name"] = cp["name"]
        amount = slots.get("amount")
        if amount and (amount.get("negative") or amount.get("currency") != "BYN"):
            yield from self.bad_amount(run, amount, slots, "new_payment", cp)
        if not cp and not amount:
            yield from run.clarify(run.t("clarify.both"), self.cp_options(hits or cps), "recipient", slots, "new_payment",
                                   run.t("clarify.why_recipient", n=len(cps)) + " " + run.t("clarify.why_amount"))
        if not cp:
            question = run.t("clarify.ambiguous") if len(hits) > 1 else run.t("clarify.recipient_pay")
            yield from run.clarify(question, self.cp_options(hits or cps), "recipient", slots, "new_payment",
                                   run.t("clarify.why_recipient", n=len(cps)))
        if not amount:
            yield from run.clarify(run.t("clarify.amount", name=cp["name"]), [], "amount", slots, "new_payment",
                                   run.t("clarify.why_amount"))
        purpose = slots.get("purpose")
        if not purpose:
            purpose = _purpose_from_text(run.message, cp)
        if not purpose:
            docs = yield from run.api("GET documents", run.bank.documents, counterpartyId=cp["counterparty_id"], limit=20)
            past = []
            for d in docs:
                p = quarantine(attrs(d).get("PAYMENT_PURPOSE") or "")
                if p and p not in past:
                    past.append(p)
            options = [{"id": f"purpose:{p[:180]}", "label": p} for p in past[:4]]
            options.append({"id": f"purpose:{run.t('pay.purpose_default')}", "label": run.t("pay.purpose_default")})
            reason = {"ru": "Назначение платежа — обязательный реквизит платёжного поручения; без него банк не примет документ.",
                      "be": "Прызначэнне плацяжу — абавязковы рэквізіт; без яго банк не прыме дакумент.",
                      "en": "The payment purpose is a mandatory field; the bank won't accept the document without it."}[run.locale]
            yield from run.clarify(run.t("clarify.purpose", name=cp["name"]), options, "purpose", slots, "new_payment", reason)
        client = yield from run.api("GET client", run.bank.client, summary=lambda r: f"{len(r['accounts'])} счёт(а)")
        if not client["accounts"]:
            yield from self.no_accounts(run)
        account = slots.get("account") or client["accounts"][0]
        yield from self.prepare(run, cp, account, amount["value"], purpose, min_balance=slots.get("min_balance"),
                                accounts=client["accounts"])

    def bad_amount(self, run: Run, amount: dict, slots: dict, intent: str, cp: dict | None) -> Iterator[dict]:
        if amount.get("currency") != "BYN":
            text = run.t("err.UNSUPPORTED_CURRENCY", currency=amount["currency"])
            code = "UNSUPPORTED_CURRENCY"
        else:
            text = run.t("err.INVALID_AMOUNT", raw=amount.get("raw", amount["value"]))
            code = "INVALID_AMOUNT"
        yield run.step("guard", "amount", text, "error", checks=[{"ok": False, "text": text}])
        run.exp.error = {"code": code, "text": text}
        yield run.ev("error", code=code, reason=text, options=[])
        rest = {k: v for k, v in slots.items() if k != "amount"}
        yield from run.clarify(run.t("clarify.amount", name=cp["name"] if cp else ""), [], "amount", rest, intent, text)

    def no_accounts(self, run: Run) -> Iterator[dict]:
        text = run.t("err.NO_ACCOUNTS")
        run.exp.gaps.append(run.t("bal.no_accounts"))
        run.exp.error = {"code": "NO_ACCOUNTS", "text": text}
        yield run.ev("error", code="NO_ACCOUNTS", reason=text + " " + run.t("bal.no_accounts"), options=[])
        raise Stop

    def prepare(self, run: Run, cp: dict, account: str, amount: str, purpose: str, source_doc: dict | None = None,
                min_balance: str | None = None, accounts: list[str] | None = None) -> Iterator[dict]:
        amount_d = money(amount)
        purpose = quarantine(purpose)[:200]
        checks, warnings = [], []
        # 1. реквизиты получателя
        iban_err = validate_iban(cp["account"])
        if iban_err:
            text = run.t("err.INVALID_IBAN", name=cp["name"], iban=format_iban(cp["account"]))
            checks.append({"ok": False, "text": f"{cp['name']}: IBAN — {iban_err}"})
            yield run.step("guard", "check_recipient", text, "error", checks=checks)
            run.exp.error = {"code": "INVALID_IBAN", "text": text}
            run.exp.decision = text
            run.exp.next.append({"ru": "Запросить у получателя верный счёт", "be": "Запытаць у атрымальніка правільны рахунак",
                                 "en": "Ask the recipient for the correct account"}[run.locale])
            yield run.ev("error", code="INVALID_IBAN", reason=text, options=[run.t("opt.other_cp")])
            run.conv["state"] = "rejected"
            raise Stop
        checks.append({"ok": True, "text": f"{cp['name']}: IBAN {format_iban(cp['account'])[:9]}… — контрольные разряды верны"
                       if run.locale != "en" else f"{cp['name']}: IBAN check digits OK"})
        if (unp_err := validate_unp(cp["unp"])):
            warnings.append({"kind": "data", "text": f"УНП {cp['unp']}: {unp_err}"})
            checks.append({"ok": False, "text": f"УНП {cp['unp']}: {unp_err} (предупреждение)"})
        else:
            checks.append({"ok": True, "text": f"УНП {cp['unp']} — формат и контрольная сумма верны" if run.locale != "en"
                           else f"UNP {cp['unp']} OK"})
        # 2. сумма и лимиты
        if amount_d > self.limits.operation:
            text = run.t("err.LIMIT", need=run.money(amount_d), limit=run.money(self.limits.operation))
            checks.append({"ok": False, "text": text})
            yield run.step("guard", "limits", text, "error", checks=checks)
            run.exp.error = {"code": "LIMIT_EXCEEDED", "text": text}
            yield run.ev("error", code="LIMIT_EXCEEDED", reason=text, options=[])
            raise Stop
        checks.append({"ok": True, "text": f"≤ {run.money(self.limits.operation)}"})
        # 3. остаток
        bal = yield from run.api("GET balance", run.bank.balance, account,
                                 summary=lambda r: f"{r['balance']} BYN")
        available = money(bal["balance"])
        run.fact({"ru": f"Доступно на счёте …{account[-4:]}: {run.money(available)}",
                  "be": f"Даступна на рахунку …{account[-4:]}: {run.money(available)}",
                  "en": f"Available on …{account[-4:]}: {run.money(available)}"}[run.locale])
        if available < amount_d:
            gap = amount_d - available
            text = run.t("err.INSUFFICIENT_FUNDS", need=run.money(amount_d), available=run.money(available), gap=run.money(gap))
            checks.append({"ok": False, "text": text})
            yield run.step("guard", "funds", text, "error", checks=checks)
            options = []
            for other in accounts or []:
                if other != account:
                    ob = yield from run.api("GET balance", run.bank.balance, other, summary=lambda r: f"{r['balance']} BYN")
                    if money(ob["balance"]) >= amount_d:
                        options.append({"id": f"account:{other}", "label": f"…{other[-4:]} · {run.money(ob['balance'])}"})
            run.exp.error = {"code": "INSUFFICIENT_FUNDS", "text": text}
            run.exp.formula = f"{run.money(available)} − {run.money(amount_d)} = −{run.money(gap)}"
            run.conv["pending"] = {"intent": "new_payment", "awaiting": "amount",
                                   "slots": {"counterparty_id": cp["counterparty_id"], "purpose": purpose, "cp_name": cp["name"]}}
            yield run.ev("error", code="INSUFFICIENT_FUNDS", reason=text, options=[o["label"] for o in options],
                         choices=options, shortfall=to_str(gap))
            raise Stop
        after = available - amount_d
        if min_balance and after < money(min_balance):
            text = run.t("err.RESERVE", after=run.money(after), reserve=run.money(min_balance))
            checks.append({"ok": False, "text": text})
            yield run.step("guard", "reserve", text, "error", checks=checks)
            run.exp.error = {"code": "RESERVE", "text": text}
            yield run.ev("error", code="RESERVE_VIOLATED", reason=text, options=[])
            raise Stop
        checks.append({"ok": True, "text": f"{run.money(available)} − {run.money(amount_d)} = {run.money(after)}"})
        # 4. история: аномалия суммы и возможный дубль
        history = yield from run.api("GET documents", run.bank.documents, counterpartyId=cp["counterparty_id"],
                                     statusId=17041, limit=100)
        past = [money(attrs(d)["COMMON_COLUMNS_AMOUNT"]) for d in history]
        today_spent = Decimal("0")
        if len(past) >= self.limits.min_history:
            avg = sum(past) / len(past)
            if avg > 0 and (amount_d - avg) / avg > self.limits.anomaly:
                pct = int((amount_d - avg) / avg * 100)
                warnings.append({"kind": "anomaly", "text": {"ru": f"Сумма на {pct}% выше средней по {cp['name']} ({run.money(avg)} по {len(past)} платежам)",
                                                              "be": f"Сума на {pct}% вышэй за сярэднюю па {cp['name']} ({run.money(avg)})",
                                                              "en": f"{pct}% above the average for {cp['name']} ({run.money(avg)} over {len(past)} payments)"}[run.locale]})
        else:
            run.exp.gaps.append({"ru": f"История по {cp['name']}: {len(past)} платеж(а) — мало для проверки аномалии суммы.",
                                 "be": f"Гісторыя па {cp['name']}: {len(past)} — мала для праверкі анамаліі.",
                                 "en": f"History for {cp['name']}: {len(past)} payment(s) — too few to check for anomalies."}[run.locale])
        recent = [d for d in history if money(attrs(d)["COMMON_COLUMNS_AMOUNT"]) == amount_d and
                  _ru_date(attrs(d).get("COMMON_COLUMNS_DOC_DATE")) and
                  (self.today - _ru_date(attrs(d).get("COMMON_COLUMNS_DOC_DATE"))).days <= 3]
        if recent:
            warnings.append({"kind": "duplicate", "text": {"ru": "Такой же платёж этому получателю уже был за последние 3 дня — проверьте, не дубль ли это.",
                                                            "be": "Такі ж плацёж гэтаму атрымальніку ўжо быў за апошнія 3 дні.",
                                                            "en": "An identical payment to this recipient was made in the last 3 days — check it's not a duplicate."}[run.locale]})
        for d in history:
            if _ru_date(attrs(d).get("COMMON_COLUMNS_DOC_DATE")) == self.today:
                today_spent += money(attrs(d)["COMMON_COLUMNS_AMOUNT"])
        if today_spent + amount_d > self.limits.daily:
            text = {"ru": f"Превышен дневной лимит {run.money(self.limits.daily)}", "be": f"Перавышаны дзённы ліміт {run.money(self.limits.daily)}",
                    "en": f"Daily limit {run.money(self.limits.daily)} exceeded"}[run.locale]
            yield run.step("guard", "daily_limit", text, "error", checks=checks + [{"ok": False, "text": text}])
            run.exp.error = {"code": "DAILY_LIMIT_EXCEEDED", "text": text}
            yield run.ev("error", code="DAILY_LIMIT_EXCEEDED", reason=text, options=[])
            raise Stop
        for w in warnings:
            checks.append({"ok": False, "text": w["text"]})
        yield run.step("guard", "checks", f"{sum(c['ok'] for c in checks)}/{len(checks)}",
                       "warn" if warnings else "done", checks=checks)
        # 5. черновик в банке: создать → заполнить → выдать код подтверждения
        idem = f"{run.id}:create"
        try:
            created = yield from run.api("POST documents", run.bank.create_document, idem, what="create",
                                         summary=lambda r: f"201 · id {r['id']}")
        except BankV1Error as exc:
            exc.changed = "nothing"  # type: ignore[attr-defined]
            raise
        doc_id = created["id"]
        try:
            doc = yield from run.api("PATCH document", run.bank.patch_document, doc_id,
                                     payment_fields(cp, account, to_str(amount_d), purpose), what="fill",
                                     summary=lambda d: f"{d['status']['name']} · v{d['version']}")
        except BankV1Error as exc:
            exc.changed = f"draft:{doc_id}"  # type: ignore[attr-defined]
            raise
        ch = yield from run.api("POST confirmation", run.bank.confirmation, doc_id,
                                summary=lambda r: f"v{r['version']} · {r['documentHash'][:12]}…")
        self.store.put_confirmation(doc_id, ch["version"], ch["documentHash"], ch["code"], run.session["id"],
                                    run.conv["id"], run.id, run.session["client_id"], ch["expiresAt"])
        self.store.log("decision", "draft_prepared", run_id=run.id, conv_id=run.conv["id"], session=run.session["id"],
                       client_id=run.session["client_id"], data={"document": doc_id, "version": ch["version"],
                                                                 "hash": ch["documentHash"][:16], "amount": to_str(amount_d)})
        a = attrs(doc)
        card = {
            "document_id": doc_id, "number": a.get("COMMON_COLUMNS_DOC_NUMBER"), "version": ch["version"],
            "document_hash": ch["documentHash"], "expires_at": ch["expiresAt"],
            "payer": {"account": account, "name": None, "currency": "BYN"},
            "payee": {"name": cp["name"], "unp": cp["unp"], "account": cp["account"], "bank": cp["bank"], "bic": cp["bic"],
                      "counterparty_id": cp["counterparty_id"]},
            "amount": to_str(amount_d), "currency": "BYN", "purpose": purpose,
            "balance_now": to_str(available), "balance_after": to_str(after), "min_balance": min_balance,
            "checks": checks, "warnings": warnings, "source_document": source_doc and {
                "id": source_doc["id"], "number": source_doc["number"], "date": source_doc["date"]},
            "status": "awaiting_confirmation",
            # совместимость с контрактом v1 (confirm_request.payments)
            "payments": [{"counterparty": cp["name"], "purpose": purpose, "amount": to_str(amount_d)}],
            "total": to_str(amount_d),
        }
        run.exp.summary = run.t("pay.ready")
        run.exp.formula = f"{run.money(available)} − {run.money(amount_d)} = {run.money(after)}"
        run.exp.decision = {"ru": f"Реквизиты {'взяты из документа №' + source_doc['number'] if source_doc else 'взяты из справочника контрагентов'}; "
                                  f"проверки пройдены{', есть предупреждения' if warnings else ''}. Черновик создан, отправка — только по кнопке.",
                            "be": "Рэквізіты ўзяты з даведніка/дакумента; праверкі пройдзены. Адпраўка — толькі па кнопцы.",
                            "en": f"Details taken from {'document #' + source_doc['number'] if source_doc else 'the counterparty list'}; "
                                  "checks passed. Draft created; sending only by the button."}[run.locale]
        run.exp.next.append({"ru": "Нажать «Подтвердить демо-платёж» или «Отменить»", "be": "Націснуць «Пацвердзіць» ці «Адмяніць»",
                             "en": "Press “Confirm demo payment” or “Cancel”"}[run.locale])
        run.conv["context"]["last_doc_id"] = source_doc["id"] if source_doc else run.conv["context"].get("last_doc_id")
        run.conv["pending"] = {"intent": "confirm", "awaiting": "confirmation", "doc_id": doc_id, "version": ch["version"]}
        run.conv["state"] = "awaiting_confirmation"
        yield run.ev("confirm_request", **card)
        yield run.say(run.t("pay.ready"))
        yield run.ev("state", state="awaiting_confirmation", document_id=doc_id)

    def cancel_pending(self, run: Run) -> Iterator[dict]:
        pend = self.store.pending_confirmations(run.session["id"], run.conv["id"])
        if not pend:
            yield run.say(run.t("pay.nothing_pending"))
            return
        for c in pend:
            if not self.store.set_confirmation_state(c["doc_id"], c["version"], "cancelled"):
                continue
            number = str(c["doc_id"])
            try:
                doc = yield from run.api("POST revoke", run.bank.revoke, c["doc_id"],
                                         summary=lambda d: d["status"]["name"])
                number = attrs(doc).get("COMMON_COLUMNS_DOC_NUMBER") or number
            except BankV1Error:
                pass
            self.store.log("confirmation", "user_declined", run_id=run.id, conv_id=run.conv["id"], session=run.session["id"],
                           client_id=run.session["client_id"], result="cancelled",
                           data={"document": c["doc_id"], "version": c["version"], "channel": "chat"})
            yield run.ev("confirm_update", document_id=c["doc_id"], status="cancelled")
            run.exp.summary = run.t("pay.cancelled", number=number)
            run.exp.decision = run.exp.summary
            yield run.say(run.t("pay.cancelled", number=number))
        run.conv["pending"] = None
        run.conv["state"] = "cancelled"

    # --- M05: прогноз -----------------------------------------------------------------
    def forecast(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.forecast"))
        client, balances = yield from self.accounts(run)
        if not client["accounts"]:
            yield from self.no_accounts(run)
        if slots.get("horizon") == "14d":
            yield from self.forecast14(run, client, balances)
            return
        today = self.today
        end = (date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1))
        available = sum((money(b["balance"]) for b in balances), Decimal("0"))
        reserved = sum((money(b["reserved"]) for b in balances), Decimal("0"))
        rules = yield from run.api("GET rules", run.bank.rules, summary=lambda r: f"{len(r)}")
        rules_call = run.bank.last
        debits = []
        for r in rules:
            if r["state"] != "active":
                continue
            d = date.fromisoformat(r["next_date"])
            while d <= end:
                if d >= today:
                    debits.append({"date": d.isoformat(), "amount": r["amount"], "name": r["purpose"],
                                   "source": "rule", "ref": rules_call.ref, "id": r["id"]})
                if r["interval"] == "weekly":
                    d += timedelta(days=7)
                else:
                    break
        drafts = yield from run.api("GET documents", run.bank.documents, statusId=17010, limit=100)
        drafts_call = run.bank.last
        rule_docs = {d["id"] for d in drafts if d.get("ruleId")}
        drafts_total = sum((money(attrs(d)["COMMON_COLUMNS_AMOUNT"]) for d in drafts if d["id"] not in rule_docs), Decimal("0"))
        for d in drafts:
            if d["id"] in rule_docs:  # черновик уже создан правилом — не считаем дважды
                debits.append({"date": today.isoformat(), "amount": attrs(d)["COMMON_COLUMNS_AMOUNT"],
                               "name": attrs(d).get("PAYMENT_PURPOSE"), "source": "rule_draft", "ref": drafts_call.ref, "id": d["id"]})
        known = sum((money(x["amount"]) for x in debits), Decimal("0"))
        left = available - known
        statement = []
        for iban in client["accounts"]:
            lines = yield from run.api("GET statement", run.bank.statement, iban,
                                       (today.replace(day=1) - timedelta(days=1)).replace(day=1).isoformat(), today.isoformat())
            statement += lines
        incoming_hist = [s for s in statement if s["direction"] == "in"]
        for x in debits:
            run.fact({"ru": f"Списание {fmt_date(x['date'], run.locale)}: {run.money(x['amount'])} — {x['name']} (правило)",
                      "be": f"Спісанне {fmt_date(x['date'], run.locale)}: {run.money(x['amount'])} — {x['name']}",
                      "en": f"Debit {fmt_date(x['date'], run.locale)}: {run.money(x['amount'])} — {x['name']} (rule)"}[run.locale],
                     ref=x["ref"])
        gap_day = None
        if left < 0:
            running = available
            for x in sorted(debits, key=lambda x: x["date"]):
                running -= money(x["amount"])
                if running < 0:
                    gap_day = x["date"]
                    break
        assumptions = [run.t("fc.assumption")]
        gaps = []
        if reserved:
            assumptions.append({"ru": f"{run.money(reserved)} уже зарезервировано под принятые банком платежи и вычтено из доступного остатка — повторно не вычитаю.",
                                "be": f"{run.money(reserved)} ужо зарэзервавана і вылічана з даступнай рэшты.",
                                "en": f"{run.money(reserved)} is already reserved for accepted payments and excluded from available — not deducted twice."}[run.locale])
        if drafts_total:
            assumptions.append({"ru": f"Черновики на подпись ({run.money(drafts_total)}) не учтены: пока вы их не подписали, это не списание. Если подпишете — останется {run.money(left - drafts_total)}.",
                                "be": f"Чарнавікі на подпіс ({run.money(drafts_total)}) не ўлічаны. Калі падпішаце — застанецца {run.money(left - drafts_total)}.",
                                "en": f"Drafts to sign ({run.money(drafts_total)}) aren't counted until you sign them. If you do, {run.money(left - drafts_total)} will remain."}[run.locale])
        if incoming_hist:
            total_in = sum((money(s["amount"]) for s in incoming_hist), Decimal("0"))
            gaps.append({"ru": f"Поступления в прогноз не включены: в выписке только {len(incoming_hist)} поступлений за прошлый и текущий месяц ({run.money(total_in)}) — этого мало, чтобы утверждать, что они повторятся.",
                         "be": f"Паступленні не ўключаны: у выпісцы толькі {len(incoming_hist)} за мінулы і бягучы месяц — гэтага мала.",
                         "en": f"Income isn't included: the statement has only {len(incoming_hist)} incoming payments over the last two months ({run.money(total_in)}) — too little to assume they repeat."}[run.locale])
        else:
            gaps.append({"ru": "Данных о поступлениях нет — прогноз только по списаниям.", "be": "Даных пра паступленні няма.",
                         "en": "No income data — the forecast covers debits only."}[run.locale])
        if not rules:
            gaps.append({"ru": "Регулярных платежей и запланированных списаний в банке нет — если они есть вне банка, прогноз их не видит.",
                         "be": "Рэгулярных плацяжоў у банку няма — калі яны ёсць па-за банкам, прагноз іх не бачыць.",
                         "en": "No recurring or scheduled debits at the bank — anything outside the bank isn't visible."}[run.locale])
        formula = f"{run.money(available)} − {run.money(known)} = {run.money(left)}"
        if left >= 0:
            text = run.t("fc.enough", end=fmt_date(end, run.locale), left=run.money(left), balance=run.money(available),
                         debits=run.money(known))
        else:
            text = run.t("fc.short", debits=run.money(known), balance=run.money(available), gap=run.money(-left),
                         day=fmt_date(gap_day, run.locale) if gap_day else "—")
        per_account = []
        for b in balances:
            acc_debits = sum((money(x["amount"]) for x in debits if _rule_account(rules, x) == b["accountNumber"]), Decimal("0"))
            per_account.append({"account": b["accountNumber"], "available": b["balance"], "debits": to_str(acc_debits),
                                "left": to_str(money(b["balance"]) - acc_debits)})
            if money(b["balance"]) - acc_debits < 0 <= left:
                assumptions.append({"ru": f"На счёте …{b['accountNumber'][-4:]} своих средств не хватит — нужен перевод между счетами.",
                                    "be": f"На рахунку …{b['accountNumber'][-4:]} сваіх сродкаў не хопіць.",
                                    "en": f"Account …{b['accountNumber'][-4:]} can't cover its own debits — a transfer between accounts is needed."}[run.locale])
        run.exp.summary = text
        run.exp.formula = formula
        run.exp.assumptions += assumptions
        run.exp.gaps += gaps
        run.exp.decision = {"ru": "Считаю только по фактам из банка: доступный остаток минус известные будущие списания до конца месяца.",
                            "be": "Лічу толькі па фактах з банка: даступная рэшта мінус вядомыя будучыя спісанні.",
                            "en": "I count only bank facts: available balance minus known upcoming debits until month end."}[run.locale]
        yield run.ev("forecast_card", mode="month", period={"from": today.isoformat(), "to": end.isoformat()},
                     balance=to_str(available), reserved=to_str(reserved), debits=debits, known=to_str(known),
                     left=to_str(left), shortfall=to_str(-left) if left < 0 else None, gap_day=gap_day, drafts_total=to_str(drafts_total), formula=formula,
                     assumptions=assumptions, gaps=gaps, per_account=per_account,
                     facts=[f["text"] for f in run.exp.facts])
        yield run.say(text + " " + run.t("fc.assumption"), actions=[{"id": "action:why", "label": run.t("opt.why")}])
        run.conv["state"] = "done"

    def forecast14(self, run: Run, client: dict, balances: list[dict]) -> Iterator[dict]:
        today = self.today
        start = today - timedelta(days=6)
        lines = []
        for iban in client["accounts"]:
            lines += (yield from run.api("GET statement", run.bank.statement, iban, start.isoformat(), today.isoformat()))
        net = sum(((money(s["amount"]) if s["direction"] == "in" else -money(s["amount"])) for s in lines), Decimal("0"))
        flow = money(net / 7)
        available = sum((money(b["balance"]) for b in balances), Decimal("0"))
        end_balance = available + flow * 14
        days = len({s["date"] for s in lines})
        gap_day = None
        if flow < 0:
            for i in range(1, 15):
                if available + flow * i < 0:
                    gap_day = (today + timedelta(days=i)).isoformat()
                    break
        text = run.t("fc14.result", flow=run.money(flow), end_balance=run.money(end_balance))
        gaps = [run.t("fc14.thin", days=days)] if days < 4 else []
        formula = f"{run.money(available)} + ({run.money(flow)} × 14) = {run.money(end_balance)}"
        run.exp.summary, run.exp.formula = text, formula
        run.exp.gaps += gaps
        run.exp.assumptions.append({"ru": "Допущение: следующие 14 дней похожи на последние 7 (средний чистый поток).",
                                    "be": "Дапушчэнне: наступныя 14 дзён падобныя на апошнія 7.",
                                    "en": "Assumption: the next 14 days look like the last 7 (average net flow)."}[run.locale])
        yield run.ev("forecast_card", mode="14d", balance=to_str(available), flow=to_str(flow), left=to_str(end_balance),
                     gap_day=gap_day, formula=formula, assumptions=run.exp.assumptions, gaps=gaps, days_with_data=days)
        yield run.say(text + (" " + gaps[0] if gaps else ""), actions=[{"id": "action:why", "label": run.t("opt.why")}])

    # --- «Где мои деньги?» --------------------------------------------------------------
    def where_money(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.status"))
        cps = yield from self.load_counterparties(run)
        cp, _ = self.resolve_cp(run, cps, slots)
        filters = {"limit": 100}
        if cp:
            filters["counterpartyId"] = cp["counterparty_id"]
        docs = yield from run.api("GET documents", run.bank.documents, **filters)
        call = run.bank.last
        today = self.today
        relevant = []
        for d in docs:
            sid = d["status"]["id"]
            when = _ru_date(attrs(d).get("COMMON_COLUMNS_DOC_DATE")) or today
            if sid in (17020, 17015) or sid in (17060, 17070) and (today - when).days <= 14 or sid in (17000, 17010):
                relevant.append(d)
        cards, lines = [], []
        for d in relevant:
            v = self.doc_view(run, d, call)
            sid = v["status_id"]
            if sid == 17020:
                why = v["status_note"] or ""
                where = "reserved"
                line = run.t("wm.reserved", number=v["number"], name=v["counterparty"], amount=run.money(v["amount"]),
                             why=why.split(".")[0] if why else run.status_name(sid))
            elif sid in (17060, 17070):
                where = "returned" if sid == 17060 else "not_sent"
                line = run.t("wm.returned", number=v["number"], name=v["counterparty"], amount=run.money(v["amount"]),
                             why=v["status_note"] or "")
            else:
                where = "not_sent"
                line = run.t("wm.draft", number=v["number"], name=v["counterparty"], amount=run.money(v["amount"]))
            lines.append(line)
            run.fact(line, call, doc_id=d["id"])
            cards.append({**v, "money_location": where, "timeline": _timeline(v, run.locale),
                          "actions": _status_actions(v, run.locale)})
        if not cards:
            executed = [d for d in docs if d["status"]["id"] == 17041]
            last = self.doc_view(run, executed[0], call) if executed else None
            text = run.t("wm.none", last=f"{last['date']}, {run.money(last['amount'])} → {last['counterparty']}" if last else "—")
            run.exp.summary = text
            yield run.say(text + " " + run.t("wm.executed_note"))
            return
        head = run.t("wm.calm")
        run.exp.summary = head + " " + " ".join(lines)
        run.exp.decision = {"ru": "Проверил все документы со статусами «в работе», «отклонён», «отозван» и «черновик» за 14 дней и сопоставил статус с тем, где находятся деньги.",
                            "be": "Праверыў усе дакументы ў працы, адхіленыя, адкліканыя і чарнавікі за 14 дзён.",
                            "en": "I checked all in-progress, rejected, withdrawn and draft documents for 14 days and mapped each status to where the money is."}[run.locale]
        run.exp.assumptions.append(run.t("wm.executed_note"))
        yield run.ev("status_card", items=cards)
        yield run.say(head + "\n" + "\n".join("• " + x for x in lines) + "\n" + run.t("wm.executed_note"),
                      actions=[{"id": "action:why", "label": run.t("opt.why")}])
        run.conv["state"] = "done"

    # --- остальное ----------------------------------------------------------------------
    def balance(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.balance"))
        client, balances = yield from self.accounts(run)
        if not balances:
            text = run.t("bal.no_accounts")
            run.exp.gaps.append(text)
            yield run.say(text)
            return
        total = sum((money(b["balance"]) for b in balances), Decimal("0"))
        reserved = sum((money(b["reserved"]) for b in balances), Decimal("0"))
        text = run.t("bal.result", total=run.money(total), n=len(balances)) + (run.t("bal.reserved", reserved=run.money(reserved)) if reserved else "")
        run.exp.summary = text
        run.exp.formula = " + ".join(run.money(b["balance"]) for b in balances) + f" = {run.money(total)}"
        yield run.ev("list_card", kind="balances", items=[{"account": b["accountNumber"], "balance": b["balance"],
                                                            "ledger": b["ledgerBalance"], "reserved": b["reserved"],
                                                            "currency": b["currency"]["alphaCode"]} for b in balances])
        yield run.say(text)

    def incoming(self, run: Run, slots: dict) -> Iterator[dict]:
        yield run.ev("plan", steps=steps(run.locale, "plan.incoming"))
        client = yield from run.api("GET client", run.bank.client, summary=lambda r: f"{len(r['accounts'])}")
        period = slots.get("period") or {"from": self.today.replace(day=1).isoformat() if self.today.day > 7 else
                                         (self.today.replace(day=1) - timedelta(days=1)).replace(day=1).isoformat(),
                                         "to": self.today.isoformat()}
        lines = []
        for iban in client["accounts"]:
            lines += (yield from run.api("GET statement", run.bank.statement, iban, period["from"], period["to"]))
        inc = [s for s in lines if s["direction"] == "in"]
        ptxt = period_text(period, run.locale)
        if not inc:
            text = run.t("inc.empty", period=ptxt)
            run.exp.gaps.append(text)
            run.exp.summary = text
            yield run.say(text)
            return
        by = {}
        for s in inc:
            by[s["counterparty"]] = by.get(s["counterparty"], Decimal("0")) + money(s["amount"])
        top = max(by.items(), key=lambda x: x[1])
        total = sum(by.values(), Decimal("0"))
        text = run.t("inc.result", period=ptxt, total=run.money(total), n=len(by), top=top[0], top_amount=run.money(top[1]))
        run.exp.summary = text
        run.exp.formula = " + ".join(run.money(v) for v in by.values()) + f" = {run.money(total)}"
        if any(s["origin"] == "team" for s in inc):
            run.exp.assumptions.append({"ru": "Поступления — данные команды (в выдаче организаторов поступлений нет).",
                                        "be": "Паступленні — даныя каманды.", "en": "Incoming lines are team data (the organizer set has none)."}[run.locale])
        yield run.ev("list_card", kind="incoming", items=[{"name": k, "amount": to_str(v)} for k, v in
                                                           sorted(by.items(), key=lambda x: -x[1])],
                     chart={"title": text, "values": {k: to_str(v) for k, v in by.items()}})
        yield run.say(text)

    def to_sign(self, run: Run, slots: dict) -> Iterator[dict]:
        docs = yield from run.api("GET documents", run.bank.documents, statusId=17010, limit=50)
        call = run.bank.last
        if not docs:
            run.exp.summary = run.t("sign.none")
            yield run.say(run.t("sign.none"))
            return
        views = [self.doc_view(run, d, call) for d in docs]
        items = ", ".join(f"№{v['number']} {v['counterparty']} {run.money(v['amount'])}" for v in views)
        text = run.t("sign.list", n=len(views), items=items)
        run.exp.summary = text
        for v in views:
            run.fact(f"№{v['number']}: {v['counterparty']} {run.money(v['amount'])}", call, doc_id=v["id"])
        yield run.ev("list_card", kind="to_sign", items=views)
        yield run.say(text)

    def rule(self, run: Run, slots: dict) -> Iterator[dict]:
        cps = yield from self.load_counterparties(run)
        cp, hits = self.resolve_cp(run, cps, slots)
        if not cp:
            yield from run.clarify(run.t("clarify.recipient_pay"), self.cp_options(hits or cps), "recipient", slots, "rule",
                                   run.t("clarify.why_recipient", n=len(cps)))
        amount = slots.get("amount")
        if amount and (amount.get("negative") or amount.get("currency") != "BYN"):
            yield from self.bad_amount(run, amount, slots, "rule", cp)
        if not amount:
            yield from run.clarify(run.t("clarify.amount", name=cp["name"]), [], "amount",
                                   {**slots, "counterparty_id": cp["counterparty_id"]}, "rule", run.t("clarify.why_amount"))
        start = (slots.get("period") or {}).get("from")
        start_d = date.fromisoformat(start) if start else self.today + timedelta(days=1)
        if start_d < self.today:
            start_d = self.today
        interval = "weekly" if re.search(r"недел|тыдз|week", norm(run.message)) else "monthly"
        purpose = slots.get("purpose") or _purpose_from_text(run.message, cp) or run.t("pay.purpose_default")
        if validate_iban(cp["account"]):
            text = run.t("err.INVALID_IBAN", name=cp["name"], iban=format_iban(cp["account"]))
            run.exp.error = {"code": "INVALID_IBAN", "text": text}
            yield run.ev("error", code="INVALID_IBAN", reason=text, options=[])
            return
        rule = yield from run.api("POST rule", run.bank.create_rule, {
            "counterpartyId": cp["counterparty_id"], "amount": amount["value"], "purpose": purpose,
            "interval": interval, "startDate": start_d.isoformat()}, summary=lambda r: f"{r['id']} · {r['state']}")
        text = run.t("rule.ready", amount=run.money(amount["value"]), name=cp["name"], interval=run.t(interval),
                     date=fmt_date(start_d, run.locale))
        run.exp.summary = text
        run.exp.decision = text
        yield run.ev("rule_card", rule={**rule, "counterparty": cp["name"]})
        yield run.say(text)

    def data_quality(self, run: Run, slots: dict) -> Iterator[dict]:
        import json as _json
        from pathlib import Path
        path = Path(__file__).resolve().parents[3] / "contracts" / "organizer" / "fixed" / "quality.json"
        issues = _json.loads(path.read_text(encoding="utf-8"))["issues"] if path.exists() else []
        counts = {s: sum(1 for i in issues if i["severity"] == s) for s in ("fixed", "demo", "gap")}
        text = run.t("dq.result", fixed=counts["fixed"], gaps=counts["gap"], demo=counts["demo"])
        run.exp.summary = text
        yield run.ev("list_card", kind="quality", items=issues[:40])
        yield run.say(text)

    # --- M07: «Почему?» -----------------------------------------------------------------
    def why(self, run: Run) -> Iterator[dict]:
        exp = self.store.last_explanation(run.conv["id"])
        if not exp:
            yield run.say(run.t("why.none"))
            return
        lines = [run.t("why.head")]
        labels = {"ru": ("Что я получил из банка", "Шаги", "Расчёт", "Вывод", "Допущения", "Чего не хватает", "Почему я уточнял",
                         "Что пошло не так", "Что дальше"),
                  "be": ("Што я атрымаў з банка", "Крокі", "Разлік", "Выснова", "Дапушчэнні", "Чаго не хапае", "Чаму я ўдакладняў",
                         "Што пайшло не так", "Што далей"),
                  "en": ("What I got from the bank", "Steps", "Calculation", "Conclusion", "Assumptions", "What's missing",
                         "Why I asked", "What went wrong", "Next")}[run.locale]
        if exp.get("facts"):
            lines.append(f"{labels[0]}:\n" + "\n".join(f"• {f['text']}" + (f" [{f['ref']}]" if f.get("ref") else "")
                                                       for f in exp["facts"][:10]))
        api_steps = [s for s in exp.get("steps", []) if s["kind"] in ("api", "guard", "llm")]
        if api_steps:
            lines.append(f"{labels[1]}: " + " → ".join(s["title"] for s in api_steps))
        if exp.get("formula"):
            lines.append(f"{labels[2]}: {exp['formula']}")
        if exp.get("decision") or exp.get("summary"):
            lines.append(f"{labels[3]}: {exp.get('decision') or exp.get('summary')}")
        if exp.get("assumptions"):
            lines.append(f"{labels[4]}:\n" + "\n".join(f"• {a}" for a in exp["assumptions"]))
        if exp.get("gaps"):
            lines.append(f"{labels[5]}:\n" + "\n".join(f"• {g}" for g in exp["gaps"]))
        if exp.get("clarify_reason"):
            lines.append(f"{labels[6]}: {exp['clarify_reason']}")
        if exp.get("error"):
            lines.append(f"{labels[7]}: {exp['error'].get('text')}")
        if exp.get("next"):
            lines.append(f"{labels[8]}: " + "; ".join(exp["next"]))
        yield run.ev("explanation", about_run=exp["run_id"], intent=exp["intent"], facts=exp.get("facts", []),
                     steps=api_steps, formula=exp.get("formula"), assumptions=exp.get("assumptions", []),
                     gaps=exp.get("gaps", []), decision=exp.get("decision") or exp.get("summary"),
                     clarify_reason=exp.get("clarify_reason"), error=exp.get("error"), next=exp.get("next", []))
        yield run.say("\n\n".join(lines))

    # --- M06: сбои банка ------------------------------------------------------------------
    def bank_failure(self, run: Run, exc: BankV1Error) -> Iterator[dict]:
        what = getattr(exc, "what", "read")
        changed = getattr(exc, "changed", "nothing")
        if exc.unavailable:
            if changed.startswith("draft:"):
                ch_text = run.t("err.changed_draft", number=changed.split(":")[1])
            else:
                ch_text = run.t("err.changed_nothing")
            text = run.t("err.BANK_UNAVAILABLE", code=f"HTTP {exc.status}", what=run.t(f"what.{what}"), changed=ch_text)
            code = "BANK_UNAVAILABLE"
            run.conv.setdefault("context", {})["retry"] = {"intent": run.intent.name if run.intent and run.intent.name not in ("choice", "continue") else run.conv.get("context", {}).get("last_intent", "help"),
                                                           "slots": _clean_slots(run.intent.slots if run.intent else {})}
            options = [{"id": "action:retry", "label": run.t("opt.retry")}]
        else:
            text = run.t("err.generic", message=exc.message)
            code = exc.code
            options = []
        run.exp.error = {"code": code, "http": exc.status, "text": text, "what": what, "changed": changed}
        run.exp.summary = text
        run.exp.next.append(run.t("opt.retry"))
        self.store.log("error", "bank_error", run_id=run.id, conv_id=run.conv["id"], client_id=run.session["client_id"],
                       status=exc.status, result=exc.code, data={"what": what, "changed": changed})
        run.conv["state"] = "failed"
        yield run.ev("error", code=code, http_status=exc.status, reason=text, options=[o["label"] for o in options], choices=options)

    # --- подтверждение кнопкой (вызывается из API, не из чата) -----------------------------
    def confirm(self, session: dict, conv: dict, doc_id: int, version: int, doc_hash: str, locale: str) -> dict:
        rec = self.store.confirmation(doc_id, version)
        bank = BankV1(self.http, session["client_id"], session["id"])
        run = Run(self, session, conv, locale, "")
        if not rec or rec["session_id"] != session["id"] or rec["client_id"] != session["client_id"]:
            return {"ok": False, "status": 403, "code": "FORBIDDEN", "message": "Черновик не принадлежит этой сессии"}
        if rec["doc_hash"] != doc_hash:
            return {"ok": False, "status": 409, "code": "STALE_DRAFT", "message": "Карточка устарела: документ изменился. Подготовьте платёж заново."}
        if rec["state"] != "awaiting":
            return {"ok": False, "status": 409, "code": "ALREADY_" + rec["state"].upper(),
                    "message": {"submitting": "Подтверждение уже обрабатывается", "accepted": "Платёж уже принят банком",
                                "cancelled": "Платёж отменён", "expired": "Время подтверждения истекло"}.get(rec["state"], rec["state"])}
        if datetime.fromisoformat(rec["expires"]) <= datetime.now(datetime.fromisoformat(rec["expires"]).tzinfo):
            self.store.force_confirmation_state(doc_id, version, "expired")
            self._revoke_quiet(bank, doc_id)
            self._card_update(run, conv, doc_id, "expired", run.t("pay.expired"))
            return {"ok": False, "status": 410, "code": "CONFIRMATION_EXPIRED", "message": run.t("pay.expired")}
        if not self.store.set_confirmation_state(doc_id, version, "submitting"):
            return {"ok": False, "status": 409, "code": "ALREADY_SUBMITTING", "message": "Подтверждение уже обрабатывается"}
        self.store.log("confirmation", "user_confirmed", run_id=rec["run_id"], conv_id=conv["id"], session=session["id"],
                       client_id=session["client_id"], result="submitting",
                       data={"document": doc_id, "version": version, "hash": doc_hash[:16], "channel": "button"})
        try:
            doc = bank.sign(doc_id, rec["code"], idem=f"sign:{doc_id}:{version}")
        except BankV1Error as exc:
            call = bank.last
            self.store.log("tool_call", "POST sign", run_id=rec["run_id"], conv_id=conv["id"], client_id=session["client_id"],
                           request_id=call.request_id if call else None, endpoint=call.ref if call else None,
                           status=exc.status, result=exc.code)
            if exc.unavailable:
                # ответ потерян — сверяемся по ID документа
                try:
                    doc = bank.document(doc_id)
                except BankV1Error:
                    self.store.force_confirmation_state(doc_id, version, "unverified")
                    text = {"ru": "Банк не подтвердил итог операции. Откройте документ и сверьте статус перед следующим действием.",
                            "be": "Вынік невядомы. Праверце стан дакумента ў банку.",
                            "en": "Outcome unknown. Check the document status before taking further action."}[locale]
                    self._card_update(run, conv, doc_id, "unverified", text)
                    return {"ok": False, "status": 503, "code": "OUTCOME_UNKNOWN", "message": text}
                sid = doc["status"]["id"]
                if sid in (17020, 17041):
                    return self._accepted(run, conv, session, doc, rec, reconciled=True)
                self.store.force_confirmation_state(doc_id, version, "awaiting")
                text = run.t("err.reconciled", number=attrs(doc).get("COMMON_COLUMNS_DOC_NUMBER"), status=run.status_name(sid))
                return {"ok": False, "status": 503, "code": "BANK_UNAVAILABLE", "message": text + " " + run.t("err.changed_nothing"),
                        "retry": True}
            state = "expired" if exc.code == "CONFIRMATION_EXPIRED" else "rejected"
            self.store.force_confirmation_state(doc_id, version, state)
            if exc.code == "INSUFFICIENT_FUNDS":
                msg = run.t("err.INSUFFICIENT_FUNDS", need=run.money(exc.body.get("required", "0")),
                            available=run.money(exc.body.get("available", "0")), gap=run.money(exc.body.get("shortfall", "0")))
            elif exc.code == "CONFIRMATION_EXPIRED":
                msg = run.t("pay.expired")
            else:
                msg = run.t("err.generic", message=exc.message)
            self._card_update(run, conv, doc_id, state, msg)
            return {"ok": False, "status": exc.status, "code": exc.code, "message": msg}
        return self._accepted(run, conv, session, doc, rec)

    def _accepted(self, run: Run, conv: dict, session: dict, doc: dict, rec: dict, reconciled: bool = False) -> dict:
        self.store.force_confirmation_state(rec["doc_id"], rec["version"], "accepted")
        a = attrs(doc)
        text = run.t("pay.accepted", number=a.get("COMMON_COLUMNS_DOC_NUMBER"), amount=run.money(a["COMMON_COLUMNS_AMOUNT"]))
        if reconciled:
            text = run.t("err.reconciled", number=a.get("COMMON_COLUMNS_DOC_NUMBER"), status=run.status_name(doc["status"]["id"])) + " " + text
        self.store.log("confirmation", "bank_accepted", run_id=rec["run_id"], conv_id=conv["id"], session=session["id"],
                       client_id=session["client_id"], result=doc["status"]["name"],
                       data={"document": rec["doc_id"], "version": rec["version"], "status": doc["status"]["id"],
                             "received": a.get("COMMON_COLUMNS_DATE_RECEIVED"), "reconciled": reconciled})
        conv["pending"] = None
        conv["state"] = "submitted"
        conv.setdefault("context", {}).update(last_doc_id=doc["id"], last_accepted_doc_id=doc["id"])
        view = self.doc_view(run, doc)
        frequent = self.store.record_payment_usage(session["client_id"], doc["id"], payment_fingerprint(doc))
        self.store.start_run(run.id, conv["id"], "confirmation", "bank", None, PROMPT_VERSION)
        run.exp.summary = run.exp.decision = text
        run.exp.facts.append({"text": f"№{view['number']} · {view['counterparty']} · {run.money(view['amount'])} · {view['status']}", "doc_id": rec["doc_id"]})
        run.exp.steps.append({"kind":"guard", "title": {"ru":"Пользователь подтвердил платёж", "be":"Карыстальнік пацвердзіў плацёж", "en":"User confirmed payment"}[run.locale]})
        self.store.finish_run(run.id, "done", run.exp.to_json(), 0)
        self._card_update(run, conv, rec["doc_id"], "accepted", text, document=view)
        run.ev("template_offer", document_id=doc["id"], frequent=frequent)
        self.store.save_conversation(conv)
        return {"ok": True, "status": 200, "document": view, "message": text}

    def _card_update(self, run: Run, conv: dict, doc_id: int, status: str, text: str, **extra) -> None:
        if status != "accepted":
            self.store.start_run(run.id, conv["id"], "confirmation", "bank", None, PROMPT_VERSION)
            run.exp.summary = run.exp.decision = text
            run.exp.facts.append({"text": f"№{doc_id} · {status}", "doc_id": doc_id})
            self.store.finish_run(run.id, "done", run.exp.to_json(), 0)
        run.ev("confirm_update", document_id=doc_id, status=status, **extra)
        run.ev("message", text=text)
        conv["state"] = {"accepted": "submitted", "expired": "expired", "rejected": "rejected"}.get(status, conv.get("state"))
        self.store.save_conversation(conv)

    def cancel(self, session: dict, conv: dict, doc_id: int, version: int, locale: str) -> dict:
        rec = self.store.confirmation(doc_id, version)
        if not rec or rec["session_id"] != session["id"] or rec["conv_id"] != conv["id"]:
            return {"ok": False, "status": 403, "code": "FORBIDDEN", "message": "Черновик не принадлежит этой сессии"}
        if not self.store.set_confirmation_state(doc_id, version, "cancelled"):
            return {"ok": False, "status": 409, "code": "ALREADY_" + rec["state"].upper(), "message": rec["state"]}
        bank = BankV1(self.http, session["client_id"], session["id"])
        self._revoke_quiet(bank, doc_id)
        run = Run(self, session, conv, locale, "")
        self.store.log("confirmation", "user_declined", run_id=rec["run_id"], conv_id=conv["id"], session=session["id"],
                       client_id=session["client_id"], result="cancelled",
                       data={"document": doc_id, "version": version, "channel": "button"})
        number = str(doc_id)
        try:
            number = attrs(bank.document(doc_id)).get("COMMON_COLUMNS_DOC_NUMBER") or number
        except BankV1Error:
            pass
        conv["pending"] = None
        self._card_update(run, conv, doc_id, "cancelled", run.t("pay.cancelled", number=number))
        conv["state"] = "cancelled"
        self.store.save_conversation(conv)
        return {"ok": True, "status": 200, "message": run.t("pay.cancelled", number=number)}

    def expire_sweep(self, session: dict, conv: dict, locale: str) -> None:
        """Молчание: просроченные карточки закрываются, черновик отзывается — платёж не уходит."""
        for rec in self.store.pending_confirmations(session["id"], conv["id"]):
            exp = datetime.fromisoformat(rec["expires"])
            if exp <= datetime.now(exp.tzinfo) and self.store.set_confirmation_state(rec["doc_id"], rec["version"], "expired"):
                self._revoke_quiet(BankV1(self.http, session["client_id"], session["id"]), rec["doc_id"])
                self.store.log("confirmation", "expired_no_answer", run_id=rec["run_id"], conv_id=conv["id"],
                               client_id=session["client_id"], result="expired", data={"document": rec["doc_id"]})
                run = Run(self, session, conv, locale, "")
                conv["pending"] = None
                self._card_update(run, conv, rec["doc_id"], "expired", run.t("pay.expired"))

    @staticmethod
    def _revoke_quiet(bank: BankV1, doc_id: int) -> None:
        try:
            bank.revoke(doc_id)
        except BankV1Error:
            pass


# --- вспомогательное --------------------------------------------------------------------
_TRANSLIT = str.maketrans({"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh", "з": "z", "и": "i",
                           "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s",
                           "т": "t", "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
                           "ы": "y", "э": "e", "ю": "yu", "я": "ya", "ь": "", "ъ": ""})
_EN_NAMES = {"alfa": "альфа", "alpha": "альфа", "beta": "бета", "gamma": "гамма", "delta": "дельта", "epsilon": "эпсилон",
             "zeta": "дзета", "theta": "тета", "kappa": "каппа", "omicron": "омикрон", "sigma": "сигма", "omega": "омега",
             "ultra": "ультра", "phobos": "фобос", "deimos": "деймос", "astra": "астра"}


def _translit(text: str) -> str:
    return text.translate(_TRANSLIT)


def _ru_date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return datetime.strptime(text[:10], "%d.%m.%Y").date()
    except ValueError:
        return None


def _purpose_from_text(message: str, cp: dict) -> str | None:
    m = re.search(r"(?:за|по|назначени\w*|purpose|for)\s+(.{4,120})$", message.strip(), re.I)
    if not m:
        return None
    text = re.sub(r"\d[\d  ]*(?:[.,]\d{1,2})?\s*(byn|руб\w*|р\.?)?", "", m.group(1), flags=re.I).strip(" ,.")
    return text[:1].upper() + text[1:] if len(text) >= 4 else None


def _rule_account(rules: list[dict], debit: dict) -> str | None:
    for r in rules:
        if r["id"] == debit.get("id"):
            return r["account"]
    return None


def payment_fields(cp: dict, account: str, amount: str, purpose: str) -> list[dict]:
    """Атрибуты PAYDOCBY для PATCH: реквизиты получателя только из справочника банка."""
    return [{"enumName": k, "value": v} for k, v in {
        "COMMON_COLUMNS_CUSTOMER_ACCOUNT": account, "COMMON_COLUMNS_AMOUNT": amount, "PAYMENT_PURPOSE": purpose,
        "COMMON_COLUMNS_CONTRAGENT": cp["name"], "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": cp["unp"],
        "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": cp["account"], "CONTRAGENT_BANK_NAME": cp["bank"],
        "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": cp["bic"]}.items()]


def _timeline(v: dict, locale: str) -> list[dict]:
    names = {"ru": ["Черновик", "Подписан", "Принят банком", "Проверки и АБС", "Исполнен"],
             "be": ["Чарнавік", "Падпісаны", "Прыняты банкам", "Праверкі і АБС", "Выкананы"],
             "en": ["Draft", "Signed", "Accepted", "Checks & core", "Executed"]}[locale]
    sid = v["status_id"]
    reached = {17000: 1, 17010: 1, 17020: 3 if v.get("stage") == "antifraud" else 3, 17041: 5, 17060: 4, 17070: 1}.get(sid, 1)
    out = []
    for i, n in enumerate(names, 1):
        state = "done" if i < reached else ("current" if i == reached else "todo")
        if sid == 17060 and i == reached:
            state = "failed"
        out.append({"label": n, "state": state})
    return out


def _status_actions(v: dict, locale: str) -> list[dict]:
    L = {"ru": ("Отозвать", "Подписать", "Повторить платёж"), "be": ("Адклікаць", "Падпісаць", "Паўтарыць плацёж"),
         "en": ("Withdraw", "Sign", "Repeat payment")}[locale]
    sid = v["status_id"]
    if sid == 17020 and v.get("stage") in ("abs_queue", "antifraud"):
        return [{"kind": "revoke", "label": L[0], "document_id": v["id"]}]
    if sid in (17000, 17010):
        return [{"kind": "sign", "label": L[1], "document_id": v["id"]}]
    if sid == 17060:
        return [{"kind": "chat", "label": L[2], "choice": f"action:repeat={v['id']}"}]
    return []


def _verify_model_slots(model: Intent, scripted: Intent, message: str) -> Intent:
    """Числам и реквизитам от модели не доверяем: сумма должна реально быть в тексте пользователя."""
    # Deterministic matches also retain the exact sign, currency and period from the user's text.
    if scripted.name != "unknown":
        return scripted
    slots = dict(scripted.slots)
    amount = parse_amount(message, loose=True)
    if amount and model.slots.get("amount"):
        slots["amount"] = amount
    recipient = model.slots.get("recipient")
    if isinstance(recipient, str) and recipient.casefold() in message.casefold():
        slots["recipient_hint"] = _EN_NAMES.get(recipient.casefold(), recipient)
    purpose = model.slots.get("purpose")
    if isinstance(purpose, str) and purpose in message:
        slots["purpose"] = purpose
    return Intent(model.name, model.confidence, slots, model.lang or scripted.lang, ["model"] + model.matched)


def payment_fingerprint(doc: dict) -> str:
    fields = attrs(doc)
    keys = ("COMMON_COLUMNS_CUSTOMER_ACCOUNT", "COMMON_COLUMNS_CONTRAGENT_ACCOUNT",
            "COMMON_COLUMNS_AMOUNT", "PAYMENT_PURPOSE")
    values = [str(fields.get(k) or "").strip() for k in keys]
    values[2] = to_str(values[2])
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()

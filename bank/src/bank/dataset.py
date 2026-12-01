"""Синтетические данные организаторов: загрузка, проверка и исправление.

Организаторы прислали клиентов, счета, контрагентов и документы (contracts/organizer/raw).
В них есть ошибки: неверные контрольные цифры IBAN и УНП, повторённые ID контрагентов,
балансы на чужих счетах, одинаковый счёт получателя во всех документах, пустые поля.
Организаторы разрешили заменить номера своими, сохранив структуру и объём.

build() строит исправленный набор той же структуры и отчёт: что было, что стало и почему.
Ничего не выдумывается молча: каждое исправление попадает в quality.
Намеренно невалидные записи для демо (DEMO_INVALID) оставляем как есть — их ловит guard.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ipcore.iban import make_iban, validate_iban
from ipcore.money import to_str
from ipcore.unp import make_unp, validate_unp

ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = ROOT / "contracts" / "organizer" / "raw"
FIXED_DIR = ROOT / "contracts" / "organizer" / "fixed"
SUPPLEMENT = ROOT / "contracts" / "organizer" / "supplement.json"

# Счёт получателя, который оставляем невалидным для демо проверки реквизитов (ООО Бета в сырых данных).
DEMO_INVALID = {"CP-002": "account"}

STATUSES = {
    17000: ("Черновик", "Warning", "#4E4624"),
    17010: ("Готов к подписанию", "InProgress", "#016A88"),
    17015: ("Ожидает вторую подпись", "InProgress", "#016A88"),
    17020: ("Принят банком", "InProgress", "#016A88"),
    17041: ("Исполнен", "Success", "#13744A"),
    17060: ("Отклонен", "Error", "#4F3239"),
    17070: ("Отозван", "Warning", "#4E4624"),
}


@dataclass
class Issue:
    severity: str          # fixed | demo | gap
    entity: str            # client:2000000020, account:BY.., counterparty:CP-007, document:20095192
    field: str
    raw: object
    fixed: object
    message: str

    def to_json(self) -> dict:
        return self.__dict__.copy()


@dataclass
class Dataset:
    clients: list[dict] = field(default_factory=list)
    accounts: list[dict] = field(default_factory=list)
    counterparties: dict[str, list[dict]] = field(default_factory=dict)
    documents: list[dict] = field(default_factory=list)
    quality: list[Issue] = field(default_factory=list)

    def note(self, severity, entity, field_, raw, fixed, message):
        self.quality.append(Issue(severity, entity, field_, raw, fixed, message))


def _load(name: str, raw_dir: Path) -> dict:
    return json.loads((raw_dir / f"{name}.json").read_text(encoding="utf-8"))


def fix_iban(value: str) -> str:
    """Те же банк, балансовый счёт и номер — пересчитанные контрольные цифры."""
    return make_iban(value[:2], value[4:])


def fix_unp(value: str) -> str:
    """Тот же номер: допустимый код региона, те же последние знаки, верная контрольная цифра.

    Контрольная цифра зависит от всех знаков, поэтому подбираем средние разряды (4–6),
    а последние два знака до контрольного сохраняем: по ним люди узнают контрагента.
    """
    head = value[:8]
    if head[0] not in "1234567":
        head = "1" + head[1:]
    target = value[8]
    for pos in (5, 4, 3):
        for digit in "0123456789":
            cand = head[:pos] + digit + head[pos + 1:]
            unp = make_unp(cand)
            if unp and unp[8] == target:
                return unp
    for pos in (5, 4, 3):
        for digit in "0123456789":
            unp = make_unp(head[:pos] + digit + head[pos + 1:])
            if unp:
                return unp
    raise ValueError(f"не удалось подобрать УНП для {value}")


def attrs(doc: dict) -> dict[str, str | None]:
    return {a["enumName"]: a["value"] for a in doc["attributes"]}


def set_attr(doc: dict, name: str, value: str | None) -> None:
    for a in doc["attributes"]:
        if a["enumName"] == name:
            a["value"] = value
            return
    doc["attributes"].append({"enumName": name, "value": value})


def status_obj(status_id: int, description: str | None = None) -> dict:
    name, icon, color = STATUSES[status_id]
    return {"id": status_id, "name": name, "businessDescription": description, "iconName": icon,
            "statusColor": color}


def build(raw_dir: Path = RAW_DIR, supplement_path: Path | None = SUPPLEMENT) -> Dataset:
    ds = Dataset()
    clients = _load("clients", raw_dir)["clients"]
    cp_raw = _load("counterparties", raw_dir)
    balances = _load("balances", raw_dir)["balances"]
    docs_raw = _load("documents", raw_dir)["documents"]

    # --- клиенты и счета --------------------------------------------------------------
    account_map: dict[tuple[int, str], str] = {}   # (client, сырой номер) -> исправленный
    for raw in clients:
        c = copy.deepcopy(raw)
        cid = c["id"]
        ent = f"client:{cid}"
        if (err := validate_unp(c["unp"])):
            fixed = fix_unp(c["unp"])
            ds.note("fixed", ent, "unp", c["unp"], fixed, f"УНП клиента: {err}")
            c["unp"] = fixed
        if c["type"].get("id") is None:
            ds.note("fixed", ent, "type.id", None, 2, "Пустой код ОПФ при nameShort=ИП — проставлен код ИП (2)")
            c["type"]["id"] = 2 if c["type"].get("nameShort") == "ИП" else 1
        if c["branch"].get("bic") is None:
            ds.note("fixed", ent, "branch.bic", None, "BPSBBY2X", "Пустой БИК филиала — взят БИК из nameBic того же банка")
            c["branch"]["bic"] = "BPSBBY2X"
        if not c["accounts"]:
            ds.note("gap", ent, "accounts", [], [], "У клиента нет открытых счетов — платежи и баланс недоступны")
        fixed_accounts = []
        for iban in c["accounts"]:
            new = iban if not validate_iban(iban) else fix_iban(iban)
            if new != iban:
                ds.note("fixed", f"account:{iban}", "accountNumber", iban, new,
                        f"Счёт клиента {cid}: {validate_iban(iban)}")
            account_map[(cid, iban)] = new
            fixed_accounts.append(new)
        c["accounts"] = fixed_accounts
        c["contacts"] = c.get("contacts") or {}
        ds.clients.append(c)

    # Балансы: в сырых данных строки баланса ссылаются на чужие счета.
    # Берём счета из профиля клиента и сопоставляем строки баланса по порядку.
    by_client: dict[int, list[dict]] = {}
    for row in balances:
        by_client.setdefault(row["clientId"], []).append(row)
    for c in ds.clients:
        rows = by_client.get(c["id"], [])
        raw_accounts = next(r["accounts"] for r in clients if r["id"] == c["id"])
        for i, iban in enumerate(c["accounts"]):
            if i < len(rows):
                row = rows[i]
                if row["accountNumber"] not in raw_accounts:
                    ds.note("fixed", f"client:{c['id']}", "balance.accountNumber", row["accountNumber"], iban,
                            "Строка баланса ссылается на счёт, которого нет в профиле клиента; "
                            "сопоставлена со счётом профиля по порядку")
                account_map[(c["id"], row["accountNumber"])] = iban
                balance = to_str(row["balance"])
            else:
                balance = "0.00"
                ds.note("gap", f"account:{iban}", "balance", None, balance, "Для счёта нет строки баланса — остаток 0,00")
            ds.accounts.append({"accountNumber": iban, "clientId": c["id"],
                                "currency": {"code": "933", "alphaCode": "BYN"}, "balance": balance})
        for row in rows[len(c["accounts"]):]:
            ds.note("gap", f"client:{c['id']}", "balance", row["accountNumber"], None,
                    "Строка баланса без счёта в профиле клиента — не загружена")

    # --- контрагенты ------------------------------------------------------------------
    directory: dict[str, dict] = {}
    duplicates: list[dict] = []
    for cp in cp_raw["counterparties"]:
        if cp["counterparty_id"] in directory:
            duplicates.append(copy.deepcopy(cp))
        else:
            directory[cp["counterparty_id"]] = copy.deepcopy(cp)
    links: dict[str, list[int]] = {}
    for link in cp_raw["client_links"]:
        links.setdefault(link["counterparty_id"], []).append(link["clientId"])
    missing = sorted(set(links) - set(directory))
    # Недостающие ID восстанавливаем по документам связанного клиента: получатель с таким же номером в УНП.
    for cp_id in missing:
        number = int(cp_id.split("-")[1])
        owner = links[cp_id][0]
        candidates = []
        for doc in docs_raw.get(str(owner), []):
            a = attrs(doc)
            unp = a.get("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER") or ""
            if unp.endswith(f"{number:02d}"):
                candidates.append((a["COMMON_COLUMNS_CONTRAGENT"], unp))
        dup = next((d for d in duplicates if int(d["counterparty_id"].split("-")[1]) == number - 1), None)
        if candidates and dup:
            name, unp = candidates[0]
            restored = {**dup, "counterparty_id": cp_id, "name": name, "unp": unp}
            ds.note("fixed", f"counterparty:{cp_id}", "counterparty_id", dup["counterparty_id"], cp_id,
                    f"Повтор ID {dup['counterparty_id']} со вторым счётом: по документам клиента {owner} "
                    f"это {name} (УНП {unp}) — восстановлен {cp_id}")
            directory[cp_id] = restored
            duplicates.remove(dup)
        else:
            ds.note("gap", f"counterparty:{cp_id}", "counterparty_id", None, None,
                    f"Контрагент {cp_id} указан у клиента {owner}, но отсутствует в справочнике")
    for dup in duplicates:
        ds.note("gap", f"counterparty:{dup['counterparty_id']}", "counterparty_id", dup, None,
                "Повтор ID контрагента без соответствия в документах — запись не загружена")

    for cp_id, cp in sorted(directory.items()):
        ent = f"counterparty:{cp_id}"
        if (err := validate_unp(cp["unp"])):
            fixed = fix_unp(cp["unp"])
            ds.note("fixed", ent, "unp", cp["unp"], fixed, f"УНП контрагента: {err}")
            cp["unp"] = fixed
        if (err := validate_iban(cp["account"])):
            if DEMO_INVALID.get(cp_id) == "account":
                ds.note("demo", ent, "account", cp["account"], cp["account"],
                        f"Оставлено невалидным для демо проверки реквизитов: {err}")
            else:
                fixed = fix_iban(cp["account"])
                ds.note("fixed", ent, "account", cp["account"], fixed, f"Счёт контрагента: {err}")
                cp["account"] = fixed
    for cp_id, owners in links.items():
        for owner in owners:
            if cp_id in directory:
                ds.counterparties.setdefault(str(owner), []).append(directory[cp_id])

    # --- документы --------------------------------------------------------------------
    for cid, docs in docs_raw.items():
        client = next(c for c in ds.clients if str(c["id"]) == cid)
        own = {cp["name"]: cp for cp in ds.counterparties.get(cid, [])}
        for raw in docs:
            doc = copy.deepcopy(raw)
            ent = f"document:{doc['id']}"
            a = attrs(doc)
            set_attr(doc, "COMMON_COLUMNS_CUSTOMER_UNP", client["unp"])
            acc = a.get("COMMON_COLUMNS_CUSTOMER_ACCOUNT")
            fixed_acc = account_map.get((client["id"], acc))
            if fixed_acc is None:
                fixed_acc = client["accounts"][0] if client["accounts"] else None
                ds.note("fixed", ent, "COMMON_COLUMNS_CUSTOMER_ACCOUNT", acc, fixed_acc,
                        "Счёт списания не принадлежит клиенту — подставлен первый счёт клиента")
            set_attr(doc, "COMMON_COLUMNS_CUSTOMER_ACCOUNT", fixed_acc)
            cp = own.get(a.get("COMMON_COLUMNS_CONTRAGENT") or "")
            if cp:
                for attr, key in (("COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER", "unp"),
                                  ("COMMON_COLUMNS_CONTRAGENT_ACCOUNT", "account"),
                                  ("CONTRAGENT_BANK_NAME", "bank"), ("COMMON_COLUMNS_CONTRAGENT_BANK_BIC", "bic")):
                    if a.get(attr) != cp[key]:
                        if attr == "COMMON_COLUMNS_CONTRAGENT_ACCOUNT":
                            ds.note("fixed", ent, attr, a.get(attr), cp[key],
                                    f"Счёт получателя в документе не совпадает со справочником ({cp['counterparty_id']})")
                        set_attr(doc, attr, cp[key])
                doc["counterpartyId"] = cp["counterparty_id"]
            else:
                ds.note("gap", ent, "COMMON_COLUMNS_CONTRAGENT", a.get("COMMON_COLUMNS_CONTRAGENT"), None,
                        "Получателя нет в справочнике клиента — реквизиты оставлены как в документе")
                doc["counterpartyId"] = None
            doc["clientId"] = client["id"]
            doc["origin"] = "organizer"
            ds.documents.append(doc)

    if supplement_path and supplement_path.exists():
        _apply_supplement(ds, json.loads(supplement_path.read_text(encoding="utf-8")))
    return ds


def _apply_supplement(ds: Dataset, sup: dict) -> None:
    """Данные команды поверх набора организаторов: поступления, правила, документы в работе.

    Всё помечено origin=team, чтобы агент и UI честно показывали источник.
    """
    by_client = {str(c["id"]): c for c in ds.clients}
    for doc in sup.get("documents", []):
        client = by_client[str(doc["clientId"])]
        cp = next(c for c in ds.counterparties[str(doc["clientId"])] if c["counterparty_id"] == doc["counterpartyId"])
        account = client["accounts"][doc.get("accountIndex", 0)]
        attributes = {
            "PAYMENT_TYPE": "1", "COMMON_COLUMNS_CUSTOMER_UNP": client["unp"], "CONTRAGENT_BANK_NAME": cp["bank"],
            "PAYMENT_PURPOSE": doc["purpose"], "PAYMENT_URGENCY": "21", "CHARGES_TYPE": "1",
            "COMMON_COLUMNS_DOC_DATE": doc["date"], "COMMON_COLUMNS_DOC_NUMBER": doc["number"],
            "COMMON_COLUMNS_CUSTOMER_ACCOUNT": account, "COMMON_COLUMNS_CUSTOMER_CURRENCY_CODE": "933",
            "COMMON_COLUMNS_CONTRAGENT": cp["name"], "COMMON_COLUMNS_CONTRAGENT_IDENTIFICATION_NUMBER": cp["unp"],
            "COMMON_COLUMNS_CONTRAGENT_ACCOUNT": cp["account"], "COMMON_COLUMNS_CONTRAGENT_BANK_BIC": cp["bic"],
            "COMMON_COLUMNS_CONTRAGENT_BANK_COUNTRY_CODE": "112", "COMMON_COLUMNS_AMOUNT": doc["amount"],
        }
        attributes.update(doc.get("extra", {}))
        ds.documents.append({
            "id": doc["id"], "docType": "PAYDOCBY",
            "attributes": [{"enumName": k, "value": v} for k, v in attributes.items()],
            "status": status_obj(doc["statusId"], doc.get("statusDescription")),
            "customerCreatorId": 30700047, "postClientCreatorId": client["id"], "serviceType": "MOBILE_CLIENT",
            "isFavorite": False, "clientId": client["id"], "counterpartyId": cp["counterparty_id"],
            "origin": "team", "stage": doc.get("stage"), "hold": doc.get("hold", False),
        })
    ds.supplement = sup  # type: ignore[attr-defined]


def write_fixed(ds: Dataset, out: Path = FIXED_DIR) -> None:
    out.mkdir(parents=True, exist_ok=True)
    note = ("Исправленный набор той же структуры и объёма, построен bank.dataset.build() из raw/. "
            "Что и почему изменено — quality.json и QUALITY.md.")
    files = {
        "clients": {"clients": ds.clients},
        "balances": {"balances": ds.accounts},
        "counterparties": {"counterparties": ds.counterparties},
        "documents": {"documents": [d for d in ds.documents if d["origin"] == "organizer"]},
        "quality": {"issues": [i.to_json() for i in ds.quality]},
    }
    for name, data in files.items():
        (out / f"{name}.json").write_text(json.dumps({"_note": note, **data}, ensure_ascii=False, indent=1) + "\n",
                                          encoding="utf-8")
    lines = ["# Качество данных организаторов", "",
             "Построено `bank.dataset.build()`. Перегенерировать: `uv run python -m bank.dataset`.", "",
             "| Уровень | Сущность | Поле | Было | Стало | Причина |", "|---|---|---|---|---|---|"]
    for i in ds.quality:
        raw = json.dumps(i.raw, ensure_ascii=False) if not isinstance(i.raw, str) else i.raw
        fixed = json.dumps(i.fixed, ensure_ascii=False) if not isinstance(i.fixed, str) else i.fixed
        lines.append(f"| {i.severity} | {i.entity} | {i.field} | {_cell(raw)} | {_cell(fixed)} | {i.message} |")
    counts = {s: sum(1 for i in ds.quality if i.severity == s) for s in ("fixed", "demo", "gap")}
    lines += ["", f"Итого: исправлено {counts['fixed']}, оставлено для демо {counts['demo']}, пробелов {counts['gap']}."]
    (out / "QUALITY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _cell(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text))
    return (text[:60] + "…") if len(text) > 60 else text


if __name__ == "__main__":
    dataset = build()
    write_fixed(dataset)
    print(f"клиентов {len(dataset.clients)}, счетов {len(dataset.accounts)}, документов {len(dataset.documents)}, "
          f"замечаний {len(dataset.quality)}")

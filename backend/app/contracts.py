from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Role = Literal["business_user", "admin"]
Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Money = Annotated[Decimal, Field(gt=0, le=Decimal("999999999"), max_digits=11, decimal_places=2)]
Reserve = Annotated[Decimal, Field(ge=0, le=Decimal("999999999"), max_digits=11, decimal_places=2)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Write(Contract):
    idempotency_key: Key


class ChatRequest(Write):
    message: Text
    conversation_id: Identifier | None = None


class ActionRequest(Write):
    action: Literal["confirm", "decline", "select", "cancel"]
    target: Identifier
    conversation_id: Identifier


class LoginRequest(Write):
    role: Role


class StopRequest(Write):
    stopped: bool


class AccountRequest(Contract):
    account_id: Identifier


class SearchRequest(Contract):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TransactionsRequest(AccountRequest):
    limit: int = Field(default=8, ge=1, le=100)
    days: int | None = Field(default=None, ge=1, le=366)


class DraftLine(Contract):
    counterparty_id: Identifier
    amount: Money
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    method: Literal["transfer", "erip"] = "transfer"


class DraftRequest(AccountRequest):
    items: list[DraftLine] = Field(min_length=1, max_length=20)
    reserve: Reserve = Decimal("0")


class PaymentRequest(Contract):
    payment_id: Identifier


class ConfirmRequest(PaymentRequest):
    confirmation_token: Annotated[str, StringConstraints(min_length=32, max_length=128)]


class CounterpartyRequest(Contract):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    unp: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    iban: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class AccountResult(Contract):
    id: str
    name: str
    iban: str
    balance: Annotated[int, Field(ge=0)]


class CounterpartyResult(Contract):
    id: str
    name: str
    unp: str
    iban: str
    category: str


class TransactionResult(Contract):
    id: str
    date: str
    name: str
    amount: int
    category: str
    purpose: str


class PaymentValidation(Contract):
    balance_before: Annotated[int, Field(ge=0)]
    balance_after: Annotated[int, Field(ge=0)]


class PaymentLineResult(Contract):
    name: str
    unp: str
    iban: str
    category: str
    counterparty_id: str
    amount: Annotated[int, Field(gt=0)]
    purpose: str
    method: Literal["transfer", "erip"]


class PaymentResult(Contract):
    id: str
    account_id: str
    status: Literal["draft", "executed", "failed"]
    reserve: Annotated[int, Field(ge=0)]
    total: Annotated[int, Field(gt=0)]
    created: str
    reason: str | None
    validation: PaymentValidation | None
    total_after: Annotated[int, Field(ge=0)] | None
    items: list[PaymentLineResult] = Field(min_length=1, max_length=20)


class BankError(Exception):
    def __init__(self, code: str, message: str, *, status: int = 422, **details):
        super().__init__(message)
        self.code, self.message, self.status, self.details = code, message, status, details

    def payload(self):
        return {"code": self.code, "message": self.message, "details": self.details}

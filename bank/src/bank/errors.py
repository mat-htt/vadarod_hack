"""Ошибки банка в едином формате {"error": {"code", "message"}}."""

STATUS = {
    "NOT_FOUND": 404,
    "INVALID_REQUEST": 422,
    "INVALID_AMOUNT": 422,
    "INVALID_UNP": 422,
    "INVALID_IBAN": 422,
    "INSUFFICIENT_FUNDS": 409,
    "DAILY_LIMIT_EXCEEDED": 409,
    "DUPLICATE_PAYMENT": 409,
    "TOKEN_INVALID": 403,
    "TOKEN_EXPIRED": 403,
    "BANK_UNAVAILABLE": 503,
}

DEFAULT_MESSAGES = {
    "BANK_UNAVAILABLE": "Банк временно недоступен, попробуйте через минуту",
}


class BankError(Exception):
    def __init__(self, code: str, message: str | None = None):
        super().__init__(message or code)
        self.code = code
        self.message = message or DEFAULT_MESSAGES.get(code, code)

    @property
    def status(self) -> int:
        return STATUS.get(self.code, 400)

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}

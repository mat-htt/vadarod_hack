"""Минимальный JWT HS256 без внешних зависимостей: агент подписывает, банк проверяет.

Токен короткоживущий и ограничен одним клиентом (claim cid), поэтому агент не может
читать или подписывать документы чужого клиента, даже если модель попросит.
"""

import base64
import hashlib
import hmac
import json
import time


class JWTError(Exception):
    pass


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def encode(claims: dict, secret: str, ttl: int = 300) -> str:
    now = int(time.time())
    body = {"iat": now, "exp": now + ttl, **claims}
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode())
    sig = hmac.new(secret.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest()
    return f"{head}.{payload}.{_b64(sig)}"


def decode(token: str, secret: str) -> dict:
    try:
        head, payload, sig = token.split(".")
    except ValueError:
        raise JWTError("неверный формат токена") from None
    expected = hmac.new(secret.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _unb64(sig)):
        raise JWTError("подпись токена не сходится")
    try:
        claims = json.loads(_unb64(payload))
    except ValueError:
        raise JWTError("неверное тело токена") from None
    if claims.get("exp", 0) < time.time():
        raise JWTError("срок действия токена истёк")
    return claims

import base64
import hashlib
import hmac
import json
import secrets
import time


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return "$".join(("scrypt", _encode(salt), _encode(digest)))


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=_decode(salt), n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def issue_token(username: str, secret: str, lifetime: int) -> str:
    payload = _encode(json.dumps({"sub": username, "exp": int(time.time()) + lifetime,
                                  "nonce": secrets.token_hex(16)}, separators=(",", ":")).encode())
    signature = _encode(hmac.digest(secret.encode(), payload.encode(), "sha256"))
    return payload + "." + signature


def token_username(token: str, secret: str) -> str | None:
    try:
        if len(token) > 1024:
            return None
        payload, signature = token.split(".")
        expected = hmac.digest(secret.encode(), payload.encode(), "sha256")
        if not hmac.compare_digest(expected, _decode(signature)):
            return None
        data = json.loads(_decode(payload))
        if type(data["exp"]) is not int or data["exp"] <= time.time():
            return None
        username = data["sub"]
        return username if isinstance(username, str) and 0 < len(username) <= 100 else None
    except (ValueError, TypeError, KeyError, UnicodeError):
        return None

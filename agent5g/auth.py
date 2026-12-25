"""Sign-in for one person. It does not use the watched app, so it works when that app is down."""

import hashlib
import hmac
import secrets
import time

HOURS = 8
ATTEMPTS_PER_MINUTE = 5


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


class SignIn:
    def __init__(self, password_hash: str | None):
        self._hash = password_hash
        self._sessions: dict[str, float] = {}
        self._attempts: list[float] = []

    @property
    def ready(self) -> bool:
        return bool(self._hash)

    def too_many(self) -> bool:
        self._attempts = [t for t in self._attempts if t > time.monotonic() - 60]
        return len(self._attempts) >= ATTEMPTS_PER_MINUTE

    def sign_in(self, password: str) -> str | None:
        """Returns a random session token when the password is right."""
        if not self._hash or self.too_many():
            return None
        salt, expected = self._hash.split(":")
        if not hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), bytes.fromhex(expected)):
            self._attempts.append(time.monotonic())
            return None
        token = secrets.token_urlsafe(32)
        self._sessions[token] = time.monotonic() + HOURS * 3600
        return token

    def valid(self, token: str | None) -> bool:
        return bool(token) and self._sessions.get(token, 0) > time.monotonic()

    def sign_out(self, token: str | None) -> None:
        self._sessions.pop(token or "", None)

"""Optional password login, for devices that are not on Tailscale (reached through Tailscale Funnel).

Nothing here runs unless PUBLIC_LOGIN=1. Devices on your tailnet never see a login: Tailscale Serve
already tells the app who they are. The password is stored as a scrypt hash, never as text. A session
is a signed, expiring cookie; changing the password signs every browser out."""

import base64
import hashlib
import hmac
import os
import secrets
import time
from collections import deque
from pathlib import Path

COOKIE = "pidash_session"
SESSION_TTL_S = 12 * 3600
MIN_LENGTH = 12
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1  # about 16 MiB and ~50 ms on a Pi 4
MAX_FAILS = 5  # per visitor, per window
MAX_FAILS_ALL = 30  # across everyone: stops a botnet that rotates addresses
WINDOW_S = 15 * 60
FAIL_DELAY_S = 1.0  # every wrong answer waits this long; tests set it to 0


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=128 * n * r * 2 + 2**20
    )


def hash_password(password: str) -> str:
    """scrypt:N:r:p:salt:hash. Only letters, digits, `-`, `_` and `:`, so it is safe in a .env file."""
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt:{SCRYPT_N}:{SCRYPT_R}:{SCRYPT_P}:{_b64(salt)}:{_b64(digest)}"


def _parse(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    try:
        kind, n, r, p, salt, digest = stored.strip().split(":")
        n, r, p = int(n), int(r), int(p)
        if kind != "scrypt" or not (2**10 <= n <= 2**20) or not (1 <= r <= 16) or not (1 <= p <= 4):
            return None
        return n, r, p, _unb64(salt), _unb64(digest)
    except (ValueError, TypeError):
        return None


def is_valid_hash(stored: str) -> bool:
    return _parse(stored) is not None


def verify_password(password: str, stored: str) -> bool:
    parsed = _parse(stored)
    if parsed is None:
        return False
    n, r, p, salt, digest = parsed
    return hmac.compare_digest(_scrypt(password, salt, n, r, p), digest)


class Sessions:
    """Signed cookies: `expiry.nonce.signature`. The signing key comes from a random file in the data
    folder mixed with the password hash, so a new password invalidates every old cookie."""

    def __init__(self, data_dir: Path, password_hash: str):
        key_file = data_dir / "session.key"
        data_dir.mkdir(parents=True, exist_ok=True)
        if not key_file.exists():
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(secrets.token_bytes(32))
        self._key = hmac.new(key_file.read_bytes(), password_hash.encode(), hashlib.sha256).digest()

    def _sign(self, body: str) -> str:
        return _b64(hmac.new(self._key, body.encode(), hashlib.sha256).digest())

    def issue(self, now: float | None = None) -> str:
        body = f"{int((now or time.time()) + SESSION_TTL_S)}.{secrets.token_urlsafe(12)}"
        return f"{body}.{self._sign(body)}"

    def valid(self, token: str | None, now: float | None = None) -> bool:
        if not token or token.count(".") != 2:
            return False
        body, _, sig = token.rpartition(".")
        if not hmac.compare_digest(self._sign(body), sig):
            return False
        try:
            return int(body.split(".", 1)[0]) > (now or time.time())
        except ValueError:
            return False


class LoginLimiter:
    """Counts wrong passwords. Right ones never count. A visitor is blocked after MAX_FAILS wrong
    tries in WINDOW_S, and everyone is blocked after MAX_FAILS_ALL, until the window passes.
    Devices on your tailnet are not affected: they never use the login."""

    def __init__(self) -> None:
        self._by: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()

    @staticmethod
    def _trim(q: deque, now: float) -> None:
        while q and q[0] <= now - WINDOW_S:
            q.popleft()

    def wait(self, who: str, now: float | None = None) -> int:
        """Seconds until this visitor may try again (0 = may try now)."""
        now = now or time.time()
        self._trim(self._all, now)
        q = self._by.get(who, deque())
        self._trim(q, now)
        waits = []
        if len(q) >= MAX_FAILS:
            waits.append(q[0] + WINDOW_S - now)
        if len(self._all) >= MAX_FAILS_ALL:
            waits.append(self._all[0] + WINDOW_S - now)
        return int(max(waits)) + 1 if waits else 0

    def failed(self, who: str, now: float | None = None) -> None:
        now = now or time.time()
        if len(self._by) > 1000:  # forged addresses must not grow memory without limit
            self._by.clear()
        self._by.setdefault(who, deque()).append(now)
        self._all.append(now)

    def succeeded(self, who: str) -> None:
        self._by.pop(who, None)

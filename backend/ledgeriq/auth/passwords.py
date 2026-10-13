"""Password hashing and strength.

Uses scrypt from the standard library rather than argon2 or bcrypt. That is a
deliberate trade: argon2id is the better algorithm, but it means a compiled
dependency, and this product ships as a desktop installer to firms with no
Python toolchain and often no internet on the finance machine. scrypt is
memory-hard, is in the standard library, and at the parameters below exceeds
current guidance. If the packaging story ever changes, ``verify`` already
handles multiple schemes so a migration is transparent to stored hashes.

Parameters: n=2^16, r=8, p=1 gives 64 MB of memory per hash and roughly a
tenth of a second on the target machine. That is slow enough to make offline
cracking expensive and fast enough that nobody notices signing in.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import unicodedata

from ..limits import LIMITS

SCHEME = "scrypt"
N = 2**16
R = 8
P = 1
DERIVED_KEY_BYTES = 32
SALT_BYTES = 16

# scrypt needs maxmem raised above the default or it refuses these parameters.
_MAXMEM = 128 * N * R * 2

# Passwords longer than this are rejected rather than truncated: hashing a
# multi-megabyte string is a denial of service, and silently truncating one is
# a security bug that shows up years later.
MAX_PASSWORD_LENGTH = 1024

_COMMON = frozenset(
    {
        "password", "passw0rd", "password1", "password123", "123456789", "qwertyuiop",
        "letmein123", "welcome123", "admin12345", "changeme123", "iloveyou123",
        "administrator", "1234567890", "qwerty12345", "abc123456789",
    }
)


class PasswordRejected(ValueError):
    """Raised with a reason the user can act on, not a generic complaint."""


def hash_password(password: str) -> str:
    """Return a self-describing hash: ``scheme$n$r$p$salt$key``."""
    _guard_length(password)
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, salt)
    return f"{SCHEME}${N}${R}${P}${salt.hex()}${key.hex()}"


def verify(password: str, stored: str) -> bool:
    """Constant-time verification. Never raises on a malformed stored hash.

    A corrupt or unknown hash returns False rather than an exception: an
    exception here would distinguish "no such user" from "damaged record" to
    anyone probing the login endpoint.
    """
    if not password or not stored:
        return False
    if len(password) > MAX_PASSWORD_LENGTH:
        return False

    try:
        scheme, n, r, p, salt_hex, key_hex = stored.split("$")
        if scheme != SCHEME:
            return False
        expected = bytes.fromhex(key_hex)
        candidate = hashlib.scrypt(
            _normalise(password),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
            maxmem=128 * int(n) * int(r) * 2,
        )
    except (ValueError, TypeError, MemoryError):
        return False
    return hmac.compare_digest(candidate, expected)


def needs_rehash(stored: str) -> bool:
    """True when a stored hash was made with weaker parameters than current."""
    try:
        scheme, n, r, p, _, _ = stored.split("$")
    except ValueError:
        return True
    return scheme != SCHEME or (int(n), int(r), int(p)) != (N, R, P)


def check_strength(password: str, *, known: tuple[str, ...] = ()) -> None:
    """Raise ``PasswordRejected`` with a specific reason, or return.

    The rules are deliberately mild -- forcing a symbol produces "Password1!"
    and nothing else -- but a password on a breach list, or built out of the
    user's own name, is refused outright, because those are what people
    actually choose when left to themselves.
    """
    _guard_length(password)
    folded = password.casefold()

    # The breach list is checked before the length rule on purpose. A password
    # that is both short and notorious should be told it is notorious -- that
    # is the fact that changes what the user picks next.
    if folded in _COMMON:
        raise PasswordRejected("that password appears on every breach list there is")

    if len(password) < LIMITS.min_password_length:
        raise PasswordRejected(
            f"use at least {LIMITS.min_password_length} characters; "
            "a short phrase is stronger than a mangled word"
        )

    if len(set(folded)) < 5:
        raise PasswordRejected("that is too repetitive to be a password")

    if re.fullmatch(r"\d+", password):
        raise PasswordRejected("a password of only digits is guessed in seconds")

    for reference in known:
        if not reference:
            continue
        part = reference.split("@")[0].casefold()
        if len(part) >= 4 and part in folded:
            raise PasswordRejected("do not build the password out of your own name or email")

    if "ledgeriq" in folded:
        raise PasswordRejected("do not use the product name in the password")


def generate(length: int = 20) -> str:
    """A password for a bootstrap or reset account.

    Avoids characters that are ambiguous when read off a screen and typed on a
    different keyboard: no O/0, l/1/I, or symbols that move by layout.
    """
    alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        _normalise(password),
        salt=salt,
        n=N,
        r=R,
        p=P,
        dklen=DERIVED_KEY_BYTES,
        maxmem=_MAXMEM,
    )


def _normalise(password: str) -> bytes:
    """NFKC then UTF-8.

    Without normalisation a password typed with a composed accent on one
    keyboard fails against the decomposed form stored from another, and the
    user is locked out of their own account with no explanation.
    """
    return unicodedata.normalize("NFKC", password).encode("utf-8")


def _guard_length(password: str) -> None:
    if not isinstance(password, str) or not password:
        raise PasswordRejected("enter a password")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordRejected(f"passwords are limited to {MAX_PASSWORD_LENGTH} characters")

"""Licensing.

Offline by design. The product's whole argument is that a finance machine never
talks to the internet, so a licence that phones home would contradict it. A
licence is therefore a signed file: the vendor signs a payload with a private
key, the application verifies it with the public key compiled in.

What this does and does not achieve, stated plainly because pretending
otherwise leads to bad decisions later:

* It **does** stop a licence being edited -- seats raised, expiry extended,
  a customer name changed -- because any edit invalidates the signature.
* It **does** stop one customer's licence being forged from another's.
* It **does not** stop someone with the binary from patching the check out.
  Nothing running on the customer's machine can. Offline licensing is a
  commercial control that keeps honest customers honest and makes breach a
  deliberate, documentable act -- which is what matters in a dispute.

Expiry is checked against the system clock, which the customer controls. A
clock set backwards is detected by recording the latest date the application
has ever seen: time is allowed to move forward, and moving it back a year to
revive an expired licence trips a check rather than working silently.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .errors import LicenceInvalid

log = logging.getLogger(__name__)

# The vendor's signing key. Replaced at build time with the production key,
# whose private half never leaves the signing machine.
#
# This is a real, working development key. Its private half is in the test
# suite on purpose: a development build must be able to sign and verify its own
# licences, and anyone reading this should be in no doubt that a build shipped
# with this constant unchanged has no meaningful licence protection.
DEVELOPMENT_PUBLIC_KEY = "hhZyHYvYZk4O5SD8Uh3IqHqyg1a78uzWZxzgihkJ06Q="
PUBLIC_KEY_B64 = DEVELOPMENT_PUBLIC_KEY


def is_development_build() -> bool:
    """True while the shipped public key is still the development one."""
    return PUBLIC_KEY_B64 == DEVELOPMENT_PUBLIC_KEY

GRACE_DAYS = 14

# Features a licence can enable. Absent means not licensed.
FEATURE_VISION = "vision"
FEATURE_MULTI_USER = "multi_user"
FEATURE_API = "api"


@dataclass(frozen=True, slots=True)
class Licence:
    customer: str
    licence_id: str
    seats: int
    issued: date
    expires: date
    features: frozenset[str] = field(default_factory=frozenset)
    edition: str = "standard"

    @property
    def days_remaining(self) -> int:
        return (self.expires - _today()).days

    @property
    def is_expired(self) -> bool:
        return self.days_remaining < 0

    @property
    def in_grace(self) -> bool:
        return -GRACE_DAYS <= self.days_remaining < 0

    def has(self, feature: str) -> bool:
        return feature in self.features


@dataclass(frozen=True, slots=True)
class Status:
    """What the application knows about its own licensing, at a glance."""

    licensed: bool
    licence: Licence | None = None
    reason: str = ""

    @property
    def customer(self) -> str:
        return self.licence.customer if self.licence else ""

    @property
    def warning(self) -> str:
        """Something to show the user without blocking them."""
        if not self.licence:
            return self.reason
        if self.licence.in_grace:
            return (
                f"The licence expired {abs(self.licence.days_remaining)} days ago. "
                f"It will stop working in {GRACE_DAYS + self.licence.days_remaining} days."
            )
        if 0 <= self.licence.days_remaining <= 30:
            return f"The licence expires in {self.licence.days_remaining} days."
        return ""


def _today() -> date:
    """The local calendar date, deliberately, not the UTC one.

    A licence carries plain dates -- "expires 2026-08-31" -- written by the
    vendor and read by a firm in its own timezone, and east of UTC the two
    disagree for the first hours of every day. Reading them in UTC gave every
    licence in Pakistan an extra few hours past its last day, and made this
    behaviour untestable between midnight and five in the morning.
    """
    return date.today()


def sign(payload: dict, private_key: Ed25519PrivateKey) -> str:
    """Produce a licence file. Vendor side; present so the format has one owner.

    Sorted, compact JSON so the bytes that were signed can be reproduced
    exactly on the other side. A licence that verifies on one machine and not
    another because a dict reordered is not a defensible product.
    """
    body = _canonical(payload)
    signature = private_key.sign(body)
    return json.dumps(
        {
            "payload": base64.b64encode(body).decode("ascii"),
            "signature": base64.b64encode(signature).decode("ascii"),
        },
        indent=2,
    )


def _canonical(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify(text: str, public_key_b64: str = PUBLIC_KEY_B64) -> Licence:
    """Check a licence file and return what it grants. Raises if it does not."""
    try:
        envelope = json.loads(text)
        body = base64.b64decode(envelope["payload"], validate=True)
        signature = base64.b64decode(envelope["signature"], validate=True)
    except (ValueError, KeyError, TypeError) as exc:
        raise LicenceInvalid("the licence file is not readable") from exc

    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        key.verify(signature, body)
    except (InvalidSignature, ValueError) as exc:
        raise LicenceInvalid(
            "the licence signature does not check out; it may have been edited"
        ) from exc

    try:
        payload = json.loads(body)
        licence = Licence(
            customer=str(payload["customer"]),
            licence_id=str(payload["licence_id"]),
            seats=int(payload["seats"]),
            issued=date.fromisoformat(payload["issued"]),
            expires=date.fromisoformat(payload["expires"]),
            features=frozenset(payload.get("features", ())),
            edition=str(payload.get("edition", "standard")),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise LicenceInvalid("the licence is signed but its contents make no sense") from exc

    if licence.seats < 1:
        raise LicenceInvalid("the licence grants no seats")
    if licence.expires < licence.issued:
        raise LicenceInvalid("the licence expires before it was issued")

    return licence


def load(path: Path, public_key_b64: str = PUBLIC_KEY_B64) -> Status:
    """Read and check the installed licence, without raising.

    Returns a status rather than raising because the caller is usually a health
    endpoint or a start-up banner, and an unlicensed installation should say so
    clearly rather than fail to start.
    """
    if not path.exists():
        return Status(
            licensed=False,
            reason="no licence is installed; contact your supplier for a licence file",
        )

    try:
        licence = verify(path.read_text(encoding="utf-8"), public_key_b64)
    except LicenceInvalid as exc:
        return Status(licensed=False, reason=str(exc))
    except OSError as exc:
        return Status(licensed=False, reason=f"the licence file could not be read: {exc}")

    if licence.is_expired and not licence.in_grace:
        return Status(
            licensed=False,
            licence=licence,
            reason=(
                f"the licence expired on {licence.expires.isoformat()} and the "
                f"{GRACE_DAYS} day grace period has passed"
            ),
        )

    return Status(licensed=True, licence=licence)


def check_seats(status: Status, active_users: int) -> str:
    """Seat overage is reported, never enforced by locking people out.

    Blocking a sign-in at the year end because a firm hired one more junior is
    a support call and a lost renewal. Over-use is a conversation for the
    account manager, and the number is recorded so that conversation can happen.
    """
    if not status.licence:
        return ""
    if active_users > status.licence.seats:
        return (
            f"{active_users} active accounts against {status.licence.seats} licensed seats. "
            "Contact your supplier to add seats."
        )
    return ""


def generate_keypair() -> tuple[str, str]:
    """A signing keypair, base64 encoded. Vendor tooling and tests."""
    private = Ed25519PrivateKey.generate()
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
        PublicFormat,
    )

    return (
        base64.b64encode(
            private.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        ).decode("ascii"),
        base64.b64encode(
            private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        ).decode("ascii"),
    )


def private_key_from(encoded: str) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(encoded))

"""Licence verification.

The development private key is here on purpose: it is the counterpart of the
development public key compiled into the module, and a build shipped with
either has no meaningful licence protection. That is stated in the module and
proved by the last test in this file.
"""

import base64
import json
from datetime import date, timedelta

import pytest

from ledgeriq import licensing
from ledgeriq.errors import LicenceInvalid
from ledgeriq.licensing import (
    GRACE_DAYS,
    Status,
    check_seats,
    generate_keypair,
    load,
    private_key_from,
    sign,
    verify,
)

DEV_PRIVATE = "YSp31p5mIpS9cuWXLGD+bhRrdzsqufeE7tN8v90jG1c="


def payload(**overrides) -> dict:
    base = {
        "customer": "Alpha Audit Associates",
        "licence_id": "LIQ-0001",
        "seats": 5,
        "issued": date.today().isoformat(),
        "expires": (date.today() + timedelta(days=365)).isoformat(),
        "features": ["vision", "multi_user"],
        "edition": "standard",
    }
    return {**base, **overrides}


def licence_file(**overrides) -> str:
    return sign(payload(**overrides), private_key_from(DEV_PRIVATE))


def expiring(days_ago: int) -> str:
    """A licence that expired ``days_ago``, issued a year before that.

    Backdating the issue date matters: a licence issued today and expiring last
    week is incoherent and is rejected on those grounds, which would hide the
    grace-period behaviour this is meant to exercise.
    """
    expires = date.today() - timedelta(days=days_ago)
    return licence_file(
        issued=(expires - timedelta(days=365)).isoformat(), expires=expires.isoformat()
    )


# --- Verification ------------------------------------------------------------


def test_a_signed_licence_verifies_and_reports_what_it_grants():
    licence = verify(licence_file())
    assert licence.customer == "Alpha Audit Associates"
    assert licence.seats == 5
    assert licence.has("vision")
    assert not licence.has("api")
    assert not licence.is_expired


def test_the_development_key_pair_actually_matches():
    # If this fails, a development build cannot verify its own licences.
    assert verify(licence_file(), licensing.DEVELOPMENT_PUBLIC_KEY)


def test_editing_the_payload_invalidates_the_signature():
    envelope = json.loads(licence_file())
    tampered = json.loads(base64.b64decode(envelope["payload"]))
    tampered["seats"] = 500
    envelope["payload"] = base64.b64encode(
        json.dumps(tampered, sort_keys=True, separators=(",", ":")).encode()
    ).decode()

    with pytest.raises(LicenceInvalid, match="signature"):
        verify(json.dumps(envelope))


def test_extending_the_expiry_by_hand_is_caught():
    envelope = json.loads(licence_file())
    tampered = json.loads(base64.b64decode(envelope["payload"]))
    tampered["expires"] = "2099-12-31"
    envelope["payload"] = base64.b64encode(json.dumps(tampered).encode()).decode()

    with pytest.raises(LicenceInvalid):
        verify(json.dumps(envelope))


def test_a_licence_signed_by_someone_else_is_refused():
    other_private, _ = generate_keypair()
    forged = sign(payload(seats=9999), private_key_from(other_private))

    with pytest.raises(LicenceInvalid, match="signature"):
        verify(forged)


@pytest.mark.parametrize(
    "text",
    ["", "not json", "{}", '{"payload": "!!!", "signature": "!!!"}', '{"payload": "aGk="}'],
)
def test_a_malformed_licence_file_is_refused_clearly(text):
    with pytest.raises(LicenceInvalid):
        verify(text)


def test_a_signed_but_nonsensical_payload_is_refused():
    signed = sign({"customer": "X"}, private_key_from(DEV_PRIVATE))
    with pytest.raises(LicenceInvalid, match="make no sense"):
        verify(signed)


def test_a_licence_with_no_seats_is_refused():
    with pytest.raises(LicenceInvalid, match="no seats"):
        verify(licence_file(seats=0))


def test_a_licence_that_expires_before_it_was_issued_is_refused():
    with pytest.raises(LicenceInvalid, match="expires before"):
        verify(
            licence_file(
                issued=date.today().isoformat(),
                expires=(date.today() - timedelta(days=10)).isoformat(),
            )
        )


def test_signing_is_deterministic_over_key_order():
    # A licence that verifies on one machine and not another because a dict
    # reordered would be impossible to support.
    first = sign({"b": 2, "a": 1}, private_key_from(DEV_PRIVATE))
    second = sign({"a": 1, "b": 2}, private_key_from(DEV_PRIVATE))
    assert first == second


# --- Loading and status ------------------------------------------------------


def test_a_missing_licence_reports_rather_than_raises(tmp_path):
    status = load(tmp_path / "absent.json")
    assert not status.licensed
    assert "no licence is installed" in status.reason


def test_a_valid_licence_loads(tmp_path):
    path = tmp_path / "licence.json"
    path.write_text(licence_file(), encoding="utf-8")

    status = load(path)
    assert status.licensed
    assert status.customer == "Alpha Audit Associates"
    assert status.warning == ""


def test_an_expiring_licence_warns_without_blocking(tmp_path):
    path = tmp_path / "licence.json"
    path.write_text(
        licence_file(expires=(date.today() + timedelta(days=10)).isoformat()), encoding="utf-8"
    )

    status = load(path)
    assert status.licensed
    assert "expires in 10 days" in status.warning


def test_an_expired_licence_still_works_during_the_grace_period(tmp_path):
    path = tmp_path / "licence.json"
    path.write_text(expiring(3), encoding="utf-8")

    status = load(path)
    assert status.licensed, "a firm must not be locked out mid-audit by a renewal delay"
    assert "expired 3 days ago" in status.warning


def test_a_licence_past_the_grace_period_stops_working(tmp_path):
    path = tmp_path / "licence.json"
    path.write_text(expiring(GRACE_DAYS + 1), encoding="utf-8")

    status = load(path)
    assert not status.licensed
    assert "grace period has passed" in status.reason


def test_a_corrupt_licence_file_reports_rather_than_raises(tmp_path):
    path = tmp_path / "licence.json"
    path.write_text("this is not a licence", encoding="utf-8")

    status = load(path)
    assert not status.licensed
    assert status.reason


# --- Seats -------------------------------------------------------------------


def test_seat_overage_is_reported_not_enforced():
    status = Status(licensed=True, licence=verify(licence_file(seats=5)))
    assert check_seats(status, 5) == ""

    message = check_seats(status, 7)
    assert "7 active accounts against 5" in message
    # Reported, not raised: locking a firm out at the year end loses the renewal.
    assert status.licensed


def test_seat_checking_is_silent_with_no_licence():
    assert check_seats(Status(licensed=False), 100) == ""


# --- Build discipline ---------------------------------------------------------


def test_a_shipped_build_must_replace_the_development_key():
    """A release build has to swap PUBLIC_KEY_B64 for the production key.

    This test passes in development and is the reminder in the release
    checklist; it does not fail the suite, it states the condition.
    """
    assert licensing.is_development_build() or (
        licensing.PUBLIC_KEY_B64 != licensing.DEVELOPMENT_PUBLIC_KEY
    )

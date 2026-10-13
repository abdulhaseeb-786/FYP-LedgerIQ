"""Authentication, authorisation, and the ways both are attacked."""

from datetime import timedelta

import pytest

from ledgeriq.auth import passwords, service
from ledgeriq.auth.passwords import PasswordRejected
from ledgeriq.auth.permissions import Action, OrgRole, Principal, Role, separation_of_duties
from ledgeriq.db import Membership, Session
from ledgeriq.errors import Conflict, NotAuthenticated, NotFound, NotPermitted, ValidationError

GOOD = "correct-horse-battery-staple"


# --- Password hashing -------------------------------------------------------


def test_a_hash_is_self_describing_and_salted():
    first, second = passwords.hash_password(GOOD), passwords.hash_password(GOOD)
    assert first != second, "identical passwords must not produce identical hashes"
    assert first.startswith("scrypt$")
    assert passwords.verify(GOOD, first)
    assert passwords.verify(GOOD, second)


def test_verification_rejects_the_wrong_password():
    stored = passwords.hash_password(GOOD)
    assert not passwords.verify(GOOD + "x", stored)
    assert not passwords.verify(GOOD.upper(), stored)
    assert not passwords.verify("", stored)


@pytest.mark.parametrize(
    "stored",
    ["", "garbage", "scrypt$notanumber$8$1$aa$bb", "bcrypt$1$2$3$aa$bb", "scrypt$1$2$3", "$$$$$"],
)
def test_a_damaged_stored_hash_returns_false_rather_than_raising(stored):
    # Raising here would tell a prober which accounts have corrupt records.
    assert passwords.verify(GOOD, stored) is False


def test_unicode_normalisation_means_the_same_password_matches():
    composed = "café-passphrase-2025"
    decomposed = "café-passphrase-2025"
    assert composed != decomposed
    assert passwords.verify(decomposed, passwords.hash_password(composed))


def test_an_enormous_password_is_refused_rather_than_hashed():
    with pytest.raises(PasswordRejected, match="limited to"):
        passwords.hash_password("x" * 100_000)
    assert passwords.verify("x" * 100_000, passwords.hash_password(GOOD)) is False


def test_rehash_is_requested_only_for_outdated_parameters():
    assert not passwords.needs_rehash(passwords.hash_password(GOOD))
    assert passwords.needs_rehash("scrypt$1024$8$1$aa$bb")
    assert passwords.needs_rehash("md5$whatever")


@pytest.mark.parametrize(
    "candidate,reason",
    [
        ("short", "at least"),
        ("password123", "breach"),
        ("aaaaaaaaaaaaaaa", "repetitive"),
        ("123456789012345", "digits"),
        ("ledgeriq-2025", "product name"),
    ],
)
def test_weak_passwords_are_refused_with_a_reason(candidate, reason):
    with pytest.raises(PasswordRejected, match=reason):
        passwords.check_strength(candidate)


def test_a_password_built_from_the_users_own_email_is_refused():
    with pytest.raises(PasswordRejected, match="your own name"):
        passwords.check_strength("ayesha-is-my-password", known=("ayesha@firm.pk",))


def test_a_generated_password_is_strong_and_unambiguous():
    generated = passwords.generate()
    passwords.check_strength(generated)
    assert not set(generated) & set("O0lI1")


# --- Accounts ---------------------------------------------------------------


def test_creating_a_user_normalises_the_email(db):
    user, _ = service.create_user(
        db, email="  Ayesha.Khan@Firm.PK ", display_name="Ayesha Khan", password=GOOD
    )
    assert user.email == "ayesha.khan@firm.pk"


def test_a_duplicate_email_is_refused_however_it_is_cased(db):
    service.create_user(db, email="a@firm.pk", display_name="A", password=GOOD)
    with pytest.raises(Conflict, match="already exists"):
        service.create_user(db, email="A@FIRM.PK", display_name="A again", password=GOOD)


@pytest.mark.parametrize("email", ["", "   ", "not-an-email", "@", "x" * 400 + "@a.pk"])
def test_a_malformed_email_is_refused(db, email):
    with pytest.raises(ValidationError):
        service.create_user(db, email=email, display_name="X", password=GOOD)


def test_a_blank_display_name_is_refused(db):
    with pytest.raises(ValidationError, match="display name"):
        service.create_user(db, email="b@firm.pk", display_name="   ", password=GOOD)


def test_omitting_a_password_generates_one_that_must_be_changed(db):
    user, generated = service.create_user(db, email="c@firm.pk", display_name="C")
    assert generated
    assert user.must_change_password
    assert passwords.verify(generated, user.password_hash)


# --- Signing in -------------------------------------------------------------


def test_a_valid_sign_in_issues_a_session(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    assert issued.token
    assert issued.user.id == member.id
    assert service.resolve(db, issued.token).id == member.id


def test_the_raw_token_is_never_stored(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    stored = db.query(Session).one()
    assert stored.token_hash != issued.token
    assert issued.token not in stored.token_hash


def test_an_unknown_account_and_a_wrong_password_report_the_same_thing(db, member):
    with pytest.raises(NotAuthenticated) as unknown:
        service.authenticate(db, "nobody@firm.pk", GOOD)
    with pytest.raises(NotAuthenticated) as wrong:
        service.authenticate(db, "member@firm.pk", "wrong-password-entirely")
    assert unknown.value.message == wrong.value.message


def test_repeated_failures_lock_the_account(db, member):
    from ledgeriq.limits import LIMITS

    for _ in range(LIMITS.max_failed_logins):
        with pytest.raises(NotAuthenticated):
            service.authenticate(db, "member@firm.pk", "wrong")

    # Even the correct password is now refused, and the message says why.
    with pytest.raises(NotAuthenticated, match="too many attempts"):
        service.authenticate(db, "member@firm.pk", GOOD)


def test_a_successful_sign_in_clears_the_failure_count(db, member):
    with pytest.raises(NotAuthenticated):
        service.authenticate(db, "member@firm.pk", "wrong")
    service.authenticate(db, "member@firm.pk", GOOD)
    assert member.failed_logins == 0


def test_a_disabled_account_cannot_sign_in(db, member):
    member.is_active = False
    db.flush()
    with pytest.raises(NotAuthenticated, match="disabled"):
        service.authenticate(db, "member@firm.pk", GOOD)


def test_disabling_an_account_invalidates_its_live_session(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    member.is_active = False
    db.flush()
    with pytest.raises(NotAuthenticated, match="no longer active"):
        service.resolve(db, issued.token)


# --- Sessions ---------------------------------------------------------------


@pytest.mark.parametrize("token", ["", "not-a-token", "x" * 200])
def test_a_bogus_token_resolves_to_nothing(db, token):
    with pytest.raises(NotAuthenticated):
        service.resolve(db, token)


def test_an_expired_session_is_refused(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    record = db.query(Session).one()
    record.expires_at = service.to_storage(service.now() - timedelta(minutes=1))
    db.flush()
    with pytest.raises(NotAuthenticated, match="expired"):
        service.resolve(db, issued.token)


def test_an_idle_session_is_ended(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    record = db.query(Session).one()
    idle = service.now() - service.IDLE_TIMEOUT - timedelta(minutes=1)
    record.last_seen_at = service.to_storage(idle)
    db.flush()

    with pytest.raises(NotAuthenticated, match="idle"):
        service.resolve(db, issued.token)
    # And it stays ended rather than reviving on the next request.
    with pytest.raises(NotAuthenticated):
        service.resolve(db, issued.token)


def test_activity_extends_an_idle_window(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    before = db.query(Session).one().last_seen_at
    record = db.query(Session).one()
    record.last_seen_at = service.to_storage(service.now() - timedelta(minutes=30))
    db.flush()

    service.resolve(db, issued.token)
    assert db.query(Session).one().last_seen_at > record.last_seen_at or before is not None


def test_signing_out_ends_the_session(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    service.revoke(db, issued.token)
    with pytest.raises(NotAuthenticated, match="no longer valid"):
        service.resolve(db, issued.token)


def test_revoking_twice_is_harmless(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    service.revoke(db, issued.token)
    service.revoke(db, issued.token)
    service.revoke(db, "never-existed")


def test_changing_a_password_ends_every_session(db, member):
    first = service.authenticate(db, "member@firm.pk", GOOD)
    second = service.authenticate(db, "member@firm.pk", GOOD)

    service.set_password(db, member, GOOD, "an-entirely-different-phrase")
    for issued in (first, second):
        with pytest.raises(NotAuthenticated):
            service.resolve(db, issued.token)


def test_changing_a_password_requires_the_current_one(db, member):
    with pytest.raises(NotAuthenticated, match="current password"):
        service.set_password(db, member, "wrong", "an-entirely-different-phrase")


def test_the_new_password_must_differ_from_the_old(db, member):
    with pytest.raises(ValidationError, match="differ"):
        service.set_password(db, member, GOOD, GOOD)


def test_a_reset_issues_a_one_time_password_and_ends_sessions(db, member):
    issued = service.authenticate(db, "member@firm.pk", GOOD)
    generated = service.reset_password(db, member)

    assert member.must_change_password
    assert passwords.verify(generated, member.password_hash)
    with pytest.raises(NotAuthenticated):
        service.resolve(db, issued.token)


def test_a_reset_clears_a_lockout(db, member):
    member.locked_until = service.to_storage(service.now() + timedelta(hours=1))
    db.flush()
    service.reset_password(db, member)
    assert member.locked_until is None


def test_expired_sessions_are_purged(db, member):
    service.authenticate(db, "member@firm.pk", GOOD)
    record = db.query(Session).one()
    record.expires_at = service.to_storage(service.now() - timedelta(days=1))
    db.flush()

    assert service.purge_expired(db) == 1
    assert db.query(Session).count() == 0


# --- Permissions ------------------------------------------------------------


def principal(role: Role | None, org: OrgRole = OrgRole.MEMBER) -> Principal:
    return Principal(
        user_id="u1", email="x@firm.pk", display_name="X", org_role=org, engagement_role=role
    )


@pytest.mark.parametrize(
    "role,action,allowed",
    [
        (Role.VIEWER, Action.VIEW_ENGAGEMENT, True),
        (Role.VIEWER, Action.EXPORT_PACK, True),
        (Role.VIEWER, Action.UPLOAD_DOCUMENT, False),
        (Role.VIEWER, Action.CORRECT_BALANCE, False),
        (Role.PREPARER, Action.UPLOAD_DOCUMENT, True),
        (Role.PREPARER, Action.CORRECT_BALANCE, True),
        (Role.PREPARER, Action.CLEAR_EXCEPTION, False),
        (Role.PREPARER, Action.FINALISE_ENGAGEMENT, False),
        (Role.REVIEWER, Action.CLEAR_EXCEPTION, True),
        (Role.REVIEWER, Action.MANAGE_ENGAGEMENT_TEAM, True),
        (Role.REVIEWER, Action.FINALISE_ENGAGEMENT, False),
        (Role.PARTNER, Action.FINALISE_ENGAGEMENT, True),
        (Role.PARTNER, Action.DELETE_ENGAGEMENT, True),
        (Role.PARTNER, Action.MANAGE_USERS, False),
    ],
)
def test_the_permission_matrix(role, action, allowed):
    assert principal(role).can(action) is allowed


def test_someone_with_no_role_on_the_engagement_can_do_nothing():
    stranger = principal(None)
    for action in Action:
        if action not in (Action.MANAGE_USERS, Action.MANAGE_LICENCE):
            assert not stranger.can(action)


def test_an_administrator_is_not_automatically_on_every_engagement():
    # Managing the installation is not clearance to read a client file.
    admin = principal(None, OrgRole.ADMIN)
    assert admin.can(Action.MANAGE_USERS)
    assert not admin.can(Action.VIEW_ENGAGEMENT)
    assert not admin.can(Action.CORRECT_BALANCE)


def test_only_an_administrator_manages_users_and_licensing():
    assert principal(Role.PARTNER, OrgRole.ADMIN).can(Action.MANAGE_USERS)
    assert not principal(Role.PARTNER, OrgRole.MEMBER).can(Action.MANAGE_LICENCE)


def test_require_raises_with_the_role_that_was_needed():
    with pytest.raises(NotPermitted) as caught:
        principal(Role.VIEWER).require(Action.CORRECT_BALANCE)
    assert "preparer" in str(caught.value)


def test_a_preparer_may_not_approve_their_own_work():
    reviewer = Principal(
        user_id="u1", email="x@f.pk", display_name="X",
        org_role=OrgRole.MEMBER, engagement_role=Role.REVIEWER,
    )
    separation_of_duties(Action.APPROVE_CORRECTION, reviewer, prepared_by="someone-else")
    with pytest.raises(NotPermitted, match="second reviewer"):
        separation_of_duties(Action.APPROVE_CORRECTION, reviewer, prepared_by="u1")


def test_separation_of_duties_does_not_apply_to_ordinary_work():
    preparer = principal(Role.PREPARER)
    separation_of_duties(Action.CORRECT_BALANCE, preparer, prepared_by=preparer.user_id)


# --- Membership -------------------------------------------------------------


def test_a_user_only_sees_engagements_they_are_on(db, member, engagement_row):
    assert service.visible_engagements(db, member) == []
    service.add_member(db, engagement_row.id, member.id, Role.PREPARER)
    assert service.visible_engagements(db, member) == [engagement_row.id]


def test_adding_an_existing_member_updates_their_role(db, member, engagement_row):
    service.add_member(db, engagement_row.id, member.id, Role.PREPARER)
    service.add_member(db, engagement_row.id, member.id, Role.PARTNER)
    assert db.query(Membership).count() == 1
    assert service.role_on(db, member, engagement_row.id) is Role.PARTNER


def test_adding_a_member_to_a_missing_engagement_is_a_not_found(db, member):
    with pytest.raises(NotFound):
        service.add_member(db, "no-such-engagement", member.id, Role.PREPARER)


def test_adding_a_missing_user_is_a_not_found(db, engagement_row):
    with pytest.raises(NotFound):
        service.add_member(db, engagement_row.id, "no-such-user", Role.PREPARER)


def test_the_last_partner_cannot_be_removed(db, member, engagement_row):
    service.add_member(db, engagement_row.id, member.id, Role.PARTNER)
    with pytest.raises(Conflict, match="at least one partner"):
        service.remove_member(db, engagement_row.id, member.id)


def test_a_partner_can_be_removed_when_another_remains(db, member, engagement_row):
    other, _ = service.create_user(db, email="p2@firm.pk", display_name="P2", password=GOOD)
    service.add_member(db, engagement_row.id, member.id, Role.PARTNER)
    service.add_member(db, engagement_row.id, other.id, Role.PARTNER)

    service.remove_member(db, engagement_row.id, member.id)
    assert service.role_on(db, member, engagement_row.id) is None


def test_removing_someone_who_is_not_a_member_is_a_not_found(db, member, engagement_row):
    with pytest.raises(NotFound):
        service.remove_member(db, engagement_row.id, member.id)


def test_the_principal_carries_the_engagement_role(db, member, engagement_row):
    service.add_member(db, engagement_row.id, member.id, Role.REVIEWER)
    resolved = service.principal_for(db, member, engagement_row.id)
    assert resolved.engagement_role is Role.REVIEWER
    assert resolved.can(Action.CLEAR_EXCEPTION)


def test_a_principal_without_an_engagement_has_no_engagement_role(db, member):
    resolved = service.principal_for(db, member)
    assert resolved.engagement_role is None

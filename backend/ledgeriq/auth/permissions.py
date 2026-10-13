"""Who may do what.

Modelled on how an audit engagement is actually staffed, because a permission
model that does not match the working practice gets worked around within a
week. Five roles, and the split that matters is between *doing* the work and
*approving* it: the person who posts an adjustment must not be the person who
signs the file off, and the system enforces that rather than trusting a policy
document.

Roles are held in two places for two different questions:

* an organisation role answers "may this person administer the installation"
* an engagement role answers "may this person touch this client's file"

A user with no engagement role sees nothing of that engagement, including its
existence. Client confidentiality inside a firm is a real requirement -- staff
are routinely walled off from engagements where they have a conflict.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from ..errors import NotPermitted


class OrgRole(enum.StrEnum):
    """Installation-wide standing."""

    ADMIN = "admin"  # manages users and licensing
    MEMBER = "member"  # ordinary staff


class Role(enum.StrEnum):
    """Standing on one engagement, in ascending order of authority."""

    VIEWER = "viewer"  # read the file, change nothing
    PREPARER = "preparer"  # do the work
    REVIEWER = "reviewer"  # review it, clear exceptions
    PARTNER = "partner"  # sign it off

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {Role.VIEWER: 0, Role.PREPARER: 1, Role.REVIEWER: 2, Role.PARTNER: 3}


class Action(enum.StrEnum):
    # Reading
    VIEW_ENGAGEMENT = "view the engagement"
    VIEW_AUDIT_TRAIL = "view the audit trail"
    EXPORT_PACK = "export the working paper pack"

    # Preparing
    UPLOAD_DOCUMENT = "upload a document"
    CLASSIFY_ACCOUNTS = "map the chart of accounts"
    EDIT_SCHEDULES = "edit the supporting schedules"
    CORRECT_BALANCE = "correct an extracted figure"
    POST_ADJUSTMENT = "post an adjusting entry"
    RUN_RECONCILIATION = "run a reconciliation"

    # Reviewing
    CLEAR_EXCEPTION = "clear an exception"
    APPROVE_CORRECTION = "approve a correction"

    # Signing off
    FINALISE_ENGAGEMENT = "finalise the engagement"
    REOPEN_ENGAGEMENT = "reopen a finalised engagement"

    # Administration
    MANAGE_ENGAGEMENT_TEAM = "change who is on the engagement"
    DELETE_ENGAGEMENT = "delete the engagement"
    MANAGE_USERS = "manage users"
    MANAGE_LICENCE = "manage the licence"


# The minimum engagement role each action requires. Actions absent from this
# map are administrative and are checked against the organisation role instead.
_REQUIRES: dict[Action, Role] = {
    Action.VIEW_ENGAGEMENT: Role.VIEWER,
    Action.VIEW_AUDIT_TRAIL: Role.VIEWER,
    Action.EXPORT_PACK: Role.VIEWER,
    Action.UPLOAD_DOCUMENT: Role.PREPARER,
    Action.CLASSIFY_ACCOUNTS: Role.PREPARER,
    Action.EDIT_SCHEDULES: Role.PREPARER,
    Action.CORRECT_BALANCE: Role.PREPARER,
    Action.POST_ADJUSTMENT: Role.PREPARER,
    Action.RUN_RECONCILIATION: Role.PREPARER,
    Action.CLEAR_EXCEPTION: Role.REVIEWER,
    Action.APPROVE_CORRECTION: Role.REVIEWER,
    Action.MANAGE_ENGAGEMENT_TEAM: Role.REVIEWER,
    Action.FINALISE_ENGAGEMENT: Role.PARTNER,
    Action.REOPEN_ENGAGEMENT: Role.PARTNER,
    Action.DELETE_ENGAGEMENT: Role.PARTNER,
}

ADMIN_ONLY = frozenset({Action.MANAGE_USERS, Action.MANAGE_LICENCE})

# Actions that change figures or state. Refused outright once an engagement is
# finalised, whatever the caller's role -- a signed file does not quietly move.
#
# Running a reconciliation is deliberately absent. It reads the working files
# and produces findings; it posts nothing. An auditor has to be able to perform
# analytical procedures over a file that has already been signed, and blocking
# that would mean reopening a signed engagement in order to look at it.
MUTATING = frozenset(
    {
        Action.UPLOAD_DOCUMENT,
        Action.CLASSIFY_ACCOUNTS,
        Action.EDIT_SCHEDULES,
        Action.CORRECT_BALANCE,
        Action.POST_ADJUSTMENT,
        Action.CLEAR_EXCEPTION,
        Action.APPROVE_CORRECTION,
    }
)


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated caller, with their standing on the engagement in hand."""

    user_id: str
    email: str
    display_name: str
    org_role: OrgRole
    engagement_role: Role | None = None
    engagement_id: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.org_role is OrgRole.ADMIN

    def can(self, action: Action) -> bool:
        if action in ADMIN_ONLY:
            return self.is_admin
        required = _REQUIRES.get(action)
        if required is None:
            return self.is_admin
        if self.engagement_role is None:
            return False
        return self.engagement_role.rank >= required.rank

    def require(self, action: Action) -> None:
        if not self.can(action):
            required = _REQUIRES.get(action)
            raise NotPermitted(
                action.value,
                required=("administrator" if action in ADMIN_ONLY else (required or Role.VIEWER)),
            )

    def with_engagement(self, engagement_id: str, role: Role | None) -> Principal:
        return Principal(
            user_id=self.user_id,
            email=self.email,
            display_name=self.display_name,
            org_role=self.org_role,
            engagement_role=role,
            engagement_id=engagement_id,
        )


def separation_of_duties(action: Action, principal: Principal, prepared_by: str | None) -> None:
    """A person may not approve their own work.

    Enforced on approval and sign-off only. Requiring it everywhere would make
    a one-person practice unusable, so it applies where a professional standard
    actually demands a second pair of eyes.
    """
    if action not in (Action.APPROVE_CORRECTION, Action.FINALISE_ENGAGEMENT):
        return
    if prepared_by and prepared_by == principal.user_id:
        raise NotPermitted(
            f"{action.value} that you prepared yourself",
            required="a second reviewer",
        )

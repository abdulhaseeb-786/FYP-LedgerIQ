"""Failure taxonomy.

Every error the application raises deliberately carries a stable code, a
message safe to show a user, and a flag saying whether retrying could help.
Anything that escapes without one is a bug, and is reported as an internal
error with a correlation id rather than a stack trace -- a traceback on screen
tells an attacker about the file system and tells the accountant nothing.

The codes are part of the public contract. They are what a support desk quotes
and what an integration switches on, so they do not change once shipped.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field


class Category(enum.StrEnum):
    VALIDATION = "validation"  # the request was wrong
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"  # the state was wrong
    PERMISSION = "permission"
    LIMIT = "limit"  # too big, too many, too long
    DOCUMENT = "document"  # the file could not be read
    ACCOUNTING = "accounting"  # the figures do not permit the operation
    DEPENDENCY = "dependency"  # a model, solver or driver is unavailable
    INTERNAL = "internal"


_STATUS = {
    Category.VALIDATION: 422,
    Category.NOT_FOUND: 404,
    Category.CONFLICT: 409,
    Category.PERMISSION: 403,
    Category.LIMIT: 413,
    Category.DOCUMENT: 422,
    Category.ACCOUNTING: 422,
    Category.DEPENDENCY: 503,
    Category.INTERNAL: 500,
}


class LedgerIQError(Exception):
    """Base for everything raised on purpose."""

    category: Category = Category.INTERNAL
    code: str = "internal_error"
    retryable: bool = False

    def __init__(self, message: str, *, detail: str = "", **context):
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.context: dict = context

    def __str__(self) -> str:
        # The detail is where the diagnosis lives. Dropping it from str() means
        # logs and tracebacks say "the file was rejected" and nothing more.
        return f"{self.message}: {self.detail}" if self.detail else self.message

    @property
    def status_code(self) -> int:
        return _STATUS[self.category]

    def as_dict(self, correlation_id: str = "") -> dict:
        body = {
            "code": self.code,
            "category": self.category.value,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.detail:
            body["detail"] = self.detail
        if self.context:
            body["context"] = {k: str(v) for k, v in self.context.items()}
        if correlation_id:
            body["correlation_id"] = correlation_id
        return body


# --- Request and state ------------------------------------------------------


class ValidationError(LedgerIQError):
    category = Category.VALIDATION
    code = "validation_failed"


class NotFound(LedgerIQError):
    category = Category.NOT_FOUND
    code = "not_found"

    def __init__(self, what: str, identifier: str = ""):
        super().__init__(
            f"no {what}" + (f" {identifier!r}" if identifier else ""),
            what=what,
            identifier=identifier,
        )


class Conflict(LedgerIQError):
    category = Category.CONFLICT
    code = "conflict"


class EngagementLocked(Conflict):
    code = "engagement_locked"

    def __init__(self, engagement_id: str, holder: str = ""):
        super().__init__(
            "another operation is running on this engagement",
            detail=f"held by {holder}" if holder else "",
            engagement_id=engagement_id,
        )
        self.retryable = True


class EngagementFinalised(Conflict):
    code = "engagement_finalised"

    def __init__(self, engagement_id: str):
        super().__init__(
            "this engagement has been finalised and cannot be changed",
            detail="reopen it first if the figures genuinely need to change",
            engagement_id=engagement_id,
        )


# --- Access -----------------------------------------------------------------


class NotAuthenticated(LedgerIQError):
    category = Category.PERMISSION
    code = "not_authenticated"

    def __init__(self, message: str = "sign in to continue"):
        super().__init__(message)

    @property
    def status_code(self) -> int:
        return 401


class NotPermitted(LedgerIQError):
    category = Category.PERMISSION
    code = "not_permitted"

    def __init__(self, action: str, *, required: str = ""):
        super().__init__(
            f"you do not have permission to {action}",
            detail=f"requires the {required} role" if required else "",
            action=action,
        )


class LicenceInvalid(LedgerIQError):
    category = Category.PERMISSION
    code = "licence_invalid"

    def __init__(self, reason: str):
        super().__init__("this installation is not licensed", detail=reason)


# --- Size and shape ---------------------------------------------------------


class LimitExceeded(LedgerIQError):
    category = Category.LIMIT
    code = "limit_exceeded"

    def __init__(self, what: str, limit, actual=None):
        detail = f"limit is {limit}" + (f", received {actual}" if actual is not None else "")
        super().__init__(f"{what} is too large", detail=detail, limit=limit, actual=actual)


class TooManyRows(LimitExceeded):
    code = "too_many_rows"


# --- Documents --------------------------------------------------------------


class DocumentError(LedgerIQError):
    category = Category.DOCUMENT
    code = "document_unreadable"


class UnsupportedDocument(DocumentError):
    code = "unsupported_document"

    def __init__(self, filename: str, detail: str = ""):
        super().__init__(f"{filename} is not a document this system can read", detail=detail)


class MaliciousDocument(DocumentError):
    code = "document_rejected"

    def __init__(self, filename: str, reason: str):
        super().__init__(f"{filename} was rejected", detail=reason)


class NoTableFound(DocumentError):
    code = "no_table_found"

    def __init__(self, filename: str):
        super().__init__(
            f"no table could be found in {filename}",
            detail="check that the file contains a trial balance rather than a covering letter",
        )


class ColumnsNotIdentified(DocumentError):
    code = "columns_not_identified"

    def __init__(self, detail: str = ""):
        super().__init__(
            "the columns in this document could not be identified",
            detail=detail or "map them by hand and the mapping will be remembered",
        )


# --- Accounting -------------------------------------------------------------


class AccountingError(LedgerIQError):
    category = Category.ACCOUNTING
    code = "accounting_error"


class UnbalancedEntry(AccountingError):
    code = "unbalanced_entry"

    def __init__(self, ref: str, drift):
        super().__init__(f"journal entry {ref} does not balance", detail=f"out by {drift}")


class CircularDependency(AccountingError):
    code = "circular_dependency"

    def __init__(self, path: str):
        super().__init__("the adjustments depend on each other in a cycle", detail=path)


class NotIssuable(AccountingError):
    code = "not_issuable"

    def __init__(self, exceptions: list[str]):
        super().__init__(
            "the statements cannot be issued while exceptions are outstanding",
            detail="; ".join(exceptions[:5]),
            count=len(exceptions),
        )


# --- Environment ------------------------------------------------------------


class DependencyUnavailable(LedgerIQError):
    category = Category.DEPENDENCY
    code = "dependency_unavailable"
    retryable = True


class SolverFailed(LedgerIQError):
    category = Category.DEPENDENCY
    code = "solver_failed"

    def __init__(self, what: str, status: str):
        super().__init__(
            f"the {what} solver could not find an answer",
            detail=f"solver reported {status}",
        )


class SolverTimeout(SolverFailed):
    code = "solver_timeout"
    retryable = True

    def __init__(self, what: str, seconds: float):
        LedgerIQError.__init__(
            self,
            f"the {what} solver ran out of time",
            detail=f"gave up after {seconds:g} seconds; try a smaller batch",
        )


@dataclass(slots=True)
class Problem:
    """A non-fatal finding, collected rather than raised.

    Used where an operation should complete and report what was wrong with its
    input, rather than abandoning work the user still wants.
    """

    code: str
    message: str
    severity: str = "warning"  # warning | error
    context: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message

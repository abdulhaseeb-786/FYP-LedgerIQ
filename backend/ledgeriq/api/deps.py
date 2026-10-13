"""Request-scoped plumbing: identity, correlation, and the error envelope.

Authentication is a dependency rather than middleware so that a route which
needs a principal cannot compile without asking for one. Forgetting to
authenticate becomes a missing argument rather than a silent hole.
"""

from __future__ import annotations

import logging
import time

from fastapi import Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import logs
from ..auth import service as auth
from ..auth.permissions import OrgRole, Principal
from ..db import User, get_session
from ..errors import LedgerIQError, NotAuthenticated

log = logging.getLogger(__name__)

SESSION_COOKIE = "ledgeriq_session"
CORRELATION_HEADER = "X-Correlation-Id"


def token_from(request: Request) -> str:
    """Bearer header first, cookie second.

    The desktop shell uses the header; a browser session uses the cookie. Both
    are supported because the same backend serves both, and the cookie is set
    SameSite=strict so it cannot be used for cross-site request forgery.
    """
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(SESSION_COOKIE, "")


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    user = auth.resolve(session, token_from(request))
    logs.actor_id.set(user.id)
    request.state.user = user
    return user


def current_principal(user: User = Depends(current_user)) -> Principal:
    """The caller with no engagement in hand. For account and admin routes."""
    return Principal(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        org_role=OrgRole(user.org_role),
    )


def for_engagement(session: Session, user: User, engagement_id: str) -> Principal:
    """The caller's standing on one engagement.

    Called inside the route because the engagement id is a path parameter and
    is therefore not available to a dependency factory.
    """
    return auth.principal_for(session, user, engagement_id)


async def correlate(request: Request, call_next):
    """Give every request an id, log its outcome, and never leak a traceback."""
    incoming = request.headers.get(CORRELATION_HEADER, "")
    identifier = incoming[:32] if incoming.isalnum() and incoming else logs.new_correlation_id()

    token = logs.correlation_id.set(identifier)
    actor = logs.actor_id.set("")
    started = time.perf_counter()

    try:
        response = await call_next(request)
        # A domain error raised inside a route is handled by FastAPI's own
        # exception handler, which sits inside this middleware, so it arrives
        # here as an ordinary response. The handler leaves the code behind on
        # request.state so the access log can still name it.
        _access(request, response.status_code, started, getattr(request.state, "error_code", ""))
    except LedgerIQError as exc:
        response = _envelope(exc, identifier)
        _access(request, response.status_code, started, exc.code)
    except Exception:  # noqa: BLE001 - the last line before a stack trace reaches a user
        log.exception("unhandled error", extra={"path": request.url.path})
        response = JSONResponse(
            status_code=500,
            content={
                "code": "internal_error",
                "category": "internal",
                "message": "something went wrong at our end",
                "detail": f"quote reference {identifier} to support",
                "retryable": False,
                "correlation_id": identifier,
            },
        )
        _access(request, 500, started, "internal_error")
    finally:
        logs.correlation_id.reset(token)
        logs.actor_id.reset(actor)

    response.headers[CORRELATION_HEADER] = identifier
    return harden(response)


def _envelope(exc: LedgerIQError, identifier: str) -> JSONResponse:
    response = JSONResponse(status_code=exc.status_code, content=exc.as_dict(identifier))
    if isinstance(exc, NotAuthenticated):
        # Tells a client to stop retrying and show the sign-in screen.
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


def _access(request: Request, status: int, started: float, code: str) -> None:
    elapsed = round((time.perf_counter() - started) * 1000)
    log.log(
        logging.WARNING if status >= 500 else logging.INFO,
        "%s %s",
        request.method,
        request.url.path,
        extra={
            "status": status,
            "ms": elapsed,
            "error_code": code,
            # Query strings can carry identifiers; the path alone is enough.
            "path": request.url.path,
        },
    )


def harden(response: Response) -> Response:
    """Headers that cost nothing and close whole classes of problem."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers.setdefault("Cache-Control", "no-store")
    return response

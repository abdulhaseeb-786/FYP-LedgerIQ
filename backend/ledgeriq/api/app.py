"""HTTP surface.

Bound to loopback by the launcher unless a licence and TLS say otherwise. The
privacy argument for the whole product is that client data never leaves the
machine; the socket does not either, by default.

Everything below the health and sign-in endpoints requires an authenticated
session, and every engagement route additionally resolves the caller's role on
that specific engagement. There is no route that returns another firm's -- or
another team's -- data on the strength of being signed in.
"""

from __future__ import annotations

import logging
import subprocess
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import __version__, logs
from ..auth import service as auth
from ..coa import load as load_taxonomy
from ..coa.matcher import build_matcher
from ..config import settings
from ..db import User, get_session, session_scope
from ..errors import LedgerIQError
from ..licensing import is_development_build
from ..licensing import load as load_licence
from ..locking import clear_stale
from ..tax import load as load_rates
from .deps import CORRELATION_HEADER, correlate, current_user, harden
from .routes import admin, engagements, workflows
from .routes import auth as auth_routes
from .schemas import HealthOut

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    config = settings()
    config.prepare()
    logs.configure(config.logs_dir, human=config.human_logs)

    with session_scope() as session:
        # Debris from a process that did not shut down cleanly. Neither is an
        # error; both would otherwise accumulate forever.
        stale = clear_stale(session)
        expired = auth.purge_expired(session)
        if stale or expired:
            log.info("start-up cleanup", extra={"locks": stale, "sessions": expired})

    licence = load_licence(config.licence_path)
    if not licence.licensed:
        log.warning("not licensed", extra={"reason": licence.reason})
    elif licence.warning:
        log.warning("licence attention", extra={"detail": licence.warning})

    log.info(
        "started",
        extra={
            "version": __version__,
            "storage": str(config.storage_dir),
            "licensed_to": licence.customer,
        },
    )
    yield
    log.info("stopped")


app = FastAPI(
    title="LedgerIQ",
    version=__version__,
    summary="Neuro-symbolic financial statement compilation, on-premises",
    lifespan=lifespan,
    # The interactive docs are a development convenience and an information
    # disclosure in production; they are enabled only when explicitly asked for.
    docs_url="/docs" if settings().expose_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings().expose_docs else None,
)

app.middleware("http")(correlate)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings().allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type", CORRELATION_HEADER],
    expose_headers=[CORRELATION_HEADER],
)

app.include_router(auth_routes.router)
app.include_router(admin.router)
app.include_router(engagements.router)
app.include_router(workflows.router)


@app.exception_handler(LedgerIQError)
async def _domain_error(request: Request, exc: LedgerIQError):
    """Errors raised inside a route, which the middleware does not see."""
    request.state.error_code = exc.code
    return harden(
        JSONResponse(status_code=exc.status_code, content=exc.as_dict(logs.correlation_id.get()))
    )


@app.exception_handler(RequestValidationError)
async def _bad_request(request: Request, exc: RequestValidationError):
    """Pydantic's default 422 body is a nested structure nobody reads.

    Flattened into the same envelope as every other error, and the submitted
    values are dropped rather than echoed -- a rejected request body can
    contain a password.
    """
    request.state.error_code = "validation_failed"
    problems = [
        {
            "field": ".".join(str(part) for part in error.get("loc", ()) if part != "body"),
            "problem": error.get("msg", "is not valid"),
        }
        for error in exc.errors()[:20]
    ]
    return harden(
        JSONResponse(
            status_code=422,
            content={
                "code": "validation_failed",
                "category": "validation",
                "message": "the request was not in the expected shape",
                "problems": problems,
                "retryable": False,
                "correlation_id": logs.correlation_id.get(),
            },
        )
    )


@lru_cache(maxsize=4)
def _semantic_actually_running(wanted: bool, taxonomy: str) -> bool:
    """Whether the semantic matcher is really in use, not merely asked for.

    This reported `config.semantic_matching` -- the configured *intent*, which
    defaults to true. But `build_matcher` falls back to lexical-only whenever
    sentence-transformers or its weights are missing, and does so with a log
    warning nobody reads. The health endpoint therefore claimed a capability the
    installation did not have, on every machine where the optional extra was
    not installed, which is most of them.

    Cached on the two settings it depends on rather than on the config object,
    which is not hashable -- building the matcher loads a model, and /health is
    polled by the desktop shell every few seconds.
    """
    if not wanted:
        return False
    try:
        return build_matcher(load_taxonomy(taxonomy)).method != "lexical"
    except Exception:  # noqa: BLE001 - any failure means it is not running
        return False



@app.get("/health", response_model=HealthOut, tags=["system"])
def health() -> HealthOut:
    """Unauthenticated on purpose: a monitor must not need a session.

    Returns configuration and hardware, never anything about a client.
    """
    config = settings()
    name, total, free = _gpu()
    licence = load_licence(config.licence_path)
    return HealthOut(
        status="ok",
        licensed=licence.licensed,
        licensed_to=licence.customer,
        licence_warning=licence.warning,
        development_build=is_development_build(),
        version=__version__,
        taxonomy=config.taxonomy,
        taxonomy_version=load_taxonomy(config.taxonomy).version,
        rate_version=load_rates(config.jurisdiction).version,
        semantic_matching=_semantic_actually_running(
            config.semantic_matching, config.taxonomy
        ),
        vision_enabled=config.allow_vision,
        vision_model=config.vision_model,
        gpu=name,
        vram_total_mb=total,
        vram_free_mb=free,
    )


@app.get("/ready", tags=["system"])
def ready(session: Session = Depends(get_session)):
    """Deeper than /health: proves the database and reference data are usable."""
    from sqlalchemy import text

    session.execute(text("SELECT 1"))
    load_taxonomy(settings().taxonomy)
    load_rates(settings().jurisdiction)
    return {"status": "ready"}


@app.get("/whoami", tags=["system"])
def whoami(user: User = Depends(current_user)):
    """Cheapest possible authenticated call. Used by clients to test a token."""
    return {"user_id": user.id, "email": user.email, "org_role": user.org_role}


def _gpu() -> tuple[str | None, int | None, int | None]:
    """Card name and VRAM, for the telemetry strip in the top bar.

    Reported so an operator can see the model has room before starting a scan
    rather than discovering it has not part-way through one.
    """
    try:
        output = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None, None, None

    first = output.splitlines()[0] if output else ""
    parts = [part.strip() for part in first.split(",")]
    if len(parts) != 3:
        return None, None, None
    try:
        return parts[0], int(parts[1]), int(parts[2])
    except ValueError:
        return parts[0], None, None

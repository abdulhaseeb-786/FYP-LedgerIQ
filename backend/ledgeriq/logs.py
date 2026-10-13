"""Logging.

Two requirements pull in opposite directions. Support needs enough detail to
diagnose a failure on a machine nobody can reach. Confidentiality means the
logs must never contain a client's figures, account names or file contents --
a log file is copied around, attached to emails and left on desktops, and a
ledger that leaks through it has leaked just as thoroughly as one uploaded to a
cloud API.

The compromise: log identifiers, counts, durations and outcomes, never values.
Account codes are logged; account balances are not. Filenames are logged as
their extension and size, because a filename can itself be confidential
("Project Falcon due diligence.xlsx").
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import re
import time
import uuid
from contextvars import ContextVar
from pathlib import Path

# Correlation id for the request or task in flight. Included in every record
# and returned to the client on an error so a report can be traced to a log.
correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")
actor_id: ContextVar[str] = ContextVar("actor_id", default="")

# Anything that looks like money, an NTN, or a long digit run is redacted even
# from messages, as a backstop against a careless f-string.
_MONEY = re.compile(r"\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b|\b\d+\.\d{2}\b")
_LONG_DIGITS = re.compile(r"\b\d{7,}\b")

_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


def new_correlation_id() -> str:
    return uuid.uuid4().hex[:16]


class Redactor(logging.Filter):
    """Last line of defence. Fields are the discipline; this is the backstop."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _LONG_DIGITS.sub("[redacted]", _MONEY.sub("[amount]", record.msg))
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line. Greppable, and parseable by anything."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if cid := correlation_id.get():
            payload["correlation_id"] = cid
        if actor := actor_id.get():
            payload["actor"] = actor
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        return json.dumps(payload, default=str, ensure_ascii=False)


class HumanFormatter(logging.Formatter):
    """For a developer watching a terminal."""

    def format(self, record: logging.LogRecord) -> str:
        cid = correlation_id.get()
        prefix = f"[{cid}] " if cid else ""
        extras = " ".join(
            f"{k}={v}"
            for k, v in record.__dict__.items()
            if k not in _RESERVED and not k.startswith("_")
        )
        base = f"{record.levelname[0]} {prefix}{record.name}: {record.getMessage()}"
        if extras:
            base = f"{base}  {extras}"
        if record.exc_info:
            base = f"{base}\n{self.formatException(record.exc_info)}"
        return base


def configure(directory: Path | None = None, *, level: str = "", human: bool = False) -> None:
    """Install handlers. Safe to call more than once.

    Files rotate at 10 MB and keep five, which is enough history to diagnose a
    problem reported a week later without filling a laptop.
    """
    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)

    resolved = (level or os.environ.get("LEDGERIQ_LOG_LEVEL", "INFO")).upper()
    root.setLevel(getattr(logging, resolved, logging.INFO))

    console = logging.StreamHandler()
    console.setFormatter(HumanFormatter() if human else JsonFormatter())
    console.addFilter(Redactor())
    root.addHandler(console)

    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        rotating = logging.handlers.RotatingFileHandler(
            directory / "ledgeriq.log",
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        rotating.setFormatter(JsonFormatter())
        rotating.addFilter(Redactor())
        root.addHandler(rotating)

    # These are informative at DEBUG and deafening at INFO.
    for noisy in ("uvicorn.access", "watchfiles", "python_multipart", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def describe_file(filename: str, size: int) -> dict:
    """What is safe to log about an upload.

    Not the name: a filename can be as confidential as the contents.
    """
    suffix = Path(filename).suffix.lower() or "(none)"
    return {"file_type": suffix, "file_bytes": size}


class timed:
    """Log how long a block took, with its outcome.

        with timed("ingest", document_id=doc.id):
            ...
    """

    def __init__(self, operation: str, logger: logging.Logger | None = None, **context):
        self.operation = operation
        self.logger = logger or logging.getLogger("ledgeriq.timing")
        self.context = context
        self.started = 0.0

    def __enter__(self):
        self.started = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        elapsed = round((time.perf_counter() - self.started) * 1000)
        fields = {"operation": self.operation, "ms": elapsed, **self.context}
        if exc_type is None:
            self.logger.info("%s completed", self.operation, extra=fields)
        else:
            self.logger.warning(
                "%s failed", self.operation, extra={**fields, "error": exc_type.__name__}
            )
        return False

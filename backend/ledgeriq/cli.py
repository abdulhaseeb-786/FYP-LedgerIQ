"""Command line.

Everything an administrator has to do that is not in the interface: create the
first account, take a backup, restore one, and produce a support bundle. These
exist because the alternative is a phone call in which someone is talked
through editing a database by hand.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from . import __version__, licensing, logs
from .auth import service as auth
from .auth.permissions import OrgRole
from .coa import load as load_taxonomy
from .config import settings
from .db import Engagement, User, engine, session_scope
from .errors import LicenceInvalid
from .tax import load as load_rates

BACKUP_MANIFEST = "manifest.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ledgeriq", description=__doc__)
    parser.add_argument("--version", action="version", version=f"LedgerIQ {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="run the backend")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(run=_serve)

    bootstrap = commands.add_parser(
        "bootstrap", help="create the first administrator on a new installation"
    )
    bootstrap.add_argument("--email", required=True)
    bootstrap.add_argument("--name", required=True)
    bootstrap.set_defaults(run=_bootstrap)

    reset = commands.add_parser("reset-password", help="issue a one-time password")
    reset.add_argument("--email", required=True)
    reset.set_defaults(run=_reset_password)

    backup = commands.add_parser("backup", help="write a consistent archive of everything")
    backup.add_argument("destination", type=Path)
    backup.set_defaults(run=_backup)

    restore = commands.add_parser("restore", help="replace this installation from an archive")
    restore.add_argument("archive", type=Path)
    restore.add_argument(
        "--yes", action="store_true", help="proceed without the confirmation prompt"
    )
    restore.set_defaults(run=_restore)

    licence = commands.add_parser("licence", help="show or install the licence")
    licence.add_argument("file", nargs="?", type=Path, help="a licence file to install")
    licence.set_defaults(run=_licence)

    doctor = commands.add_parser("doctor", help="check the installation and report problems")
    doctor.set_defaults(run=_doctor)

    bundle = commands.add_parser(
        "support-bundle", help="collect logs and configuration for a support request"
    )
    bundle.add_argument("destination", type=Path)
    bundle.set_defaults(run=_support_bundle)

    args = parser.parse_args(argv)
    settings().prepare()
    logs.configure(settings().logs_dir, human=True)
    return args.run(args)


# --- Commands ---------------------------------------------------------------


def _serve(args) -> int:
    import uvicorn

    config = settings()
    loopback = args.host in ("127.0.0.1", "localhost", "::1")
    if not loopback and not config.allow_network_binding:
        print(
            f"Refusing to bind {args.host}: this build has no TLS termination of its own.\n"
            "Put it behind a reverse proxy that terminates TLS, then set\n"
            "LEDGERIQ_ALLOW_NETWORK_BINDING=1 to acknowledge that responsibility.",
            file=sys.stderr,
        )
        return 2

    with session_scope() as session:
        if not session.query(User).count():
            print(
                "No accounts exist yet. Create the first administrator with:\n"
                "  ledgeriq bootstrap --email you@firm.pk --name 'Your Name'",
                file=sys.stderr,
            )

    if args.reload:
        # Reloading needs the import string so the worker can re-import it.
        # Only available from source; a frozen build has no source to watch.
        uvicorn.run("ledgeriq.api:app", host=args.host, port=args.port, reload=True)
        return 0

    # Passed as an object rather than as "ledgeriq.api:app". Uvicorn resolves
    # an import string through the normal module machinery, which a frozen
    # bundle does not satisfy in the same way -- the packaged build failed at
    # start-up with "could not import module" while the module was plainly
    # there.
    from .api import app as application

    uvicorn.run(application, host=args.host, port=args.port)
    return 0


def _bootstrap(args) -> int:
    """Create the first administrator.

    Refuses once any account exists. Otherwise this is a permanent back door
    into every installation for anyone who can run the binary.
    """
    with session_scope() as session:
        if session.query(User).count():
            print(
                "This installation already has accounts. Use an existing administrator,\n"
                "or 'ledgeriq reset-password' if the password has been lost.",
                file=sys.stderr,
            )
            return 1

        user, password = auth.create_user(
            session, email=args.email, display_name=args.name, org_role=OrgRole.ADMIN
        )
        session.commit()

    print(f"Created administrator {user.email}")
    print(f"One-time password: {password}")
    print("It must be changed at first sign-in. This is the only time it is shown.")
    return 0


def _reset_password(args) -> int:
    with session_scope() as session:
        user = session.query(User).filter(User.email == auth.normalise_email(args.email)).first()
        if user is None:
            print(f"No account for {args.email}", file=sys.stderr)
            return 1
        password = auth.reset_password(session, user)
        session.commit()

    print(f"Reset {user.email}")
    print(f"One-time password: {password}")
    return 0


def _backup(args) -> int:
    """A consistent archive of the database and every stored document.

    The database is copied through SQLite's own backup API rather than by
    copying the file. Copying a live SQLite file that is in WAL mode produces
    an archive that restores to a state that never existed.
    """
    config = settings()
    destination = Path(args.destination)
    if destination.is_dir():
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        destination = destination / f"ledgeriq-backup-{stamp}.tar.gz"
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as scratch:
        staging = Path(scratch)
        snapshot = staging / "ledgeriq.db"

        source = sqlite3.connect(config.resolved_database_url.replace("sqlite:///", ""))
        try:
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()

        with session_scope() as session:
            manifest = {
                "product": "LedgerIQ",
                "version": __version__,
                "taken_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "engagements": session.query(Engagement).count(),
                "users": session.query(User).count(),
            }
        (staging / BACKUP_MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        with tarfile.open(destination, "w:gz") as archive:
            archive.add(snapshot, arcname="ledgeriq.db")
            archive.add(staging / BACKUP_MANIFEST, arcname=BACKUP_MANIFEST)
            if config.uploads_dir.exists():
                archive.add(config.uploads_dir, arcname="uploads")

    size = destination.stat().st_size / 1024 / 1024
    print(f"Wrote {destination} ({size:.1f} MB)")
    print(f"  {manifest['engagements']} engagement(s), {manifest['users']} user(s)")
    return 0


def _restore(args) -> int:
    archive = Path(args.archive)
    if not archive.is_file():
        print(f"No archive at {archive}", file=sys.stderr)
        return 1

    config = settings()
    with tarfile.open(archive, "r:gz") as bundle:
        names = bundle.getnames()
        if "ledgeriq.db" not in names:
            print("That archive does not contain a database", file=sys.stderr)
            return 1
        for name in names:
            # An archive is untrusted input like any other file.
            if name.startswith("/") or ".." in Path(name).parts:
                print(f"Refusing an archive containing an unsafe path: {name}", file=sys.stderr)
                return 1

        manifest = {}
        if BACKUP_MANIFEST in names:
            manifest = json.loads(bundle.extractfile(BACKUP_MANIFEST).read())

        print(f"Archive: {manifest.get('taken_at', 'unknown date')}")
        print(f"  version {manifest.get('version', 'unknown')}")
        print(f"  {manifest.get('engagements', '?')} engagement(s)")
        print(f"\nThis REPLACES everything currently in {config.storage_dir}.")

        if not args.yes:
            if input("Type the word 'replace' to continue: ").strip() != "replace":
                print("Cancelled.")
                return 1

        # The current state is moved aside rather than deleted. A restore run
        # against the wrong installation is recoverable; a delete is not.
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        for name in ("ledgeriq.db", "uploads"):
            existing = config.storage_dir / name
            if existing.exists():
                existing.rename(config.storage_dir / f"{name}.replaced-{stamp}")

        engine.cache_clear()
        bundle.extractall(config.storage_dir, filter="data")

    print(f"Restored. The previous state was kept alongside as *.replaced-{stamp}")
    return 0


def _licence(args) -> int:
    config = settings()

    if args.file:
        source = Path(args.file)
        if not source.is_file():
            print(f"No file at {source}", file=sys.stderr)
            return 1
        try:
            installed = licensing.verify(source.read_text(encoding="utf-8"))
        except LicenceInvalid as exc:
            print(f"That licence was refused: {exc}", file=sys.stderr)
            return 1

        config.licence_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"Installed the licence for {installed.customer}")

    status = licensing.load(config.licence_path)
    if not status.licensed:
        print(f"Not licensed: {status.reason}", file=sys.stderr)
        return 1

    entry = status.licence
    print(f"Licensed to   {entry.customer}")
    print(f"  licence     {entry.licence_id} ({entry.edition})")
    print(f"  seats       {entry.seats}")
    print(f"  expires     {entry.expires.isoformat()} ({entry.days_remaining} days)")
    print(f"  features    {', '.join(sorted(entry.features)) or 'none'}")

    with session_scope() as session:
        active = session.query(User).filter(User.is_active.is_(True)).count()
    overage = licensing.check_seats(status, active)
    if overage:
        print(f"  ATTENTION   {overage}")
    if status.warning:
        print(f"  ATTENTION   {status.warning}")
    if licensing.is_development_build():
        print("  NOTE        this is a development build; licence checks are not enforced")
    return 0


def _doctor(args) -> int:
    """Check what an installation needs and say plainly what is wrong."""
    config = settings()
    problems: list[str] = []
    notes: list[str] = []

    print(f"LedgerIQ {__version__}")
    print(f"  storage      {config.storage_dir}")
    print(f"  database     {config.resolved_database_url}")

    try:
        with session_scope() as session:
            users = session.query(User).count()
            engagements = session.query(Engagement).count()
            admins = session.query(User).filter(
                User.org_role == OrgRole.ADMIN.value, User.is_active.is_(True)
            ).count()
        print(f"  users        {users} ({admins} administrator(s))")
        print(f"  engagements  {engagements}")
        if not users:
            notes.append("no accounts yet; run 'ledgeriq bootstrap'")
        elif not admins:
            problems.append("no active administrator; run 'ledgeriq reset-password'")
    except Exception as exc:  # noqa: BLE001 - reporting the failure is the point
        problems.append(f"the database is unreadable: {exc}")

    # Imported directly rather than by name. A dynamic __import__ is invisible
    # to the bundler, so the frozen build reported both of these as missing
    # modules while the application itself used them perfectly well.
    for label, loader, argument in (
        ("taxonomy", load_taxonomy, config.taxonomy),
        ("tax rates", load_rates, config.jurisdiction),
    ):
        try:
            print(f"  {label:12s} {loader(argument).version}")
        except Exception as exc:  # noqa: BLE001 - reporting the failure is the point
            problems.append(f"{label} {argument!r} could not be loaded: {exc}")

    for directory in (config.storage_dir, config.uploads_dir, config.exports_dir, config.logs_dir):
        if not directory.exists():
            problems.append(f"{directory} does not exist")
        elif not _writable(directory):
            problems.append(f"{directory} is not writable")

    free = shutil.disk_usage(config.storage_dir).free / 1024 / 1024 / 1024
    print(f"  disk free    {free:.1f} GB")
    if free < 1:
        problems.append("less than 1 GB of disk remains")

    status = licensing.load(config.licence_path)
    print(f"  licence      {status.customer or 'not installed'}")
    if not status.licensed:
        problems.append(f"not licensed: {status.reason}")
    elif status.warning:
        notes.append(status.warning)
    if licensing.is_development_build():
        notes.append("development build: the licence key has not been replaced")

    if config.allow_vision:
        try:
            import torch  # noqa: F401

            notes.append("vision extras installed")
        except ImportError:
            notes.append(
                "vision is enabled but torch is not installed; scans will be refused. "
                "Install with: pip install -e '.[vision]'"
            )

    print()
    for note in notes:
        print(f"  note: {note}")
    for problem in problems:
        print(f"  PROBLEM: {problem}", file=sys.stderr)

    print("\nNo problems found." if not problems else f"\n{len(problems)} problem(s) found.")
    return 1 if problems else 0


def _support_bundle(args) -> int:
    """Logs and configuration, with nothing client-identifying in them.

    Explicitly not included: the database, uploaded documents, or exports.
    Those contain client financial data, and a support bundle gets emailed.
    """
    config = settings()
    destination = Path(args.destination)
    if destination.is_dir():
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        destination = destination / f"ledgeriq-support-{stamp}.tar.gz"
    destination.parent.mkdir(parents=True, exist_ok=True)

    summary = {
        "version": __version__,
        "collected_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python": sys.version,
        "platform": sys.platform,
        "settings": {
            "taxonomy": config.taxonomy,
            "jurisdiction": config.jurisdiction,
            "allow_vision": config.allow_vision,
            "vision_model": config.vision_model,
            "semantic_matching": config.semantic_matching,
            "database": "sqlite" if "sqlite" in config.resolved_database_url else "other",
        },
    }

    with tempfile.TemporaryDirectory() as scratch:
        info = Path(scratch) / "installation.json"
        info.write_text(json.dumps(summary, indent=2), encoding="utf-8")

        with tarfile.open(destination, "w:gz") as archive:
            archive.add(info, arcname="installation.json")
            for entry in sorted(config.logs_dir.glob("ledgeriq.log*")):
                archive.add(entry, arcname=f"logs/{entry.name}")

    print(f"Wrote {destination}")
    print("Contains logs and configuration only -- no client data, no database.")
    return 0


def _writable(directory: Path) -> bool:
    probe = directory / ".write-test"
    try:
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
    except OSError:
        return False
    return True


if __name__ == "__main__":
    raise SystemExit(main())

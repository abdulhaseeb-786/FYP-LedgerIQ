"""Where things live, from source and from a frozen build.

Two separate questions, and getting either wrong is silent rather than loud.

*Reference data* -- the taxonomy and the tax rate tables -- ships with the
application. From source it sits next to the package; frozen, PyInstaller
unpacks it beside the executable and ``sys._MEIPASS`` points at it. Deriving
the path from ``__file__`` works from source and quietly finds nothing when
frozen, which shows up as a taxonomy that loads with no lines in it.

*Storage* -- the database, uploads, exports, logs -- belongs to the user and
must outlive the application. From source, keeping it in the project directory
is convenient. Frozen, that directory is a temporary extraction that is deleted
on exit, so it goes to the platform's application data directory instead. A
year of signed engagements disappearing on upgrade is not a recoverable
mistake.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APPLICATION = "LedgerIQ"

# The product was called "LedgerIQ" up to and including 1.0.0, and the
# storage directory took its name from that. Renaming the constant alone would
# point an existing installation at an empty folder and silently lose a year of
# engagements -- so the old directory is still adopted when it is the one that
# exists. Nothing is moved: a rename that fails halfway is worse than a folder
# with a dated name.
LEGACY_APPLICATION = "LedgerIQ Studio"


def is_frozen() -> bool:
    return getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")


def bundled_data() -> Path:
    """The reference data shipped with this build."""
    if is_frozen():
        return Path(sys._MEIPASS) / "data"
    return Path(__file__).resolve().parents[1] / "data"


def default_storage() -> Path:
    """Where a fresh installation keeps its data.

    Overridden by ``LEDGERIQ_STORAGE_DIR``, which is how a firm points several
    machines at a shared folder or moves an installation to another drive.
    """
    override = os.environ.get("LEDGERIQ_STORAGE_DIR")
    if override:
        return Path(override).expanduser()

    if not is_frozen():
        # Running from a checkout: keep everything with the project.
        return Path(__file__).resolve().parents[1] / "storage"

    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
        return _existing(Path(base) / APPLICATION, Path(base) / LEGACY_APPLICATION)
    if sys.platform == "darwin":
        support = Path.home() / "Library" / "Application Support"
        return _existing(support / APPLICATION, support / LEGACY_APPLICATION)

    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return _existing(Path(base) / "ledgeriq", Path(base) / "ledgeriq")


def _existing(current: Path, legacy: Path) -> Path:
    """The new location, unless only the old one is there.

    An installation that predates the rename keeps working and keeps its data.
    A fresh installation gets the new name. An installation that somehow has
    both prefers the new one, which is the one this build writes to.
    """
    if not current.exists() and legacy.exists():
        return legacy
    return current

"""Accepting a file from outside.

An uploaded document is hostile input. It arrives named by whoever sent it,
typed by whoever sent it, and sized by whoever sent it, and every one of those
is a lie until checked. The checks here are ordered cheapest first so that an
obviously bad file is rejected before anything expensive touches it.

What is defended against, and why each one matters here specifically:

* **Path traversal.** The filename is stored and used to build a path. A name
  of ``../../../../Windows/System32/drivers/etc/hosts`` must not be able to
  write there.
* **Type spoofing.** A ``.csv`` extension on a PDF, or worse, an executable.
  The magic bytes decide what the file is; the extension only decides whether
  we are willing to look.
* **Decompression bombs.** ``.xlsx`` is a zip archive. A 40 KB file can declare
  10 GB of uncompressed XML, and openpyxl will attempt it. The declared sizes
  are inspected before the archive is opened.
* **Zip path traversal.** An entry inside the archive named ``../evil`` is not
  a problem for openpyxl specifically, but the archive is inspected anyway
  because the cost is one loop and the failure mode is arbitrary file write.
* **Oversized documents.** A 4 GB PDF would be copied twice on a machine with
  8 GB of RAM.

None of this makes an untrusted document safe to execute. It makes it safe to
*parse*, which is all this application ever does with one.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .errors import MaliciousDocument, UnsupportedDocument
from .limits import LIMITS, Limits

# Extensions the pipeline has a backend for. Anything else is refused by name
# before its content is examined, because reading an unknown format is exactly
# the sort of surface this avoids having.
ALLOWED_SUFFIXES = frozenset(
    {".csv", ".xlsx", ".xlsm", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
)

# Leading bytes that identify a format regardless of what it is called.
_SIGNATURES: tuple[tuple[bytes, frozenset[str]], ...] = (
    (b"%PDF-", frozenset({".pdf"})),
    (b"PK\x03\x04", frozenset({".xlsx", ".xlsm"})),
    (b"\x89PNG\r\n\x1a\n", frozenset({".png"})),
    (b"\xff\xd8\xff", frozenset({".jpg", ".jpeg"})),
    (b"II*\x00", frozenset({".tif", ".tiff"})),
    (b"MM\x00*", frozenset({".tif", ".tiff"})),
)

# Signatures that must never be accepted whatever they are called.
_EXECUTABLE = (
    (b"MZ", "a Windows executable"),
    (b"\x7fELF", "a Linux executable"),
    (b"\xca\xfe\xba\xbe", "a Java class file or Mach-O binary"),
    (b"#!", "a script"),
)

# Windows reserves these regardless of extension; a file called CON.csv cannot
# be created and the failure is confusing rather than informative.
_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{n}" for n in range(1, 10)}
    | {f"lpt{n}" for n in range(1, 10)}
)

_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True, slots=True)
class Accepted:
    """A file that has passed every check, with what was learned about it."""

    filename: str  # sanitised, safe to join to a path
    original_name: str
    suffix: str
    size: int
    detected: str  # what the magic bytes said it was


def safe_filename(name: str, limits: Limits = LIMITS) -> str:
    """Reduce a supplied name to something safe to put on the file system.

    Deliberately aggressive. The stored name is an implementation detail -- the
    name shown to the user is kept separately in the database -- so mangling it
    costs nothing and guessing wrong could cost a file outside the storage
    directory.
    """
    # Normalise first: a decomposed character can hide a separator from a naive
    # check and reappear once the file system composes it.
    name = unicodedata.normalize("NFKC", name or "")

    # Take the last component only. This alone defeats traversal, but the
    # separator strip below is kept as well because Path parsing differs
    # between platforms and this code runs on both.
    name = name.replace("\\", "/").split("/")[-1]
    name = _UNSAFE_CHARS.sub("_", name).strip(" .")

    stem, dot, suffix = name.rpartition(".")
    if not dot:
        stem, suffix = name, ""
    if stem.lower() in _RESERVED_NAMES:
        stem = f"file_{stem}"
    if not stem:
        stem = "document"

    suffix = suffix.lower()[:16]
    stem = stem[: max(limits.max_filename_length - len(suffix) - 1, 1)]
    return f"{stem}.{suffix}" if suffix else stem


def accept(path: Path, original_name: str, limits: Limits = LIMITS) -> Accepted:
    """Validate a file that has already been written to disk.

    Raises rather than returning a verdict: there is no useful partial success
    here, and a caller that forgets to check a boolean opens the hole.
    """
    if not path.is_file():
        raise UnsupportedDocument(original_name, "the upload did not arrive as a file")

    size = path.stat().st_size
    if size == 0:
        raise UnsupportedDocument(original_name, "the file is empty")
    if size > limits.max_upload_bytes:
        raise MaliciousDocument(
            original_name,
            f"{size / 1024 / 1024:.0f} MB exceeds the "
            f"{limits.max_upload_bytes / 1024 / 1024:.0f} MB limit",
        )

    cleaned = safe_filename(original_name, limits)
    suffix = Path(cleaned).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise UnsupportedDocument(
            original_name,
            f"{suffix or 'a file with no extension'} is not supported; "
            f"accepted types are {', '.join(sorted(ALLOWED_SUFFIXES))}",
        )

    with path.open("rb") as handle:
        head = handle.read(8192)

    for signature, description in _EXECUTABLE:
        if head.startswith(signature):
            raise MaliciousDocument(original_name, f"the contents are {description}")

    detected = _detect(head, suffix)
    if suffix in (".xlsx", ".xlsm"):
        _inspect_archive(path, original_name, limits)
    elif suffix == ".csv":
        _inspect_text(head, original_name)

    return Accepted(
        filename=cleaned,
        original_name=original_name,
        suffix=suffix,
        size=size,
        detected=detected,
    )


def _detect(head: bytes, suffix: str) -> str:
    """Identify by content, and refuse when content and extension disagree."""
    for signature, suffixes in _SIGNATURES:
        if head.startswith(signature):
            if suffix not in suffixes:
                raise MaliciousDocument(
                    suffix,
                    f"the file is named {suffix} but its contents are "
                    f"{'/'.join(sorted(suffixes))}",
                )
            return "/".join(sorted(suffixes))

    # CSV has no signature. Everything else should have matched by now.
    if suffix == ".csv":
        return ".csv"
    raise MaliciousDocument(
        suffix, f"the contents do not look like {suffix}"
    )


def _inspect_archive(path: Path, original_name: str, limits: Limits) -> None:
    """Refuse decompression bombs and archives with unsafe entry names."""
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if not entries:
                raise MaliciousDocument(original_name, "the workbook archive is empty")

            declared = sum(entry.file_size for entry in entries)
            compressed = sum(entry.compress_size for entry in entries) or 1

            if declared > limits.max_archive_bytes:
                raise MaliciousDocument(
                    original_name,
                    f"the workbook expands to {declared / 1024 / 1024:.0f} MB, "
                    "which is far beyond any real spreadsheet",
                )
            if declared / compressed > limits.max_archive_ratio:
                raise MaliciousDocument(
                    original_name,
                    f"the workbook expands {declared / compressed:.0f} times, "
                    "which is characteristic of a decompression bomb",
                )
            for entry in entries:
                name = entry.filename.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/"):
                    raise MaliciousDocument(
                        original_name, f"the archive contains an unsafe path: {name}"
                    )
    except zipfile.BadZipFile as exc:
        raise MaliciousDocument(original_name, "the workbook is corrupt") from exc


def _inspect_text(head: bytes, original_name: str) -> None:
    """A CSV is text. A file full of NUL bytes is something else wearing a hat."""
    if b"\x00" in head:
        raise MaliciousDocument(
            original_name, "the file is named .csv but contains binary data"
        )
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        # Latin-1 and Windows-1252 exports are common and legitimate; only a
        # file that decodes as nothing at all is rejected.
        try:
            head.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise MaliciousDocument(
                original_name, "the file is not readable as text in any expected encoding"
            ) from exc


def within(root: Path, candidate: Path | str) -> Path:
    """Resolve ``candidate`` and prove it is inside ``root``.

    Belt and braces over ``safe_filename``: symlinks, junctions and case-folding
    on Windows all mean a name that looked safe can still resolve outside.
    """
    root = Path(root).resolve()
    candidate = Path(candidate)
    resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    if not resolved.is_relative_to(root):
        raise MaliciousDocument(str(candidate), "the path escapes the storage directory")
    return resolved

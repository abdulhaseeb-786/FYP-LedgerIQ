"""Hostile input.

Every case here is something a real upload endpoint receives eventually,
whether from an attacker or from a finance system with a creative export.
"""

import io
import zipfile

import pytest

from ledgeriq.errors import MaliciousDocument, UnsupportedDocument
from ledgeriq.limits import LIMITS
from ledgeriq.safety import accept, safe_filename, within

PDF = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
CSV = b"Code,Account,Debit,Credit\r\n1010,Cash,100.00,\r\n"


def write(tmp_path, name, payload):
    path = tmp_path / "upload.bin"
    path.write_bytes(payload)
    return path, name


def xlsx(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


MINIMAL_XLSX = xlsx(
    {
        "[Content_Types].xml": b"<Types/>",
        "xl/workbook.xml": b"<workbook/>",
        "xl/worksheets/sheet1.xml": b"<worksheet/>",
    }
)


# --- Filenames --------------------------------------------------------------


@pytest.mark.parametrize(
    "supplied",
    [
        "../../../../etc/passwd",
        "..\\..\\..\\Windows\\System32\\config\\sam",
        "/etc/shadow",
        "C:\\Windows\\notepad.exe",
        "....//....//secret.csv",
    ],
)
def test_traversal_is_reduced_to_a_bare_name(supplied):
    cleaned = safe_filename(supplied)
    assert "/" not in cleaned
    assert "\\" not in cleaned
    assert not cleaned.startswith(".")


@pytest.mark.parametrize("supplied", ["CON.csv", "aux.csv", "COM1.csv", "lpt9.csv"])
def test_windows_reserved_names_are_renamed(supplied):
    assert safe_filename(supplied).lower().startswith("file_")


def test_control_characters_and_nulls_are_stripped():
    assert "\x00" not in safe_filename("tb\x00.csv")
    assert safe_filename('a<b>c:d"e|f?g*h.csv').count("_") == 7


def test_an_absurdly_long_name_is_truncated_but_keeps_its_extension():
    cleaned = safe_filename("x" * 5000 + ".xlsx")
    assert len(cleaned) <= LIMITS.max_filename_length
    assert cleaned.endswith(".xlsx")


def test_a_name_that_is_only_punctuation_still_yields_something_usable():
    assert safe_filename("...").startswith("document")
    assert safe_filename("") == "document"


def test_unicode_lookalikes_are_normalised():
    # Fullwidth solidus normalises to a separator and must not survive.
    assert "/" not in safe_filename("a\uff0f..\uff0fb.csv")


def test_paths_outside_the_storage_root_are_refused(tmp_path):
    root = tmp_path / "storage"
    root.mkdir()
    assert within(root, "engagement/tb.csv").is_relative_to(root.resolve())
    with pytest.raises(MaliciousDocument):
        within(root, tmp_path / "elsewhere.csv")


# --- Size -------------------------------------------------------------------


def test_an_empty_file_is_refused(tmp_path):
    path, name = write(tmp_path, "tb.csv", b"")
    with pytest.raises(UnsupportedDocument, match="empty"):
        accept(path, name)


def test_a_file_over_the_size_limit_is_refused(tmp_path):
    from dataclasses import replace

    tiny = replace(LIMITS, max_upload_bytes=32)
    path, name = write(tmp_path, "tb.csv", CSV * 10)
    with pytest.raises(MaliciousDocument, match="exceeds"):
        accept(path, name, tiny)


# --- Type ------------------------------------------------------------------


def test_an_unsupported_extension_is_refused(tmp_path):
    path, name = write(tmp_path, "ledger.exe", b"MZ\x90\x00")
    with pytest.raises(UnsupportedDocument, match="not supported"):
        accept(path, name)


@pytest.mark.parametrize(
    "payload,described",
    [
        (b"MZ\x90\x00" + b"\x00" * 64, "Windows executable"),
        (b"\x7fELF\x02\x01\x01\x00", "Linux executable"),
        (b"#!/bin/sh\nrm -rf /\n", "script"),
    ],
)
def test_an_executable_wearing_a_csv_extension_is_refused(tmp_path, payload, described):
    path, name = write(tmp_path, "trial-balance.csv", payload)
    with pytest.raises(MaliciousDocument) as caught:
        accept(path, name)
    assert described in caught.value.detail


def test_a_pdf_renamed_to_csv_is_refused(tmp_path):
    path, name = write(tmp_path, "trial-balance.csv", PDF)
    with pytest.raises(MaliciousDocument, match="binary|not readable|contents"):
        accept(path, name)


def test_a_png_renamed_to_pdf_is_refused(tmp_path):
    path, name = write(tmp_path, "scan.pdf", PNG)
    with pytest.raises(MaliciousDocument, match="named"):
        accept(path, name)


def test_a_genuine_pdf_is_accepted(tmp_path):
    path, name = write(tmp_path, "scan.pdf", PDF + b"\n%%EOF\n")
    assert accept(path, name).suffix == ".pdf"


def test_a_genuine_csv_is_accepted(tmp_path):
    path, name = write(tmp_path, "trial balance (final).csv", CSV)
    accepted = accept(path, name)
    assert accepted.suffix == ".csv"
    assert "/" not in accepted.filename
    assert accepted.original_name == "trial balance (final).csv"


def test_a_windows_1252_csv_is_accepted(tmp_path):
    # Exports from older accounting packages are rarely UTF-8.
    path, name = write(tmp_path, "tb.csv", "Code,Café Sundries,100.00\r\n".encode("cp1252"))
    assert accept(path, name).suffix == ".csv"


# --- Archives ---------------------------------------------------------------


def test_a_valid_workbook_is_accepted(tmp_path):
    path, name = write(tmp_path, "tb.xlsx", MINIMAL_XLSX)
    assert accept(path, name).suffix == ".xlsx"


def test_a_decompression_bomb_is_refused(tmp_path):
    # 50 MB of zeros compresses to a few kilobytes: a ratio no real workbook has.
    bomb = xlsx({"[Content_Types].xml": b"<Types/>", "xl/big.xml": b"\x00" * (50 * 1024 * 1024)})
    path, name = write(tmp_path, "tb.xlsx", bomb)
    with pytest.raises(MaliciousDocument, match="decompression bomb|expands"):
        accept(path, name)


def test_an_archive_entry_that_escapes_is_refused(tmp_path):
    evil = xlsx({"[Content_Types].xml": b"<Types/>", "../../evil.xml": b"<x/>"})
    path, name = write(tmp_path, "tb.xlsx", evil)
    with pytest.raises(MaliciousDocument, match="unsafe path"):
        accept(path, name)


def test_an_absolute_archive_entry_is_refused(tmp_path):
    evil = xlsx({"[Content_Types].xml": b"<Types/>", "/etc/cron.d/x": b"<x/>"})
    path, name = write(tmp_path, "tb.xlsx", evil)
    with pytest.raises(MaliciousDocument, match="unsafe path"):
        accept(path, name)


def test_a_corrupt_workbook_is_refused_clearly(tmp_path):
    path, name = write(tmp_path, "tb.xlsx", b"PK\x03\x04" + b"garbage" * 100)
    with pytest.raises(MaliciousDocument, match="corrupt"):
        accept(path, name)


def test_an_empty_archive_is_refused(tmp_path):
    path, name = write(tmp_path, "tb.xlsx", xlsx({}))
    with pytest.raises(MaliciousDocument):
        accept(path, name)

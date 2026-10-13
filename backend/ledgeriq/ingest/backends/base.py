"""Backend contract and selection.

A document is read by whichever backend can read it best, cheapest first:

1. A PDF with a text layer is *already* digital. Running a vision model over it
   would be slower and strictly less accurate than reading the characters that
   are provably there. Most trial balances exported from accounting software
   land here.
2. A spreadsheet is read directly.
3. Only a scan or a photograph -- no text layer, or a text layer so sparse it
   is clearly an artefact -- goes to the vision model.

The ordering matters more than it sounds. It is the difference between the GPU
being busy on the two pages that need it and being busy on all forty.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol

from ..document import Document

log = logging.getLogger(__name__)

# Below this many characters per page a "text layer" is a scanning artefact --
# a stray watermark or a page number -- not an extractable document.
TEXT_LAYER_THRESHOLD = 40


class Backend(Protocol):
    name: str

    def can_read(self, path: Path) -> bool: ...

    def read(self, path: Path, document_id: str) -> Document: ...


class BackendUnavailable(RuntimeError):
    """Raised when a backend's dependencies or weights are not installed."""


def choose(path: Path, *, allow_vision: bool = True) -> Backend:
    from .pdf_text import PdfTextBackend
    from .spreadsheet import SpreadsheetBackend

    candidates: list[Backend] = [SpreadsheetBackend(), PdfTextBackend()]
    for backend in candidates:
        if backend.can_read(path):
            return backend

    if not allow_vision:
        raise BackendUnavailable(
            f"{path.name} has no text layer and the vision backend is disabled"
        )

    from .vision import VisionBackend

    return VisionBackend()

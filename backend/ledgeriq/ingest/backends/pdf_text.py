"""Reading a PDF that already knows what it says.

pdfplumber gives word-level bounding boxes straight from the content stream, so
the coordinates the re-scan loop needs are exact rather than predicted, and the
characters are the ones the producing application wrote.
"""

from __future__ import annotations

from pathlib import Path

import pdfplumber

from ..document import Document, Page, Word
from .base import TEXT_LAYER_THRESHOLD


class PdfTextBackend:
    name = "pdf-text"

    def can_read(self, path: Path) -> bool:
        if path.suffix.lower() != ".pdf":
            return False
        try:
            with pdfplumber.open(path) as pdf:
                sample = pdf.pages[: min(3, len(pdf.pages))]
                characters = sum(len(page.chars) for page in sample)
                return characters >= TEXT_LAYER_THRESHOLD * len(sample)
        except Exception:  # noqa: BLE001 - an unreadable PDF is simply not ours
            return False

    def read(self, path: Path, document_id: str) -> Document:
        document = Document(
            document_id=document_id, source_path=str(path), backend=self.name
        )
        with pdfplumber.open(path) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                words = [
                    Word(
                        text=word["text"],
                        bbox=(word["x0"], word["top"], word["x1"], word["bottom"]),
                        # Characters lifted from the content stream are not a
                        # prediction, so there is nothing to be uncertain about.
                        confidence=1.0,
                    )
                    for word in page.extract_words(
                        keep_blank_chars=False, use_text_flow=False
                    )
                ]
                document.pages.append(
                    Page(
                        number=number,
                        width=page.width,
                        height=page.height,
                        words=words,
                        rasterised=False,
                    )
                )
        return document

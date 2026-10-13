"""Module 7 -- the quantised vision backend.

Runs a small open-weight vision-language model locally in 4-bit. Nothing leaves
the machine, which is the whole point: an unredacted client ledger cannot be
posted to a hosted API without breaching the engagement's confidentiality terms.

Two things about this file are deliberate.

First, the checkpoint is configuration, not code. Small OCR-specialised
vision models are published, renamed and withdrawn on a timescale shorter than
an academic year, and hard-coding one is how a project stops running the week
before a demonstration. Set ``LEDGERIQ_VISION_MODEL`` to whatever is actually
on disk.

Second, the model is asked for grounded output -- text *with* boxes -- and the
parser accepts either that or plain text. A model that cannot ground its output
still produces usable characters; it just costs the reviewer the ability to
click a figure and see the pixels it came from, so the pipeline records that
degradation rather than pretending the coordinates are real.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from ..document import Document, Page, Word
from .base import BackendUnavailable

log = logging.getLogger(__name__)

DEFAULT_MODEL = os.environ.get("LEDGERIQ_VISION_MODEL", "echo840/MonkeyOCR")

# 4-bit weights for a sub-billion-parameter model sit around 0.6 GB; the rest of
# the budget is activations and the KV cache for a long structured output.
VRAM_BUDGET_GB = 2.2

# Render at 200 DPI. Below about 150 the thin strokes in a 8 point ledger font
# start to disappear; above 250 the tiles stop fitting in the budget without
# buying accuracy back.
RENDER_DPI = 200

PROMPT = (
    "Read this financial document. Return one JSON object per line, no other text, "
    'in the form {"text": "...", "bbox": [x0, y0, x1, y1], "confidence": 0.0-1.0}. '
    "Preserve numbers exactly as printed, including parentheses for negatives and "
    "dashes for nil. Do not compute or correct any total."
)

_JSON_LINE = re.compile(r"\{[^{}]*\}")


@dataclass(slots=True)
class VisionConfig:
    model_id: str = DEFAULT_MODEL
    device: str = "cuda"
    dpi: int = RENDER_DPI
    max_new_tokens: int = 2048
    # Pages are tiled so a dense A4 ledger does not have to be resolved in one
    # forward pass on a 4 GB card.
    tile_height: int = 1024
    tile_overlap: int = 96


class VisionBackend:
    name = "vision"

    def __init__(self, config: VisionConfig | None = None):
        self.config = config or VisionConfig()
        self._model = None
        self._processor = None
        self._rapid_ocr = None

    def can_read(self, path: Path) -> bool:
        return path.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff")

    def read(self, path: Path, document_id: str) -> Document:
        self._load()
        document = Document(
            document_id=document_id, source_path=str(path), backend=self.name
        )
        for number, image in enumerate(_render(path, self.config.dpi), start=1):
            words = []
            for tile, offset in _tiles(image, self.config):
                words.extend(_shift(self._read_tile(tile), offset))
            document.pages.append(
                Page(
                    number=number,
                    width=float(image.width),
                    height=float(image.height),
                    words=_deduplicate(words),
                    rasterised=True,
                )
            )
        return document

    def _load(self) -> None:
        if self._model is not None or self._rapid_ocr is not None:
            return

        # 1. Try quantised Vision-Language Model if CUDA available
        try:
            import torch
            from transformers import AutoModelForVision2Seq, AutoProcessor, BitsAndBytesConfig

            if torch.cuda.is_available():
                quantisation = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_compute_dtype=torch.float16,
                )
                self._processor = AutoProcessor.from_pretrained(
                    self.config.model_id, trust_remote_code=True
                )
                self._model = AutoModelForVision2Seq.from_pretrained(
                    self.config.model_id,
                    quantization_config=quantisation,
                    device_map=self.config.device,
                    trust_remote_code=True,
                )
                self._model.eval()
                return
        except Exception:
            pass

        # 2. Fast CPU local fallback for PNG, JPG, and paper scans
        try:
            from rapidocr_onnxruntime import RapidOCR

            self._rapid_ocr = RapidOCR()
            return
        except Exception as exc:
            raise BackendUnavailable(
                f"No OCR backend available: {exc}. Install rapidocr_onnxruntime or configure torch."
            ) from exc

    def _read_tile(self, image) -> list[Word]:
        if self._rapid_ocr is not None:
            import numpy as np

            arr = np.array(image.convert("RGB"))
            result, _ = self._rapid_ocr(arr)
            if not result:
                return []
            words = []
            for dt_box, text, score in result:
                xs = [pt[0] for pt in dt_box]
                ys = [pt[1] for pt in dt_box]
                bbox = (float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
                words.append(Word(text=text.strip(), bbox=bbox, confidence=float(score)))
            return words

        import torch

        messages = [
            {
                "role": "user",
                "content": [{"type": "image"}, {"type": "text", "text": PROMPT}],
            }
        ]
        prompt = self._processor.apply_chat_template(messages, add_generation_prompt=True)
        inputs = self._processor(images=image, text=prompt, return_tensors="pt").to(
            self._model.device
        )
        with torch.inference_mode():
            generated = self._model.generate(
                **inputs,
                max_new_tokens=self.config.max_new_tokens,
                # Greedy. Sampling a financial figure is indefensible.
                do_sample=False,
            )
        decoded = self._processor.batch_decode(
            generated[:, inputs["input_ids"].shape[1] :], skip_special_tokens=True
        )[0]
        return parse_output(decoded, image.width, image.height)



def parse_output(raw: str, width: float, height: float) -> list[Word]:
    """Turn whatever the model said into words.

    Grounded JSON is used when present. Otherwise the text is kept and given a
    whole-line box, which the pipeline treats as unlocatable: still extractable,
    but the re-scan loop cannot crop it.
    """
    words: list[Word] = []
    for match in _JSON_LINE.finditer(raw):
        try:
            record = json.loads(match.group())
        except json.JSONDecodeError:
            continue
        text = str(record.get("text", "")).strip()
        if not text:
            continue
        box = record.get("bbox")
        bbox = _normalise_box(box, width, height) if box else (0.0, 0.0, width, height)
        words.append(
            Word(text=text, bbox=bbox, confidence=float(record.get("confidence", 0.5)))
        )

    if words:
        return words

    # No grounding at all. Preserve the reading order and mark the confidence
    # down so the localiser prefers to blame these cells over anchored ones.
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    step = height / max(len(lines), 1)
    return [
        Word(
            text=line,
            bbox=(0.0, index * step, width, (index + 1) * step),
            confidence=0.4,
        )
        for index, line in enumerate(lines)
    ]


def _normalise_box(box, width: float, height: float):
    x0, y0, x1, y1 = (float(v) for v in box)
    # Several checkpoints emit boxes on a 0-1000 normalised grid.
    if max(x1, y1) <= 1000 and width > 1000:
        x0, x1 = x0 / 1000 * width, x1 / 1000 * width
        y0, y1 = y0 / 1000 * height, y1 / 1000 * height
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _render(path: Path, dpi: int):
    if path.suffix.lower() != ".pdf":
        from PIL import Image

        yield Image.open(path).convert("RGB")
        return

    try:
        import fitz
    except ImportError as exc:
        raise BackendUnavailable(
            "rendering a scanned PDF needs PyMuPDF: pip install -e '.[vision]'"
        ) from exc

    from PIL import Image

    with fitz.open(path) as pdf:
        for page in pdf:
            pixmap = page.get_pixmap(dpi=dpi)
            yield Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def _tiles(image, config: VisionConfig):
    """Slice a tall page into overlapping horizontal bands.

    The overlap matters: a table row split exactly on a tile boundary would
    otherwise lose either its description or its figures.
    """
    if image.height <= config.tile_height:
        yield image, 0
        return

    step = config.tile_height - config.tile_overlap
    top = 0
    while top < image.height:
        bottom = min(top + config.tile_height, image.height)
        yield image.crop((0, top, image.width, bottom)), top
        if bottom >= image.height:
            break
        top += step


def _shift(words: list[Word], offset: int) -> list[Word]:
    if not offset:
        return words
    return [
        Word(
            text=word.text,
            bbox=(word.bbox[0], word.bbox[1] + offset, word.bbox[2], word.bbox[3] + offset),
            confidence=word.confidence,
        )
        for word in words
    ]


def _deduplicate(words: list[Word], tolerance: float = 6.0) -> list[Word]:
    """Drop the duplicates the tile overlap produces.

    Two reads of the same word will not agree to the pixel, so identity is
    "same text, boxes within a few points", and the more confident read wins.
    """
    kept: list[Word] = []
    for word in sorted(words, key=lambda w: -w.confidence):
        if any(
            other.text == word.text
            and abs(other.centre_x - word.centre_x) < tolerance
            and abs(other.centre_y - word.centre_y) < tolerance
            for other in kept
        ):
            continue
        kept.append(word)
    return sorted(kept, key=lambda w: (round(w.centre_y), w.x0))

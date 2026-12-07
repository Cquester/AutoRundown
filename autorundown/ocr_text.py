"""Machine-read text of a page's scanned figures ("OCR: " lines).

Old WIS manual pages (the W201 era) are scans: a page of pictures and no
text, so search found them by title only. `tools/wis_ocr.py` reads their
pictures and adds what it read to the page text, every line starting with
OCR_PREFIX -- so the words and component codes ("B10/6", "S31/1", "N6")
are search terms.

OCR is unverified (the user asked for it on 2026-12-07, reversing "no
OCR"): a misread digit must never become a value or vouch for a part
number. So the lines are only for finding a page. Every reader of values
leaves them out -- the answer model's passages (`query.format_passages`),
the part-number check (`query._check_part_numbers`), the Torque and
Capacities tabs (`search.value_lines`) -- and the page view hides them.
Each line carries the prefix, so a chunk boundary can never leave an OCR
line without it.
"""
from __future__ import annotations

import re

OCR_PREFIX = "OCR: "
MAX_LINE = 300          # chars of one OCR line (the chunker never splits a line)


def is_ocr_line(line: str) -> bool:
    return line.lstrip().startswith(OCR_PREFIX.rstrip())


def strip_ocr(text: str) -> str:
    """The text without its OCR lines (and without blank runs they leave)."""
    if OCR_PREFIX.rstrip() not in (text or ""):
        return text or ""
    kept = [l for l in text.split("\n") if not is_ocr_line(l)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")


def ocr_block(figures: list[tuple[str, str]]) -> str:
    """The OCR paragraphs for a page: one per figure that read as something,
    each line prefixed. `figures` is (image name, text) in page order."""
    paras = []
    for name, text in figures:
        lines = []
        for raw in (text or "").split("\n"):
            line = " ".join(raw.split())
            while len(line) > MAX_LINE:          # wrap at a space where there is one
                cut = line.rfind(" ", 0, MAX_LINE)
                cut = cut if cut > MAX_LINE // 2 else MAX_LINE
                lines.append(line[:cut].rstrip())
                line = line[cut:].lstrip()
            if line:
                lines.append(line)
        if lines:
            paras.append("\n".join([f"{OCR_PREFIX}[figure {name}]"]
                                   + [OCR_PREFIX + l for l in lines]))
    return "\n\n".join(paras)


# the importer's closing lines, in its order: an OCR block goes before them
_TAIL_STARTS = ("Diagram labels: ", "Job no.: ", "Figures: ")


def with_ocr(text: str, block: str) -> str:
    """The page text with `block` as its OCR paragraphs (replacing any it
    had), placed before the importer's closing "Diagram labels:" / "Job
    no.:" / "Figures:" paragraphs. An empty block removes the OCR."""
    paras = [p for p in strip_ocr(text).split("\n\n")]
    cut = len(paras)
    while cut > 0 and paras[cut - 1].startswith(_TAIL_STARTS):
        cut -= 1
    body = [p for p in paras[:cut] if p.strip()]
    out = body + ([block] if block else []) + paras[cut:]
    return "\n\n".join(out)

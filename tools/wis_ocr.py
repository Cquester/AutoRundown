"""Read the text off scanned WIS pages (OCR) and add it to an index, so the
words and component codes on them can be searched.

    python tools/wis_ocr.py run   --index index.db --doc-id mercedes-wis-virtualbox-en-201
    python tools/wis_ocr.py apply --index index.db --doc-id mercedes-wis-virtualbox-en-201          # dry run
    python tools/wis_ocr.py apply --index index.db --doc-id mercedes-wis-virtualbox-en-201 --apply

`run` reads each raster figure (PNG/JPEG/TIFF/GIF; never the SVG wiring
diagrams, whose labels are already text) of the chosen manuals' pages and
keeps what it read in a sidecar, `ocr.sqlite`, next to the images folder
(`<corpus>/ocr.sqlite`) -- never in the index, never in the repo (it is text
from Mercedes' manuals). It is resumable: a figure already read with the
same engine is skipped, so stop it any time. It pauses between figures
(`--sleep`) and reads one at a time: this PC has crashed under long heavy
I/O.

`apply` adds the sidecar's text to the pages as "OCR: " lines
(`autorundown/ocr_text.py` says why every line is marked, and what never
reads them), through `index.add_page`, so chunks and FTS stay right and a
second run changes nothing. It writes the index: stop the server first, or
run it when nobody is asking. The spend log, other manuals and EPC are not
touched. Copy `ocr.sqlite` to another machine's corpus to apply it there
without reading the figures again.

Engine: Tesseract if `tesseract` is on PATH (Windows: the UB Mannheim
installer; Ubuntu: `sudo apt install tesseract-ocr`), else RapidOCR if
`pip install rapidocr_onnxruntime` is done. `--engine` picks one. Neither is
an app dependency: this runs offline, by hand, like the extractor.

The user asked for this on 2026-12-07 ("run OCR / generate captions at index
time so component codes ... become searchable text"), reversing the earlier
"no OCR" decision for these scans.
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from autorundown import index  # noqa: E402
from autorundown.ocr_text import ocr_block, with_ocr  # noqa: E402

RASTER = {".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".bmp", ".webp"}
SIDECAR = "ocr.sqlite"
MIN_CHARS = 3           # less than this read off a figure is noise, not text


# --- engines --------------------------------------------------------------------

class Engine:
    name = "none"

    def read(self, path: Path) -> str:   # pragma: no cover - interface
        raise NotImplementedError


def _prepared(path: Path, tmp: Path) -> Path:
    """A greyscale copy at least ~2000 px tall: the 1-bit W201 scans are
    ~1460 px a page, and small print reads far better enlarged."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im.load()
        g = ImageOps.grayscale(im.convert("RGB") if im.mode in ("P", "RGBA", "LA", "1") else im)
    scale = 2000 / max(g.size) if max(g.size) < 2000 else 1.0
    if scale > 1:
        g = g.resize((round(g.width * scale), round(g.height * scale)), Image.LANCZOS)
    out = tmp / "ocr_input.png"
    g.save(out)
    return out


class Tesseract(Engine):
    name = "tesseract"

    def __init__(self, exe: str, psm: int):
        self.exe, self.psm = exe, psm
        v = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
        self.name = f"tesseract {(v.stdout or v.stderr).split()[1] if (v.stdout or v.stderr) else '?'} psm{psm}"

    def read(self, path: Path) -> str:
        r = subprocess.run([self.exe, str(path), "stdout", "-l", "eng", "--psm", str(self.psm)],
                           capture_output=True, text=True, encoding="utf-8", timeout=180,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise RuntimeError((r.stderr or "tesseract failed").strip()[:200])
        return r.stdout


class Rapid(Engine):
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        import importlib.metadata as md
        self.ocr = RapidOCR()
        self.name = f"rapidocr {md.version('rapidocr_onnxruntime')}"

    def read(self, path: Path) -> str:
        result, _ = self.ocr(str(path))
        rows: list[list] = []
        # boxes -> lines: a box joins the line whose middle it shares
        for box, text, _score in sorted(result or [], key=lambda b: (b[0][0][1], b[0][0][0])):
            top, bottom = box[0][1], box[2][1]
            mid = (top + bottom) / 2
            for row in rows:
                if row[0] <= mid <= row[1]:
                    row[2].append((box[0][0], text))
                    break
            else:
                rows.append([top, bottom, [(box[0][0], text)]])
        return "\n".join(" ".join(t for _, t in sorted(r[2])) for r in rows)


def pick_engine(which: str, psm: int) -> Engine:
    exe = shutil.which("tesseract")
    if which in ("auto", "tesseract") and exe:
        return Tesseract(exe, psm)
    if which in ("auto", "rapidocr"):
        try:
            return Rapid()
        except ImportError:
            pass
    raise SystemExit("No OCR engine: install Tesseract (tesseract on PATH) or "
                     "`pip install rapidocr_onnxruntime`, or pick one with --engine.")


# --- sidecar --------------------------------------------------------------------

def open_sidecar(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path)
    c.execute("""CREATE TABLE IF NOT EXISTS ocr(name TEXT PRIMARY KEY, engine TEXT,
                 text TEXT, read_at TEXT, error TEXT)""")
    return c


def _pages(conn, doc_ids: list[str]):
    marks = ",".join("?" for _ in doc_ids)
    return conn.execute(f"""SELECT p.*, v.file_path AS corpus FROM pages p
                            JOIN vehicles v ON v.doc_id = p.doc_id
                            WHERE p.doc_id IN ({marks}) AND p.images != ''
                            ORDER BY p.canonical_uid IS NOT NULL, p.doc_id, p.page_no""",
                        doc_ids).fetchall()


def raster_images(row) -> list[str]:
    return [i for i in (row["images"] or "").split("\n")
            if i and Path(i).suffix.lower() in RASTER and ".." not in i]


def corpus_of(rows) -> Path:
    corpora = {r["corpus"] for r in rows if r["corpus"]}
    if len(corpora) != 1:
        raise SystemExit(f"those manuals use {len(corpora)} corpora; pick doc-ids of one")
    return Path(corpora.pop())


def run(conn, doc_ids: list[str], engine: Engine, sleep: float, limit: int | None) -> int:
    rows = _pages(conn, doc_ids)
    if not rows:
        print("no pages with figures for those doc-ids")
        return 1
    corpus = corpus_of(rows)
    names = list(dict.fromkeys(n for r in rows for n in raster_images(r)))
    side = open_sidecar(corpus / SIDECAR)
    done = {n for (n,) in side.execute("SELECT name FROM ocr WHERE engine = ?", (engine.name,))}
    todo = [n for n in names if n not in done]
    print(f"{len(rows)} pages, {len(names)} raster figures; {len(done & set(names))} already "
          f"read with {engine.name}, {len(todo)} to read -> {corpus / SIDECAR}")
    if limit is not None:
        todo = todo[:limit]
    import tempfile
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        for i, name in enumerate(todo, 1):
            src = corpus / "images" / name
            text, err = "", None
            try:
                text = engine.read(_prepared(src, Path(tmp)))
            except Exception as e:          # one bad picture never stops the run
                err = f"{type(e).__name__}: {e}"[:300]
            side.execute("INSERT OR REPLACE INTO ocr VALUES (?, ?, ?, datetime('now'), ?)",
                         (name, engine.name, text, err))
            if i % 20 == 0 or i == len(todo):
                side.commit()
                rate = i / max(time.monotonic() - t0, 1e-6)
                print(f"  {i}/{len(todo)}  ({rate:.1f}/s)", flush=True)
            if sleep:
                time.sleep(sleep)
    side.commit()
    side.close()
    return 0


def page_record(row):
    """The PageRecord of an index row (as tools/wis_job_numbers.py)."""
    from autorundown.importers.base import PageRecord
    return PageRecord(
        doc_id=row["doc_id"], page_no=row["page_no"], file_path=row["file_path"],
        title=row["title"] or "",
        section_path=(row["section_path"] or "").split(" > ") if row["section_path"] else [],
        system=row["system"] or "", doc_type=row["doc_type"] or "manual",
        text=row["text"] or "",
        images=(row["images"] or "").split("\n") if row["images"] else [],
        links=(row["links"] or "").split("\n") if row["links"] else [],
        applicability=row["applicability"] or "this_vehicle",
        vehicle_types=row["vehicle_types"] or "", engines=row["engines"] or "",
        codes_only=row["codes_only"] or "", codes_except=row["codes_except"] or "")


def new_texts(rows, read: dict[str, str]) -> list:
    """(record, new text) for every page whose text changes."""
    out = []
    for row in rows:
        figs = [(n, read[n]) for n in raster_images(row)
                if len("".join((read.get(n) or "").split())) >= MIN_CHARS]
        new = with_ocr(row["text"] or "", ocr_block(figs))
        if new != (row["text"] or ""):
            rec = page_record(row)
            rec.text = new
            out.append(rec)
    return out


def apply(conn, doc_ids: list[str], write: bool) -> int:
    rows = _pages(conn, doc_ids)
    if not rows:
        print("no pages with figures for those doc-ids")
        return 1
    side_path = corpus_of(rows) / SIDECAR
    if not side_path.is_file():
        print(f"no {side_path}: run `wis_ocr.py run` first (or copy it there)")
        return 2
    side = sqlite3.connect(f"file:{side_path.as_posix()}?mode=ro", uri=True)
    # newest reading of each figure, whichever engine
    read = {n: t for n, t in side.execute(
        "SELECT name, text FROM ocr WHERE error IS NULL ORDER BY read_at")}
    side.close()
    changed = new_texts(rows, read)
    print(f"{len(rows)} pages with figures; {len(read)} figures read; {len(changed)} pages change")
    for rec in changed[:3]:
        first = next((l for l in rec.text.split("\n") if l.startswith("OCR: ") and "[figure" not in l), "")
        print(f"  {rec.doc_id} {rec.page_no}: {first[:100]}  ({rec.title[:40].strip()})")
    if not write:
        print("dry run: nothing written (add --apply)")
        return 0
    with conn:
        for rec in changed:
            index.add_page(conn, rec)
    print(f"written: {len(changed)} pages")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("run", "apply"))
    ap.add_argument("--index", required=True)
    ap.add_argument("--doc-id", action="append", required=True,
                    help="a manual's doc_id (repeat for its engine buckets, e.g. ...-e102)")
    ap.add_argument("--apply", action="store_true", help="apply: write (default: dry run)")
    ap.add_argument("--engine", default="auto", choices=("auto", "tesseract", "rapidocr"))
    ap.add_argument("--psm", type=int, default=11,
                    help="Tesseract page segmentation (11: sparse text, for diagrams and photos with labels)")
    ap.add_argument("--sleep", type=float, default=0.05, help="seconds between figures")
    ap.add_argument("--limit", type=int, help="read at most this many figures (a trial)")
    a = ap.parse_args(argv)
    if not Path(a.index).is_file():
        print(f"no index at {a.index}")
        return 2
    if a.step == "run":
        conn = sqlite3.connect(f"file:{Path(a.index).as_posix()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            return run(conn, a.doc_id, pick_engine(a.engine, a.psm), a.sleep, a.limit)
        finally:
            conn.close()
    conn = index.connect(a.index, setup=a.apply)
    try:
        return apply(conn, a.doc_id, a.apply)
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())

"""Scanned pages' OCR lines: searchable, never a value -- FREE, <2 s.

    python tests/test_ocr.py

Old WIS pages (the W201 era) are scans with no text: 83-500, the A/C
function description, is 26 pictures and nothing else. `tools/wis_ocr.py`
reads their pictures into a sidecar and adds the text as "OCR: " lines
(`autorundown/ocr_text.py`). OCR is unverified, so: the lines make a page
findable, and nothing that gives a value or vouches for a part number reads
them. No OCR engine is needed here: the sidecar is written by hand, as the
engine would.
"""
from __future__ import annotations

from _paths import ROOT  # noqa: F401  (puts the repo and tools/ on sys.path)
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

os.environ["AUTORUNDOWN_HOME"] = tempfile.mkdtemp(prefix="ar_ocr_")  # before importing autorundown

from autorundown import index, search  # noqa: E402
from autorundown.importers.base import PageRecord, VehicleRecord  # noqa: E402
from autorundown.ocr_text import ocr_block, strip_ocr, with_ocr  # noqa: E402
from autorundown.query import AnswerModel, _check_part_numbers, format_passages  # noqa: E402
import wis_ocr  # noqa: E402

fails = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global fails
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f" -- {detail}" if detail and not ok else ""))
    fails += not ok


PAGE = ("Applies to: MODEL 201; all variants\n\n[diagram: 5/411712.png]\n\n"
        "[diagram: 5/411713.png]\n\nJob no.: 83-500\n\nFigures: ra830050102000002p")
READ = {"5/411712.png": "H. Compressor cut-out\nPressure switch S31/1 opens at 2.0 bar\n"
                        "Control unit N6, terminal 7 to the clutch A 001 230 00 11",
        "5/411713.png": "  \n"}          # a photo that read as nothing

print("-- ocr_text --")
block = ocr_block(list(READ.items()))
check("every line is marked", all(l.startswith("OCR: ") for l in block.split("\n") if l), block)
check("a figure that read as nothing adds no paragraph", "411713" not in block)
new = with_ocr(PAGE, block)
check("goes before Job no. / Figures",
      new.index("OCR: ") < new.index("Job no.: ") < new.index("Figures: "), new)
check("the diagrams stay where they were", new.startswith(PAGE.split("\n\nJob no.")[0]))
check("applying twice changes nothing", with_ocr(new, block) == new)
check("strip_ocr gives back the page", strip_ocr(new) == PAGE, strip_ocr(new))
check("an empty block removes the OCR", with_ocr(new, "") == PAGE)
long = ocr_block([("a.png", "word " * 400)])
check("a long line is wrapped, each part marked",
      all(len(l) <= 310 and l.startswith("OCR: ") for l in long.split("\n")))

print("-- never a source --")
psg = [{"page_no": "49008839", "title": "0500 - General description", "section_path": "MODEL 201",
        "applicability": "this_vehicle", "body": new}]
fp = format_passages(psg)
check("the answer model is not shown OCR lines", "S31/1" not in fp and "OCR" not in fp, fp)
check("... but still sees the page and its diagrams", "[diagram: 5/411712.png]" in fp)
def clutch_answer() -> AnswerModel:
    return AnswerModel.model_validate({
        "found": True, "answer": "A 001 230 00 11 is the clutch.", "document_page": "49008839",
        "source_pages": ["49008839"], "specs": []})


a = clutch_answer()
dropped = _check_part_numbers(a, psg)
check("a part number only OCR read vouches for nothing",
      "A 001 230 00 11" not in a.answer and dropped, f"{a.answer} {dropped}")
a = clutch_answer()
printed = [dict(psg[0], body=PAGE + "\n\nClutch A 001 230 00 11")]
check("... the same number printed on the page still does",
      not _check_part_numbers(a, printed) and "A 001 230 00 11" in a.answer, a.answer)

print("-- tools/wis_ocr.py + search --")
with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp) / "index.db"
    conn = index.connect(db)
    wis, lemon = "mercedes-wis-virtualbox-en-201", "lemon-f150"
    index.upsert_vehicle(conn, VehicleRecord(doc_id=wis, source_name="mercedes-wis-virtualbox",
                                             file_path=tmp, model="W201 190"))
    index.upsert_vehicle(conn, VehicleRecord(doc_id=lemon, source_name="lemon", file_path=tmp))
    index.add_page(conn, PageRecord(
        doc_id=wis, page_no="49008839", file_path=tmp,
        title="0500 - General description and operation of air conditioning system",
        section_path=["MODEL 201", "all variants"], text=PAGE,
        images=["5/411712.png", "5/411713.png", "5/x.svg"]))
    index.add_page(conn, PageRecord(doc_id=lemon, page_no="7", file_path=tmp, title="A/C",
                                    text="[diagram: 5/411712.png]", images=["5/411712.png"]))
    conn.commit()
    usage = conn.execute("SELECT COUNT(*) FROM usage_log").fetchone()[0]
    rows = wis_ocr._pages(conn, [wis])
    check("only raster figures are read (never the SVG diagrams)",
          wis_ocr.raster_images(rows[0]) == ["5/411712.png", "5/411713.png"])
    conn.close()

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = wis_ocr.main(["apply", "--index", str(db), "--doc-id", wis])
    check("apply with no sidecar says so", rc == 2 and "run `wis_ocr.py run` first" in out.getvalue())

    side = wis_ocr.open_sidecar(Path(tmp) / wis_ocr.SIDECAR)
    side.executemany("INSERT INTO ocr VALUES (?, 'fake', ?, datetime('now'), NULL)", READ.items())
    side.commit()
    side.close()

    def hits(q):
        c = index.connect(db, setup=False)
        try:
            return [r[0] for r in c.execute(
                "SELECT p.page_no FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
                "JOIN pages p ON p.page_uid = c.page_uid WHERE chunks_fts MATCH ?",
                (search.build_match(q),))]
        finally:
            c.close()

    with contextlib.redirect_stdout(io.StringIO()):
        wis_ocr.main(["apply", "--index", str(db), "--doc-id", wis])
    check("dry run writes nothing", hits("S31/1") == [])
    with contextlib.redirect_stdout(io.StringIO()):
        rc = wis_ocr.main(["apply", "--index", str(db), "--doc-id", wis, "--apply"])
    check("apply: 'S31/1' finds the scanned page", rc == 0 and hits("S31/1") == ["49008839"],
          str(hits("S31/1")))
    check("apply: 'compressor cut-out' finds it too", "49008839" in hits("compressor cut-out"))
    conn = index.connect(db, setup=False)
    uid = f"{wis}:49008839"
    check("the Torque tab never shows an OCR line",
          search.value_lines(conn, uid, "torque", "pressure switch") == [] and
          not any("OCR" in l for l in search.value_lines(conn, uid, "capacity", "pressure")))
    lem = conn.execute("SELECT text FROM pages WHERE doc_id=?", (lemon,)).fetchone()[0]
    check("other manuals untouched", "OCR" not in lem)
    check("spend log untouched", conn.execute("SELECT COUNT(*) FROM usage_log").fetchone()[0] == usage)
    conn.close()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        wis_ocr.main(["apply", "--index", str(db), "--doc-id", wis, "--apply"])
    check("second run changes nothing", "0 pages change" in out.getvalue(), out.getvalue())

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)

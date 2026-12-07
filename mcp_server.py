"""AutoRundown for Claude: a read-only MCP server (stdio, or HTTP for claude.ai).

    claude mcp add autorundown -- python <repo>/mcp_server.py
    python mcp_server.py --http   # claude.ai custom connector; see "remote mode" below

Claude (Desktop or Code, on this PC) starts this; each tool asks the
*running* app's free routes on loopback (AUTORUNDOWN_URL, default
http://127.0.0.1:8756), so Claude gets what the web page shows: the vehicle
filter, WIS Validity lines, the car's column of a torque table, labour
ranking. Nothing here reads the index itself.

The app treats a loopback request as admin, so this sends GET only, to the
allow-list in ALLOWED (never /api/ask: no spend on the shop's keys; no
import, setting, key, account or VM route). A non-loopback address is
refused. The app's citation check (_verify_citations) runs only inside Ask,
so INSTRUCTIONS give Claude the same rules to follow. Needs `pip install
mcp` (requirements-dev.txt); not in the MSI.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
from typing import Any

DEFAULT_URL = "http://127.0.0.1:8756"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
# GET only, and only these routes (prefix + "/" or exact)
ALLOWED = ("/api/vehicles", "/api/search", "/api/page", "/api/manual/contents",
           "/api/values", "/api/fluids", "/api/wis/oil", "/api/wis/labour",
           "/api/wis/service", "/api/wis/bulletins", "/api/history")
# the one route that answers with bytes, not JSON: a picture of a page
# read_figure has just checked lists it (the app serves pictures only)
IMAGE_ROUTE = "/api/image"
MAX_CARS = 20
MAX_TEXT = 40_000      # a page's text sent to Claude, characters
MAX_IMAGE = 25_000_000  # bytes of one picture read from the app
FIGURE_PX = 1600       # long edge of a figure sent to Claude, by default
MAX_FIGURE_PX = 2400
SERVER_VERSION = "1.2.0"   # this MCP server's own version (not the app's)
TITLES = {
    "find_vehicle": "Find a vehicle",
    "search_manual": "Search the manuals",
    "read_page": "Read a manual page",
    "read_figure": "Look at a figure on a page",
    "manual_contents": "Manual contents",
    "job_values": "Torque and capacity values for a job",
    "fluids": "Fluids and capacities",
    "labour_times": "Labour times",
    "service_schedule": "Service schedule",
    "bulletins": "Service bulletins",
    "history": "Question history",
    "history_entry": "One stored question and answer",
}
BUSY_CALLS = 4         # tools asking the app at the same time
BUSY_WAIT = 30         # seconds a call waits for one of those slots

INSTRUCTIONS = """\
AutoRundown is this shop's own repair-manual library (Mercedes WIS/EPC,
LEMON manuals, folders). Every tool is free and read-only.

How to use it: find_vehicle first. It gives the car's doc_id and, per
variant, its index (`variant`) and `engine` value; a VIN also gives
`market`. Pass those as given to every other tool: the doc_id is always the
car's from find_vehicle, never a search hit's `filed_under` (that is only
where the page is kept; the car's doc_id still opens it). Values differ per
engine and model, so pick the variant whenever you know it.

Rules, the same ones the app's own answers follow:
- Answer only from pages these tools returned, and cite each value's page
  (doc_id + page_no). If the manual doesn't say, say "not found in the
  manual" -- never fill in a value from general knowledge.
- Give only the chosen car's values; a table row for another engine or
  model is not this car's.
- Never convert units; give the value as printed. Different units for the
  same fastener are one spec written twice, not a conflict.
- A part number must be one printed on a page you cite.
- Many older WIS pages are scans or diagrams: read_page then shows
  "[diagram: ...]" markers. Look at them with read_figure (zoom into a
  region to read small labels and terminal numbers). Text marked
  "Scanned text (OCR)" was machine-read: use it to find a page, then check
  any value against the figure before giving it.
"""


class AppError(Exception):
    """What to tell Claude: the app is down, or said no (its own words)."""


def check_url(url: str) -> str:
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or (u.hostname or "") not in LOOPBACK:
        raise SystemExit(f"AUTORUNDOWN_URL must be this PC's own address "
                         f"(127.0.0.1 / localhost), not {url!r}")
    return url.rstrip("/")


def _allowed(path: str) -> bool:
    return any(path == a or path.startswith(a + "/") for a in ALLOWED)


def _segment(x: Any) -> str:
    """One path segment from a tool argument (a doc_id, a page number): never
    a separator or a dot segment, so it can't reach another route."""
    t = str(x)
    if not t or t in (".", "..") or len(t) > 200 or any(c in t for c in "/\\?#%") \
            or any(ord(c) < 32 for c in t):
        raise AppError(f"not a valid id: {t!r}")
    return urllib.parse.quote(t, safe="")


# a whole value that is an absolute path of this machine (C:\..., \\server\...,
# /home/..., ~/...): never sent on, whatever its key
_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|~[\\/]|/(?:home|Users|root|mnt|media|"
                       r"opt|srv|var|tmp|etc|usr|run)/)")


def _strip_paths(x: Any) -> Any:
    """No folder of this PC's in a result: `file_path` keys, and any string
    value that is an absolute path."""
    if isinstance(x, dict):
        return {k: _strip_paths(v) for k, v in x.items()
                if k != "file_path" and not (isinstance(v, str) and _ABS_PATH.match(v))}
    if isinstance(x, list):
        return [_strip_paths(v) for v in x if not (isinstance(v, str) and _ABS_PATH.match(v))]
    return x


CONNECT_TIMEOUT = 3.0          # a dead app fails fast ...
READ_TIMEOUT = 45.0            # ... but a real search (1-4 s, more when cold) isn't cut off
RETRY_DELAYS = (0.5, 1.5, 3.0)  # app not answering: 4 tries over ~5 s, then the error
START_WAIT = 30.0              # after starting the app (Linux), how long to wait for it


class _Down(Exception):
    """No connection to the app (refused, or no answer to connect): retried."""


class _Dropped(Exception):
    """Connected, but the app closed it before answering: retried."""


class _Slow(Exception):
    """Connected and asked, but no answer within READ_TIMEOUT: not retried
    (the same search would be just as slow)."""


def _log(msg: str) -> None:
    """A line in the log (journal / Claude's MCP log). Never stdout: in
    stdio mode stdout is the protocol."""
    print(f"autorundown-mcp: {msg}", file=sys.stderr, flush=True)


def app_unit_enabled() -> bool:
    """Linux: is the app the systemd user service install.sh set up?"""
    import shutil
    import subprocess
    if not sys.platform.startswith("linux") or not shutil.which("systemctl"):
        return False
    try:
        r = subprocess.run(["systemctl", "--user", "is-enabled", "autorundown.service"],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() == "enabled"
    except (OSError, subprocess.SubprocessError):
        return False


def start_app() -> bool:
    """Start the app's systemd user service (Linux, install.sh's unit only).
    True if it was asked to start. Never on Windows: there the app is the
    tray app the user starts, and its absence is reported instead."""
    import subprocess
    if os.environ.get("AUTORUNDOWN_MCP_AUTOSTART", "1") == "0" or not app_unit_enabled():
        return False
    try:
        r = subprocess.run(["systemctl", "--user", "start", "autorundown.service"],
                           capture_output=True, text=True, timeout=20)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class AppClient:
    """GETs to the app on loopback, nothing else: no redirect followed (it
    would skip ALLOWED), no system proxy (http.client uses none)."""

    def __init__(self, base_url: str, timeout: float = READ_TIMEOUT,
                 connect_timeout: float = CONNECT_TIMEOUT, autostart: bool = False):
        self.base = check_url(base_url)
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self.autostart = autostart
        self._started_at = 0.0

    @property
    def port(self) -> int:
        u = urllib.parse.urlsplit(self.base)
        return u.port or (443 if u.scheme == "https" else 80)

    def up(self) -> bool:
        """Health check: does anything accept a connection on the app's port?"""
        import socket
        u = urllib.parse.urlsplit(self.base)
        try:
            socket.create_connection((u.hostname, self.port), self.connect_timeout).close()
            return True
        except OSError:
            return False

    def _once(self, target: str) -> tuple[int, str, bytes]:
        import http.client
        import socket
        u = urllib.parse.urlsplit(self.base)
        cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        conn = cls(u.hostname, self.port, timeout=self.connect_timeout)
        try:
            try:
                conn.connect()
            except OSError as e:
                raise _Down(type(e).__name__) from None
            conn.sock.settimeout(self.timeout)
            try:
                conn.request("GET", target, headers={"Accept": "application/json"})
                r = conn.getresponse()
                return r.status, r.reason, r.read()
            except (socket.timeout, TimeoutError):
                raise _Slow() from None
            except (http.client.RemoteDisconnected, ConnectionError, http.client.IncompleteRead) as e:
                raise _Dropped(type(e).__name__) from None
        finally:
            conn.close()

    def _fetch(self, target: str) -> tuple[int, str, bytes]:
        """One answer from the app: retried with backoff while it is down or
        drops the connection; on Linux the app's service is started once (at
        most once a minute) if it is still down."""
        import time
        last: Exception | None = None
        for delay in (0.0,) + RETRY_DELAYS:
            if delay:
                time.sleep(delay)
            try:
                return self._once(target)
            except (_Down, _Dropped) as e:
                last = e
        if isinstance(last, _Down) and self.autostart \
                and time.monotonic() - self._started_at > 60 and start_app():
            self._started_at = time.monotonic()
            _log("the app wasn't running: started autorundown.service")
            end = time.monotonic() + START_WAIT
            while time.monotonic() < end and not self.up():
                time.sleep(1)
            try:
                return self._once(target)
            except (_Down, _Dropped) as e:
                last = e
        raise last

    def get(self, route: str, *segments: Any, **params: Any) -> Any:
        """GET `route` (one of ALLOWED) + `segments`, each checked and quoted."""
        status, reason, body = self._get(route, ALLOWED, segments, params)
        try:
            return _strip_paths(json.loads(body.decode("utf-8")))
        except ValueError:
            raise AppError(f"AutoRundown sent something that isn't JSON for {route}") from None

    def get_image(self, doc_id: str, name: str) -> bytes:
        """A picture's bytes from IMAGE_ROUTE. `name` is the page's own
        relative image name ("5/411712.png"); each part is one checked segment."""
        parts = name.split("/")
        if not 1 <= len(parts) <= 6:
            raise AppError(f"not a figure name: {name!r}")
        _, _, body = self._get(IMAGE_ROUTE, (IMAGE_ROUTE,), [doc_id, *parts], {})
        if len(body) > MAX_IMAGE:
            raise AppError("that figure is too large to send")
        return body

    def _get(self, route: str, allowed: tuple[str, ...], segments, params) -> tuple[int, str, bytes]:
        import time
        if route not in allowed:
            raise AppError(f"not a route this server may use: {route}")
        path = "/".join([route] + [_segment(x) for x in segments])
        if not any(path == a or path.startswith(a + "/") for a in allowed):
            raise AppError(f"not a route this server may use: {path}")
        q = [(k, str(v).lower() if isinstance(v, bool) else str(v))
             for k, vals in params.items() if vals is not None
             for v in (vals if isinstance(vals, (list, tuple)) else [vals])]
        target = path + ("?" + urllib.parse.urlencode(q) if q else "")
        t0 = time.monotonic()
        try:
            status, reason, body = self._fetch(target)
        except _Down:
            msg = (f"AutoRundown isn't running at {self.base} (no connection after "
                   f"{len(RETRY_DELAYS) + 1} tries over ~{sum(RETRY_DELAYS):.0f} s). "
                   + ("Start it: systemctl --user start autorundown"
                      if sys.platform.startswith("linux") else "Start it from the Start menu."))
            _log(f"{route} failed after {time.monotonic() - t0:.1f} s: not running")
            raise AppError(msg) from None
        except _Dropped as e:
            _log(f"{route} failed after {time.monotonic() - t0:.1f} s: connection dropped ({e})")
            raise AppError(f"AutoRundown dropped the connection for {route} "
                           f"{len(RETRY_DELAYS) + 1} times -- try again shortly.") from None
        except _Slow:
            _log(f"{route} timed out after {time.monotonic() - t0:.1f} s")
            raise AppError(f"AutoRundown didn't answer {route} within {self.timeout:.0f} s "
                           "-- try a narrower search.") from None
        if 300 <= status < 400:
            raise AppError(f"AutoRundown said {status}: redirect refused")
        if status >= 400:
            try:
                detail = json.loads(body.decode("utf-8")).get("detail")
            except (ValueError, AttributeError):
                detail = None
            raise AppError(f"AutoRundown said {status}: {detail or reason}")
        return status, reason, body


# --- finding a car -----------------------------------------------------------

_VIN_VALUES = dict(zip("ABCDEFGHJKLMNPRSTUVWXYZ", [1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 3, 4, 5,
                                                   7, 9, 2, 3, 4, 5, 6, 7, 8, 9]))
_VIN_WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]


def vin_check_ok(vin: str) -> bool:
    """ISO 3779 check digit (position 9), as the page's vinCheck."""
    total = sum((int(c) if c.isdigit() else _VIN_VALUES.get(c, -999)) * w
                for c, w in zip(vin, _VIN_WEIGHTS))
    if total < 0:
        return False
    d = total % 11
    return vin[8] == ("X" if d == 10 else str(d))


def _variants(v: dict) -> list[dict]:
    try:
        return json.loads(v.get("variants") or "[]")
    except ValueError:
        return []


def _families(y: dict, bms: list[str] | None = None) -> str:
    """The `engine` value the other tools take: engine families, as the
    page's engineSel sends ("112", "272,276"). With `bms`, only those
    Baumuster's engines (engine_by_bm, the page's famsOf): a variant's
    Baumuster can have different engines (E 320: 210.055 M104, 210.065 M112)."""
    if bms:
        engines = [e for b in bms for e in (y.get("engine_by_bm") or {}).get(b) or []]
    else:
        engines = y.get("engines") or []
    return ",".join(sorted({str(e)[:3] for e in engines if str(e)[:3].isdigit()}))


def _car(v: dict, only: dict[int, list[str] | None] | None = None, note: str = "",
         market: str | None = None) -> dict:
    """A car as the tools take it. `only`: variant index -> the Baumuster a
    VIN names (None: all of the variant's)."""
    vs = _variants(v)
    picks = only if only is not None else {n: None for n in range(len(vs))}
    variants = []
    for n, bms in picks.items():
        y = vs[n]
        row = {"variant": n, "name": y.get("name"), "engines": y.get("engines") or [],
               "baumuster": bms or y.get("baumuster") or []}
        fam = _families(y, bms)
        if fam:
            row["engine"] = fam
        variants.append(row)
    out = {"doc_id": v["doc_id"], "make": v.get("make"), "model": v.get("model"),
           "years": v.get("year_range"), "source": v.get("source_name"),
           "pages": v.get("indexed_pages"), "variants": variants}
    if market:
        out["market"] = market
    if note:
        out["note"] = note
    return out


def _cars(client: AppClient) -> list[dict]:
    rows = client.get("/api/vehicles")
    # a series' "No model stated" pool is searched through every car of it,
    # never picked as a car (the page lists no such row either)
    pools = {v.get("general_doc_id") for v in rows if v.get("general_doc_id")}
    return [v for v in rows if v["doc_id"] not in pools and not v.get("joined_into")]


def _by_vin(cars: list[dict], vin: str) -> dict:
    if any(c in vin for c in "IOQ"):
        return {"error": "A VIN never has I, O or Q -- re-check it (1 / 0?)."}
    # a Mercedes FIN (WDB 210065 1A...): positions 4-9 are the Baumuster;
    # a FIN is a car for the rest of the world (market "row")
    if vin[0] == "W" and vin[3:9].isdigit():
        bm = f"{vin[3:6]}.{vin[6:9]}"
        for v in cars:
            hits = {n: [bm] for n, y in enumerate(_variants(v)) if bm in (y.get("baumuster") or [])}
            if hits:
                return {"cars": [_car(v, hits, f"Baumuster {bm} from the FIN", "row")]}
        return {"cars": [], "note": f"No car in the library has Baumuster {bm}."}
    # a US VIN: only with the right check digit -- one-character typos name
    # other real cars with other engines (vehicle-selection.md)
    if not vin_check_ok(vin):
        return {"error": "The VIN's check digit doesn't match -- re-check it, "
                         "or search by model name and year."}
    vin9 = vin[:9]
    for v in cars:
        hits = {}
        for n, y in enumerate(_variants(v)):
            if vin9 in (y.get("vin9") or []):
                bm = (y.get("vin9_bm") or {}).get(vin9)
                hits[n] = [bm] if bm else None
        if hits:
            return {"cars": [_car(v, hits, f"Mercedes' VIN table: {vin9}", "us")]}
    return {"cars": [], "note": "That VIN isn't in the library's VIN tables -- "
                                "search by model name and year."}


def _years(year_range: str) -> tuple[int, int] | None:
    m = re.match(r"\s*(\d{4})(?:\s*(?:-|to)\s*(\d{4})|(\+))?", year_range or "")
    if not m:
        return None
    first = int(m[1])
    return first, int(m[2]) if m[2] else (9999 if m[3] else first)


def _has(word: str, text: str, families: set[str] = frozenset()) -> bool:
    """`word` in `text`; an engine typed "M112" / "OM613" matches a variant
    with that engine family only (never "201.112", a Baumuster)."""
    m = re.fullmatch(r"o?m(\d{3})", word)
    return word in text or bool(m and m[1] in families)


def _squash(t: str) -> str:
    """"E 320", "E320", "e-320" alike; "F-150" = "F150"."""
    return re.sub(r"[\s\-_./]+", "", t.lower())


def find_vehicle(client: AppClient, query: str) -> dict:
    cars = _cars(client)
    q = query.strip()
    compact = re.sub(r"[\s\-]+", "", q).upper()
    if len(compact) == 17 and compact.isalnum() and any(c.isdigit() for c in compact):
        return _by_vin(cars, compact)
    years = {int(y) for y in re.findall(r"\b(19[5-9]\d|20[0-4]\d)\b", q)}
    rest = re.sub(r"\b(19[5-9]\d|20[0-4]\d)\b", " ", q)
    words = [_squash(w) for w in re.findall(r"[^\s,]+", rest)]
    words = [w for w in words if w]
    out = []
    for v in cars:
        if years:
            span = _years(v.get("year_range") or "")
            if span and not any(span[0] <= y <= span[1] for y in years):
                continue
        head = _squash(" ".join(str(v.get(k) or "") for k in ("make", "model", "model_code", "doc_id")))
        if all(_has(w, head) for w in words):
            out.append(_car(v))
            continue
        vs = _variants(v)
        hits = {n: None for n, y in enumerate(vs)
                if all(_has(w, head + _squash(" ".join([y.get("name") or ""] + (y.get("baumuster") or [])
                                                    + (y.get("engines") or []))),
                            {str(e)[:3] for e in y.get("engines") or []}) for w in words)}
        if hits:
            out.append(_car(v, hits))
    res: dict = {"cars": out[:MAX_CARS]}
    if not out:
        res["note"] = "No car matches -- try fewer words (e.g. the model code 'W210', or 'E 320')."
    elif len(out) > MAX_CARS:
        res["note"] = f"{len(out)} cars match; the first {MAX_CARS} shown -- add a year or model."
    return res


# --- the rest: one route each --------------------------------------------------

def search_manual(client: AppClient, doc_id: str, query: str, variant: int | None = None,
                  engine: str | None = None, tab: str = "workshop", limit: int = 10,
                  market: str | None = None) -> list[dict]:
    rows = client.get("/api/search", doc_id=doc_id, q=query, variant=variant, engine=engine,
                      tab=tab, limit=max(1, min(limit, 30)), market=market)
    keep = ("page_no", "title", "section_path", "applicability",
            "lines", "rows", "number", "outside", "query")
    out = []
    for r in rows:
        hit = {k: r[k] for k in keep if r.get(k) not in (None, "", [])}
        # the bucket a page is filed in (the general pool, an engine, the
        # parts catalogue) is not a car: every tool takes the car's own
        # doc_id, so it is never handed back as one
        if r.get("doc_id") and r["doc_id"] != doc_id:
            hit["filed_under"] = r["doc_id"]
        out.append(hit)
    return out


def read_page(client: AppClient, doc_id: str, page_no: str) -> dict:
    p = client.get("/api/page", doc_id, page_no)
    # a LEMON page's "[[ref:N::label]]" markers: the label, as Ask strips
    # them (query.strip_link_marks); the pages are in `links`
    text = re.sub(r"\[\[ref:\d+::([^\]]*)\]\]", r"\1", p.get("text") or "")
    out = {k: p[k] for k in ("page_no", "title", "section_path", "applicability",
                             "outside_scope", "doc_info", "links", "xrefs", "diagram")
           if p.get(k) not in (None, "", [], False)}
    out["text"] = text[:MAX_TEXT] + ("\n[... page cut short]" if len(text) > MAX_TEXT else "")
    if p.get("images"):
        out["figures"] = len(p["images"])
        out["figure_names"] = p["images"][:200]
    return out


class Figure:
    """read_figure's answer: what Claude reads about it, and the picture."""

    def __init__(self, info: dict, png: bytes | None):
        self.info, self.png = info, png


def _region(region: list[float] | None) -> tuple[float, float, float, float] | None:
    if not region:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in region)
    except (TypeError, ValueError):
        raise AppError("region is [left, top, right, bottom], each 0..1 of the figure") from None
    x0, x1 = sorted((min(max(x0, 0.0), 1.0), min(max(x1, 0.0), 1.0)))
    y0, y1 = sorted((min(max(y0, 0.0), 1.0), min(max(y1, 0.0), 1.0)))
    if x1 - x0 < 0.02 or y1 - y0 < 0.02:
        raise AppError("region is too small (at least 0.02 of the figure each way)")
    return x0, y0, x1, y1


def render_figure(raw: bytes, region=None, max_px: int = FIGURE_PX) -> tuple[bytes, dict]:
    """The picture as a greyscale PNG: cut to `region` (fractions), its long
    edge scaled to `max_px` -- down for a big scan, up (at most 4x) for a
    small region, so small print stays readable."""
    import io
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 120_000_000     # a WIS wiring diagram is big, not a bomb
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        w, h = im.size
        g = ImageOps.grayscale(im.convert("RGBA").convert("RGB") if im.mode in ("P", "RGBA", "LA")
                               else im)
    box = (0, 0, w, h)
    if region:
        x0, y0, x1, y1 = region
        box = (int(x0 * w), int(y0 * h), max(int(x1 * w), int(x0 * w) + 1),
               max(int(y1 * h), int(y0 * h) + 1))
        g = g.crop(box)
    cw, ch = g.size
    scale = min(max_px / max(cw, ch), 4.0)
    if abs(scale - 1) > 0.01:
        g = g.resize((max(1, round(cw * scale)), max(1, round(ch * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    g.save(buf, "PNG", optimize=True)
    return buf.getvalue(), {"size": [w, h], "shown": list(g.size),
                            "box": list(box), "scale": round(scale, 2)}


def read_figure(client: AppClient, doc_id: str, page_no: str, figure: str = "1",
                region: list[float] | None = None, max_px: int = FIGURE_PX) -> Figure:
    p = client.get("/api/page", doc_id, page_no)
    names = p.get("images") or []
    if not names:
        raise AppError(f"page {page_no} has no figures")
    f = str(figure).strip()
    if f.isdigit():
        i = int(f)
        if not 1 <= i <= len(names):
            raise AppError(f"page {page_no} has {len(names)} figures; figure is 1..{len(names)} "
                           "or one of figure_names")
        name = names[i - 1]
    elif f in names:
        name = f
    else:
        raise AppError(f"{f!r} is not a figure on page {page_no}: pass 1..{len(names)} "
                       "or a name from read_page's figure_names")
    info = {"page_no": p.get("page_no", page_no), "title": p.get("title"), "figure": name,
            "index": names.index(name) + 1, "of": len(names)}
    if name.lower().endswith(".svg"):
        info["note"] = ("This figure is a vector drawing (a wiring diagram); its component "
                        "codes are on the page's 'Diagram labels' line and in `diagram`.")
        return Figure(info, None)
    box = _region(region)            # a bad region is refused before any picture is asked for
    try:
        max_px = max(400, min(int(max_px), MAX_FIGURE_PX))
    except (TypeError, ValueError):
        raise AppError("max_px is a number of pixels (400-2400)") from None
    raw = client.get_image(doc_id, name)
    try:
        png, meta = render_figure(raw, box, max_px)
    except ImportError:
        raise AppError("Pillow isn't installed for this server (pip install pillow)") from None
    except AppError:
        raise
    except Exception as e:      # a picture Pillow can't read
        raise AppError(f"can't read figure {name}: {type(e).__name__}") from None
    info.update(meta)
    if meta["shown"][0] < meta["size"][0] * 0.6 and not region:
        info["hint"] = "Small print? Pass region=[left, top, right, bottom] (0..1) to zoom in."
    return Figure(info, png)


def manual_contents(client: AppClient, doc_id: str, variant: int | None = None,
                    engine: str | None = None, path: list[str] | None = None) -> dict:
    return client.get("/api/manual/contents", doc_id, variant=variant, engine=engine,
                      path=path or [])


def job_values(client: AppClient, doc_id: str, kind: str, pages: list[str],
               variant: int | None = None, engine: str | None = None) -> list[dict]:
    return client.get("/api/values", doc_id, kind=kind, pages=pages,
                      variant=variant, engine=engine)


def fluids(client: AppClient, doc_id: str, variant: int | None = None,
           engine: str | None = None) -> dict:
    if variant is None and not engine:
        return {"note": "Pick a variant (find_vehicle) or engine first -- a series' engines "
                        "take different amounts."}
    out = {"fluids": client.get("/api/fluids", doc_id, variant=variant, engine=engine)}
    try:
        out["engine_oil"] = client.get("/api/wis/oil", doc_id, variant=variant, engine=engine)
    except AppError:
        pass   # not a WIS car
    if not out["fluids"]:
        out["capacity_pages"] = client.get("/api/fluids", doc_id, "pages",
                                           variant=variant, engine=engine)
    return out


def labour_times(client: AppClient, doc_id: str, variant: int | None = None,
                 engine: str | None = None, query: str = "", book: str | None = None,
                 group: str | None = None) -> dict:
    return client.get("/api/wis/labour", doc_id, variant=variant, engine=engine, q=query,
                      book=book, browse=not query, group=group)


def service_schedule(client: AppClient, doc_id: str, variant: int | None = None,
                     engine: str | None = None) -> dict:
    return client.get("/api/wis/service", doc_id, variant=variant, engine=engine)


def bulletins(client: AppClient, doc_id: str, variant: int | None = None,
              engine: str | None = None) -> list[dict]:
    return client.get("/api/wis/bulletins", doc_id, variant=variant, engine=engine)


def history(client: AppClient, limit: int = 20) -> list[dict]:
    return client.get("/api/history", limit=max(1, min(limit, 200)))


def history_entry(client: AppClient, entry_id: int) -> dict:
    try:
        entry_id = int(entry_id)
    except (TypeError, ValueError):
        raise AppError(f"not a history id: {entry_id!r}") from None
    return client.get("/api/history", entry_id)


# --- MCP wiring -------------------------------------------------------------------

def build_server(client: AppClient):
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    srv = MCPServer("autorundown", title="AutoRundown", version=SERVER_VERSION,
                    instructions=INSTRUCTIONS)

    import threading
    # at most BUSY_CALLS tools ask the app at once: a token holder can't tie
    # up the shop's app (each call waits for a slot, then gives up)
    slots = threading.BoundedSemaphore(BUSY_CALLS)

    from mcp.server.mcpserver import Image

    def tool(fn):
        def run(*a, **k):
            # one JSON text block per call (a list would come back as one
            # block per item); a figure adds its picture after that block
            if not slots.acquire(timeout=BUSY_WAIT):
                out = {"error": "AutoRundown is busy with other lookups -- try again shortly."}
            else:
                try:
                    out = fn(client, *a, **k)
                except AppError as e:
                    out = {"error": str(e)}
                finally:
                    slots.release()
            if isinstance(out, Figure):
                text = json.dumps(out.info, ensure_ascii=False, separators=(",", ":"))
                return [text, Image(data=out.png, format="png")] if out.png else text
            return json.dumps(out, ensure_ascii=False, separators=(",", ":"))
        run.__name__, run.__doc__ = fn.__name__, fn.__doc__
        import inspect
        sig = inspect.signature(fn)
        run.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:],
                                        return_annotation=inspect.Signature.empty)
        run.__annotations__ = {k: v for k, v in fn.__annotations__.items()
                               if k not in ("client", "return")}
        # every tool is a lookup: reads only, changes nothing, the same
        # question gives the same answer, and it asks only this shop's app
        title = TITLES[fn.__name__]
        srv.tool(title=title, structured_output=False, annotations=ToolAnnotations(
            title=title, read_only_hint=True, destructive_hint=False,
            idempotent_hint=True, open_world_hint=False))(run)
        return fn

    find_vehicle.__doc__ = (
        "Find a car in the library by model, model code, variant, engine, year, VIN or FIN "
        "(e.g. '2001 E 320', 'W210', 'M112', 'F-150 2015'). Returns the car's doc_id and, "
        "per variant, its index (`variant`), engines, Baumuster and the `engine` value; a "
        "VIN also gives `market`. Pass doc_id, variant, engine and market as given to the "
        "other tools.")
    search_manual.__doc__ = (
        "Keyword search in one car's manuals (the app's own search, filtered to the car). "
        "tab: 'workshop' (manual pages), 'parts' (parts catalogue lines), 'torque' or "
        "'capacity' (pages printing such values, with those lines). Use the manual's words; "
        "shop words are translated too. doc_id, variant, engine, market: from find_vehicle. "
        "Returns page_no + title per hit; open a hit with read_page(the car's doc_id, page_no).")
    read_page.__doc__ = ("A manual page's full text, its links and cross-references "
                         "(page numbers you can read next). Cite doc_id + page_no. "
                         "`figure_names` lists its pictures: open them with read_figure.")
    read_figure.__doc__ = (
        "Look at a figure of a manual page as an image: a scanned page, a wiring or vacuum "
        "diagram, a component photo. figure: its number on the page (1 = first, as in "
        "read_page's figure_names) or its name. region: [left, top, right, bottom] as "
        "fractions 0..1 of the figure, to zoom in on small print (terminal numbers, wire "
        "colours, legends); max_px: long edge of the image sent (400-2400, default 1600). "
        "Cite the page (doc_id + page_no) for anything read from it.")
    manual_contents.__doc__ = ("The car's manual as a table of contents, one level at a time: "
                               "pass the section names so far in `path` to go down.")
    job_values.__doc__ = ("The torque (kind='torque') or capacity (kind='capacity') values of a "
                          "job, read from the given pages and the procedures they link to, in "
                          "this car's column only. pages: page_no values from search/read_page.")
    fluids.__doc__ = "The car's fluids and engine oil capacity, for a chosen variant or engine."
    labour_times.__doc__ = (
        "Flat-rate labour times (WIS; LEMON manuals' own tables). With `query`: the job's "
        "times. Without: the book by group (pass `group` to open one). A variant is needed; "
        "if the car is in several books, they come back -- pass `book`.")
    service_schedule.__doc__ = "The car's ASSYST service schedule (WIS; needs a variant or engine)."
    bulletins.__doc__ = "The car's service bulletins (WIS), newest first, with what each replaces."
    history.__doc__ = "Questions asked in the app before, newest first (answers are kept whole)."
    history_entry.__doc__ = "One stored question and its answer, by id from `history`."

    for fn in (find_vehicle, search_manual, read_page, read_figure, manual_contents, job_values,
               fluids,
               labour_times, service_schedule, bulletins, history, history_entry):
        tool(fn)
    return srv


# --- remote mode: a claude.ai custom connector ---------------------------------------
#
#   python mcp_server.py --new-token        token + connector settings -> ~/.autorundown
#   python mcp_server.py --http             127.0.0.1:8795, path /mcp (loopback only)
#   tailscale funnel --bg 8795              https://<pc>.<tailnet>.ts.net -> 8795
#     on a Tailscale node of the connector's own (Linux:
#     autorundown-tailscale.service): claude.ai calls Funnel on 443 only,
#     and Funnel on a name that serves anything else publishes that too
#   python mcp_server.py --autostart on     start --http at sign-in (Windows);
#     on Linux: packaging/linux/autorundown-connector.service (install.sh)
#
# claude.ai calls a connector from Anthropic's cloud, not from the user's
# devices, so a tailnet-only name can't be reached: Funnel publishes this
# one port on the internet. Never the app (shop-network.md: no Serve or
# Funnel in front of serve.py -- a same-PC proxy makes every request
# loopback admin); --http refuses to start while Serve/Funnel points at the
# app's port, and the port is not a two-digit swap of 8756.
# The tools are the same fenced, read-only, loopback-only GETs as stdio. On
# top, every request must carry the token: `Authorization: Bearer <token>`
# (claude.ai: connector > Request headers, where the account has them) or
# the secret path /mcp/<token> (connector set to "No sign in"). Anything
# else is 401/404 before the MCP layer sees it.

HTTP_PORT = 8795
FUNNEL_PORTS = (443, 8443, 10000)   # the only ports Tailscale Funnel offers
APP_PORT = 8756
MCP_PATH = "/mcp"
MIN_TOKEN = 32
LINK_NAME = "AutoRundown connector.lnk"


def home() -> "os.PathLike":
    from pathlib import Path
    return Path(os.environ.get("AUTORUNDOWN_HOME", Path.home() / ".autorundown"))


def token_file():
    return home() / "mcp_token"


def load_token() -> str:
    """AUTORUNDOWN_MCP_TOKEN, else the file --new-token wrote."""
    t = os.environ.get("AUTORUNDOWN_MCP_TOKEN", "").strip()
    if not t and token_file().is_file():
        t = token_file().read_text(encoding="utf-8").strip()
    if len(t) < MIN_TOKEN:
        refuse(f"No connector token (at least {MIN_TOKEN} characters): run "
               "`python mcp_server.py --new-token` first.")
    return t


def ts_socket() -> str | None:
    """The connector's own Tailscale node, when it has one (Linux,
    packaging/linux/autorundown-tailscale.service): the socket of that
    second, userspace tailscaled. AUTORUNDOWN_MCP_TS_SOCKET, else
    $XDG_RUNTIME_DIR/autorundown-ts.sock if it is there."""
    s = os.environ.get("AUTORUNDOWN_MCP_TS_SOCKET", "").strip()
    if not s and os.environ.get("XDG_RUNTIME_DIR"):
        s = os.path.join(os.environ["XDG_RUNTIME_DIR"], "autorundown-ts.sock")
    return s if s and os.path.exists(s) else None


def public_host() -> str | None:
    """AUTORUNDOWN_MCP_PUBLIC_HOST, else the MagicDNS name of the connector's
    own node (ts_socket), else this machine's; asked from Tailscale
    (tailnet.py), never a pattern."""
    h = os.environ.get("AUTORUNDOWN_MCP_PUBLIC_HOST", "").strip().lower()
    if h:
        return h
    from autorundown import tailnet
    return next((n for n in tailnet.ask(socket=ts_socket()) if "." in n), None)


REFUSED = 78           # exit code of a refusal (EX_CONFIG): systemd doesn't restart it


def refuse(msg: str):
    """Stop with a config problem: said on stderr, exit 78, not restarted."""
    print(msg, file=sys.stderr, flush=True)
    raise SystemExit(REFUSED)


def _write_private(path, text: str) -> None:
    """Write `text` to `path` via a new file that is private from the start
    (0600 off Windows), then swap it in: never a moment with wider rights,
    never half a file."""
    tmp = path.with_name(path.name + ".new")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(tmp, path)


def new_token(public_port: int = 443) -> str:
    """A fresh token in ~/.autorundown/mcp_token, and what to type into
    claude.ai in mcp_connector.txt beside it. Nothing secret is printed. A
    running connector picks it up within a minute; the old one stops working."""
    import secrets
    from autorundown.config import make_private_dir
    make_private_dir(home())
    if os.name != "nt":
        os.chmod(home(), 0o700)        # also when the folder was already there
    tok = secrets.token_urlsafe(32)
    host = public_host() or "<this PC>.<tailnet>.ts.net"
    if public_port != 443:
        host = f"{host}:{public_port}"
    _write_private(token_file(), tok + "\n")
    _write_private(home() / "mcp_connector.txt",
                   "AutoRundown as a claude.ai custom connector (Settings > Connectors >\n"
                   "Add custom connector). Keep this file private: the token opens the\n"
                   "connector's read-only tools to anyone who has it.\n\n"
                   "If the dialog has \"Request headers\":\n"
                   f"  URL:     https://{host}{MCP_PATH}\n"
                   "  Header:  Authorization\n"
                   f"  Value:   Bearer {tok}\n\n"
                   "If it has no \"Request headers\" (Authentication: No sign in):\n"
                   f"  URL:     https://{host}{MCP_PATH}/{tok}\n\n"
                   "A new token (python mcp_server.py --new-token) voids this one; a\n"
                   "running connector switches to it within a minute.\n")
    return str(home() / "mcp_connector.txt")


def proxies_to(status: dict, port: int) -> list[str]:
    """Serve/Funnel handlers (`tailscale serve status --json`) that reach
    `port` on this PC: the app must never be one of them."""
    hit = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("Proxy", "TCPForward") and isinstance(v, str) \
                        and re.search(rf":{port}(?!\d)", v):
                    hit.append(v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(status)
    return hit


def funnel_exposes(status: dict, port: int) -> list[str]:
    """Handlers that Funnel puts on the internet besides this connector:
    Funnel opens a whole host:port, every path Serve has on it."""
    out = []
    for hp, on in (status.get("AllowFunnel") or {}).items():
        if not on:
            continue
        for path, h in ((status.get("Web") or {}).get(hp) or {}).get("Handlers", {}).items():
            target = (h or {}).get("Proxy") or (h or {}).get("Path") or (h or {}).get("Text") or "?"
            if not re.fullmatch(rf"(https?://)?(127\.0\.0\.1|localhost):{port}/?", str(target)):
                out.append(f"{hp}{path} -> {target}")
    return out


def serve_statuses() -> list[dict | None]:
    """Serve/Funnel setups to check: this machine's tailscaled, and the
    connector's own node's when it has one. Both must keep the app off and
    publish nothing but the connector."""
    sock = ts_socket()
    return [serve_status()] + ([serve_status(sock)] if sock else [])


def tailscale_problems(app_port: int, port: int) -> tuple[str | None, bool]:
    """(why the connector must not run, or None; whether that is only an
    unreadable setup, which is worth retrying)."""
    statuses = serve_statuses()
    for st in statuses:
        why = tailscale_problem(st, app_port, port)
        if why and st is not None:
            return why, False
    for st in statuses:
        why = tailscale_problem(st, app_port, port)
        if why:
            return why, True
    return None, False


def serve_status(socket: str | None = None) -> dict | None:
    """`tailscale serve status --json`: {} with no Tailscale installed, None
    when it is installed but can't be read (not running, no rights, junk) --
    a check that can't see Serve must not pass."""
    import subprocess
    from autorundown import tailnet
    exe = tailnet._exe()
    if not exe:
        return {}
    try:
        out = subprocess.run([exe] + (["--socket", socket] if socket else [])
                             + ["serve", "status", "--json"], capture_output=True,
                             timeout=10, creationflags=tailnet.NO_WINDOW)
        if out.returncode != 0:
            return None
        status = json.loads(out.stdout.decode("utf-8", "replace") or "{}")
        return status if isinstance(status, dict) else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def tailscale_problem(status: dict | None, app_port: int, port: int) -> str | None:
    """Why the connector must not run with this Serve/Funnel setup, or None."""
    if status is None:
        return ("Tailscale's Serve/Funnel setup can't be read (tailscale serve status "
                "--json), so it can't be checked that the app isn't on it.")
    bad = [h for ap in sorted({APP_PORT, app_port}) for h in proxies_to(status, ap)]
    if bad:
        return (f"Tailscale Serve/Funnel points at the app ({', '.join(bad)}): that makes "
                "every request loopback admin. Remove it (tailscale serve status).")
    extra = funnel_exposes(status, port)
    if extra:
        return ("Tailscale Funnel also publishes " + ", ".join(extra) + ": give the "
                "connector a Tailscale node of its own (autorundown-tailscale.service) and turn Funnel off "
                "there (tailscale serve status).")
    return None


def token_guard(app, get_token):
    """ASGI wrapper: /mcp with `Authorization: Bearer <token>`, or
    /mcp/<token>; 401 / 404 otherwise, before the MCP layer. `get_token()`
    is asked per request, so a new token takes over without a restart. Only
    POST (and DELETE) get through: GET would open a stream that never ends,
    and this server sends nothing unasked (405)."""
    import hmac

    async def deny(send, status: int):
        headers = [(b"content-type", b"application/json")]
        if status == 401:
            headers.append((b"www-authenticate", b"Bearer"))
        if status == 405:
            headers.append((b"allow", b"POST, DELETE"))
        body = {401: b'{"error":"unauthorized"}', 404: b'{"error":"not found"}',
                405: b'{"error":"method not allowed"}'}[status]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def guarded(scope, receive, send):
        if scope["type"] == "lifespan":
            return await app(scope, receive, send)
        if scope["type"] != "http":                     # websocket and anything new
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            return
        token = get_token()
        path = scope.get("path") or ""
        if path.startswith(MCP_PATH + "/"):
            secret = path[len(MCP_PATH) + 1:].rstrip("/").encode("utf-8", "replace")
            if not hmac.compare_digest(secret, token.encode()):
                return await deny(send, 404)
            scope = dict(scope, path=MCP_PATH, raw_path=MCP_PATH.encode())
        elif path == MCP_PATH:
            got = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(got, f"Bearer {token}".encode()):
                return await deny(send, 401)
        else:
            return await deny(send, 404)
        if scope.get("method") not in ("POST", "DELETE"):
            return await deny(send, 405)
        await app(scope, receive, send)
    return guarded


def http_app(client: AppClient, get_token, host: str | None, port: int):
    from mcp.server.transport_security import TransportSecuritySettings
    if len(get_token()) < MIN_TOKEN:
        refuse(f"the connector token must be at least {MIN_TOKEN} characters")
    hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
    if host:
        hosts += [host] + [f"{host}:{n}" for n in FUNNEL_PORTS]
    app = build_server(client).streamable_http_app(
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=hosts,
            allowed_origins=["https://claude.ai", "https://claude.com"]))
    return token_guard(app, get_token)


def set_autostart(on: bool) -> None:
    from autorundown import autostart
    from pathlib import Path
    autostart.set_enabled(on, name=LINK_NAME,
                          args=f'"{Path(__file__).resolve()}" --http',
                          description="AutoRundown connector for claude.ai")


# how often a running connector re-checks Tailscale and its token (tests: less)
WATCH_S = float(os.environ.get("AUTORUNDOWN_MCP_WATCH_S", 60))


def _watch(app_port: int, port: int, holder: dict) -> None:
    """Re-check Tailscale's Serve/Funnel setup (and pick up a new token)
    every minute; stop the whole process if the app ever appears on it."""
    import time
    while True:
        time.sleep(WATCH_S)
        why, unreadable = tailscale_problems(app_port, port)
        if why:
            # unreadable: exit 1, systemd starts it again and it re-checks;
            # the app or more on Funnel: 78, stays stopped
            print("Stopping: " + why, file=sys.stderr, flush=True)
            os._exit(1 if unreadable else REFUSED)
        try:
            holder["token"] = load_token()
        except SystemExit:
            pass                       # keep the last good token


def run_http(client: AppClient, port: int) -> None:
    import logging
    import threading
    app_port = client.port
    for ap in {APP_PORT, app_port}:     # 8756 / the app's own port, and typos of it (8765)
        if sorted(str(port)) == sorted(str(ap)):
            refuse(f"port {port} is too close to the app's {ap}")
    if sys.stderr is None:         # pythonw (start at sign-in): log to a file
        (home() / "logs").mkdir(parents=True, exist_ok=True)
        sys.stderr = sys.stdout = open(home() / "logs" / "mcp_connector.log", "a",
                                       encoding="utf-8", buffering=1)
    why, unreadable = tailscale_problems(app_port, port)
    if why and unreadable:              # e.g. at boot, before tailscaled: try again later
        print(why, file=sys.stderr, flush=True)
        raise SystemExit(1)
    if why:
        refuse(why)
    holder = {"token": load_token()}
    host = public_host()
    from autorundown import tailnet
    if host is None and tailnet._exe():
        print("Tailscale has no name for this machine yet (not running or signed out).",
              file=sys.stderr, flush=True)
        raise SystemExit(1)
    app = http_app(client, lambda: holder["token"], host, port)
    threading.Thread(target=_watch, args=(app_port, port, holder), daemon=True).start()
    import uvicorn
    logging.getLogger("mcp").setLevel(logging.WARNING)     # no line per request
    # loopback only: Funnel (on this PC) is the one way in from outside
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> None:
    import argparse
    p = argparse.ArgumentParser(description="AutoRundown MCP server")
    p.add_argument("--http", action="store_true",
                   help="serve Streamable HTTP on 127.0.0.1 (a claude.ai connector "
                        "behind Tailscale Funnel) instead of stdio")
    p.add_argument("--port", type=int, default=int(os.environ.get("AUTORUNDOWN_MCP_PORT",
                                                                  HTTP_PORT)))
    p.add_argument("--public-port", type=int, choices=FUNNEL_PORTS, default=443,
                   help="with --new-token: the Funnel port in the URL (claude.ai calls "
                        "443 only)")
    p.add_argument("--new-token", action="store_true",
                   help="make a new connector token; settings for claude.ai go to "
                        "~/.autorundown/mcp_connector.txt (the old token stops working)")
    p.add_argument("--autostart", choices=("on", "off"),
                   help="start --http at sign-in (Windows Startup folder)")
    a = p.parse_args()
    if a.new_token:
        print(f"New token. claude.ai settings: {new_token(a.public_port)}")
        return
    if a.autostart:
        set_autostart(a.autostart == "on")
        print(f"connector at sign-in: {a.autostart}")
        return
    # on Linux, a stopped app service is started once before giving up
    client = AppClient(os.environ.get("AUTORUNDOWN_URL", DEFAULT_URL), autostart=True)
    if a.http:
        run_http(client, a.port)
    else:
        build_server(client).run("stdio")


if __name__ == "__main__":
    sys.exit(main())

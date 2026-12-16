# AutoRundown — working notes for Claude

Local repair-manual search over the user's own service-manual archive.
Retrieval is local (SQLite FTS5); the only network call is to the AI
provider's API (Anthropic by default; Gemini, xAI or DeepSeek by setting). Read `README.md` for the product description — this file is the working
context: what is already decided, what is already tried, and what will break.

**Status: working end to end.** Importers (LEMON HTML, Mercedes WIS via
`records`, plain folders), index, retrieval, AI query layer (four providers), web UI with
Shop setup, shop-network access, Windows MSI (built by CI), CI, "Add a
car" from LEMON's zip (the app opens LEMON's page, the user saves the zip,
the app imports it), one car from Operation CHARM's torrent (shown again
2026-12-05: a 2013 Corolla in ~40 min once an upload-overhead throttle was
fixed; also on the Linux server). Not built: macOS/Linux packages (they run from source, by the
user's decision), code signing (SignPath Foundation's `sign` job is in
`ci.yml`, off until the project is approved and set up:
`windows-installer.md`, "Code signing"), the LEMON torrent download (not practical per
car; `importing.md`). A headless Ubuntu server runs from a checkout as a
systemd user service (`packaging/linux/install.sh`; admin over an SSH tunnel).

**This file is the short version.** The history and measurements behind each
area live in `docs/notes/` (moved there verbatim on 2026-10-12). **Before
changing an area, read its note** — most rules there exist because something
broke:

| Before you touch… | read |
|---|---|
| the WIS extractor, `importers/records.py`, WIS page rendering, images, "Original layout", `wis_links.py` (cross-refs, diagrams, oil, labour) | [`docs/notes/wis-source.md`](docs/notes/wis-source.md) |
| the car box, Browse, Variant menu, VIN (check digit, Scan VIN, `web/vendor/`), years, engines, `search.scope_ids`, `Scope` filters | [`docs/notes/vehicle-selection.md`](docs/notes/vehicle-selection.md) |
| `auth.py`, sign-in, spend caps, HTTPS, request hardening, `handoff.py` (send to desk), `tailnet.py` (Tailscale name), `mcp_server.py` (Claude on this PC) | [`docs/notes/shop-network.md`](docs/notes/shop-network.md) |
| Shop setup, import jobs, removing manuals, the LEMON tab / catalogue, the VM import, the CHARM download (`charm.py`, `charm_fetch.py`, `charm_download.py`) | [`docs/notes/importing.md`](docs/notes/importing.md) |
| `packaging/` (Windows MSI, the Linux server script), the launcher / tray / autostart / mDNS, CI workflows, releases | [`docs/notes/windows-installer.md`](docs/notes/windows-installer.md) |
| GitHub settings: rulesets, Actions, secret scanning, `tools/github_setup.py`, `SECURITY.md`, `CODEOWNERS`, `dependabot.yml`, what the release job does | [`docs/notes/github-repo.md`](docs/notes/github-repo.md) |
| `tools/container/` (test boxes), `tools/sandbox/` (Windows Sandbox) | [`docs/notes/test-environments.md`](docs/notes/test-environments.md) and `tools/container/README.md` |
| `providers.py`, the AI provider selector, prices, `tools/fake_anthropic.py`'s provider fakes | [`docs/notes/ai-providers.md`](docs/notes/ai-providers.md) |
| the open fix list (market choice without a VIN, Mercedes data not yet pulled, design) | [`docs/notes/review-2026-12-15.md`](docs/notes/review-2026-12-15.md) |
| the EPC parts source — `extractor/pull_epc.js`, `epc_fv4.js`, the EPC↔WIS join (`index.link_sources`) (in the live index since 2026-10-23) | [`docs/notes/epc-source.md`](docs/notes/epc-source.md) |

---

## Repo layout

```
autorundown/        the app; everything the MSI ships (see Architecture)
serve.py ingest.py ask.py rebuild_wis.py remove_manuals.py charm_download.py unzip_lemon.py corpus_stamp.py
                    command-line entry points; the app runs ingest / rebuild_wis /
                    remove_manuals / charm_download / unzip_lemon / corpus_stamp as
                    child processes by path, so they stay at the root
dev.py              throwaway instance with sample data (.dev/, port 8757)
mcp_server.py       read-only MCP server (stdio) for Claude on this PC; asks the running app
eval.py eval_wis.py retrieval checks against the real index (free)
tests/              free test suites, `python tests/test_<name>.py`
                    (tests/_paths.py puts the root and tools/ on sys.path)
tools/              make_sample_corpus.py, make_sample_lemon.py, readme_gifs.py,
                    make_icons.py (the app's icons), github_setup.py (repo rulesets),
                    check_js.py, build_lemon_catalogue.py, build_us_years.py,
                    sids_render.py; container/ (test boxes); sandbox/;
                    pull_bench/ (Mercedes pull settings timed on the real VM)
extractor/          Mercedes WIS extractor (its data stays in ../Mercedes Documents/)
packaging/windows/  MSI (WiX 5), build.ps1, ui_check.py (first-start UI check)
packaging/linux/    install.sh + autorundown.service (headless server, systemd user unit)
docs/               notes/ (deep notes), qa/ (QA reports), images/ (README),
                    SETUP-ON-NEW-PC.md, MERCEDES_WIS_EXTRACTION.md
.claude/            QA agents + runbook, launch.json
.github/            workflows (CI, installer, release), CODEOWNERS, dependabot.yml
SECURITY.md         how to report a vulnerability
```

**The repo is public and GitHub Actions runs** (seen 2026-11-09; it was
off 2026-10-23 until then). `tools/github_setup.py --apply` has set the
branch rules, fork-PR approval and secret scanning
(`docs/notes/github-repo.md`): a PR merges only once CI's checks pass, and
a merge to main builds the MSI and publishes `v<version>` (2026-10-29, the
user: "main merges are creating msi and creating new releases"). Only
GitHub's own actions and `ALLOWED_ACTIONS` in `github_setup.py` may run --
a new third-party action must be added there and applied, or the whole run
fails at startup. Still run every CI check in a test box
(`remote.sh box check <name>`) before pushing.

**AutoRundown runs on the Ubuntu server, never on the PC** (the user,
2026-12-05 and 2026-12-12: "We dont install or keep autorundown installed
on this pc. Everything is on the ubuntu server ... You are responsible to
keep my pc clean from anything you have done."). The server is
`ubuntuserver` (SSH, user `cquester`), the app is the checkout
`~/AutoRundown`, run as the systemd user unit `autorundown` on port 8756.
**After a PR is merged to `main`, update the server**:
`ssh ubuntuserver 'cd ~/AutoRundown && git pull --ff-only && bash packaging/linux/install.sh'`,
then check it answers on 8756. Never build or install the MSI on the PC
(CI builds it and the release for other people), never start the app, a
`dev.py` or Docker/WSL on the PC, and leave no index, `~/.autorundown`,
Mercedes data, Docker image or build output behind on it. A new version is
its own bump PR (`autorundown/__init__.py`), merged only with the user's OK.

**A new free test goes in `tests/` and in the "Test suites" loop in
`.github/workflows/ci.yml`** -- or, if it drives a browser (Playwright), as
a step in the `browser` job there, with `--index "$RUNNER_TEMP/smoke.db"`
(the test box's `check.sh` runs every
`tests/test_*.py` by itself). A new script the installed app runs must also be
added to the file list in `packaging/windows/build.ps1` -- `remove_manuals.py`
was missing from the MSI until 2026-10-12, so removing manuals failed in the
installed app; `windows-msi.yml` now checks it is installed.

---

## If you are in a OneDrive copy

If you are running inside `OneDrive\AutoRundown`, **set up a local copy before
doing anything else.** Do not build the index or run the server from there:
SQLite writes on every question, and a sync daemon touching an open database
corrupts it. `docs/SETUP-ON-NEW-PC.md` has the steps; the one that matters is
`python ingest.py --archive <local manuals> --index index.db --repath` — page
*text* is in the index, but *images* are served from the archive on disk by
the absolute path of whichever machine built it.

---

## Testing a change: start here

Testing runs **on the Ubuntu server** (since 2026-12-12), driven from the
PC by `tools/container/remote.sh` (Git Bash), which sends a copy of the
working tree (uncommitted edits too) to a throwaway folder there each time.
**All free**; none can spend API credit.

1. **A test box for every change, every CI check and every agent**:
   `bash tools/container/remote.sh box up` starts your own copy of the app
   in Docker on the server, with sample data, no network, nothing of the
   user's. **Ask works there for free**: a fake Anthropic API in the box
   (`tools/fake_anthropic.py`) answers from the passages the app sends.
   Keep the `BOX name=… admin=… phone=…` line it prints: **admin** is "this
   PC", **phone** is a mechanic's phone; `remote.sh tunnel <name>` (in the
   background) puts both on the PC's localhost for the browser pane.
   `remote.sh box check <name>` runs every CI check inside it, `remote.sh
   box exec <name> python tests/test_records.py` one suite; `box down
   <name>` when finished -- your box only, several chats share the server.
   Hand agents the `BOX` line; QA agents read `.claude/qa/RUNBOOK.md`.
   **How-to and rules: `tools/container/README.md`.** A box is a snapshot
   of the working tree: after changing code, `down` and `up` again.
2. **The real index, read-only**: `bash tools/container/remote.sh run python
   eval_wis.py` (or `eval.py`) runs a copy of the branch with the live app's
   venv against the live index. Free, read-only commands only.
3. **Windows Sandbox for the installer** (`tools/sandbox/start.ps1`): the
   real MSI on a clean, throwaway Windows, only when packaging, the wizard
   or the tray changed. It is the one test on the PC, and it leaves nothing
   behind (delete `.sandbox/` after).

Never test against the live app (port 8756 on the server), its index or its
`~/.autorundown`, and never run the free suites, `dev.py` or a server on the
PC: use a box. Show the user a change by giving them the box's admin (or
phone) address through the tunnel. When you finish: `box down`, stop the
tunnel, `remote.sh clean` after an image build.
**The user prefers local sessions to cloud sessions (2026-10-09): never start
a cloud session or remote agent without asking.**

---

## Commands

```bash
python serve.py                                   # web UI, localhost + LAN
python serve.py --https                           # TLS from a local CA (tls.py)
python -m autorundown.launcher                    # what the Windows shortcut runs
python ingest.py --archive <dir> --index index.db # build index (~40s)
python ingest.py --archive <dir> --repath         # fix archive path only
python ask.py --vehicle f-150 "<question>"        # CLI, costs money
python ask.py --vehicle f-150 --search "<terms>"  # keyword only, FREE
python ask.py --usage                             # spend, by source and user
python remove_manuals.py --doc-id <id> [--compact]  # remove a LEMON / folder manual (--compact: shrink the index)
python remove_manuals.py --source mercedes-wis    # remove all WIS (never one model)
python rebuild_wis.py                             # replace the WIS part in place (keeps other manuals + spend log)
python corpus_stamp.py --check <corpus> --index index.db   # exit 10 = the index already holds it unchanged
python extractor/vm_pipeline.py --status --out-root <dir>  # what has been extracted (extraction_state.json)
python charm_download.py --make "Mercedes Benz" --year 1987 --car "<CHARM name>" --torrent <operation-charm.torrent> --plan
                                                  # one car from CHARM's swarm: --plan sizes it; without it downloads (never seeds)
python dev.py                                     # FREE, throwaway instance, :8757
claude mcp add autorundown -- python mcp_server.py   # FREE, Claude looks things up in the running app (needs `pip install mcp`)
python dev.py --fake-api                          # FREE, Ask answered by tools/fake_anthropic.py (all 4 providers)
python dev.py --fake-vm                           # FREE, Mercedes VM tab runs tools/fake_extractor
python eval.py                                    # FREE retrieval check (F-150)
python eval.py --answers                          # PAID, prints estimate
python eval_wis.py                                # FREE, WIS retrieval + wrong-vehicle guards

# free test suites (CI runs all of them)
python tests/test_citations.py                    # _verify_citations (<1 s)
python tests/test_records.py                      # `records` importer
python tests/test_access.py                       # admin/sign-in QRs/limits/keys/HTTPS (~4 s)
python tests/test_lemon_import.py                 # LEMON import source (~3 s)
python tests/test_lemon_catalogue.py              # LEMON tab's catalogue tree (~3 s)
python tests/test_catalogue_suggest.py            # car box: LEMON cars not downloaded, Add this car (~5 s)
python tests/test_remove_manuals.py               # removing manuals (~20 s)
python tests/test_wis_links.py                    # WIS cross-refs/diagrams/codes/oil (~5 s)
python tests/test_wis_tables.py                   # Torque/Capacities tabs: job values, car's column, fluids (~5 s)
python tests/test_parts_diagrams.py               # Parts tab: EPC drawings, browse by group (~10 s)
python tests/test_synonyms.py                     # shop words -> WIS and EPC words (<1 s)
python tests/test_job_numbers.py                  # old job numbers (67-200), title matches in search (<2 s)
python tests/test_fake_api.py                     # Ask end to end vs the fake API (~5 s)
python tests/test_providers.py                    # Ask on all 4 AI providers vs the fakes (~20 s)
python tests/test_epc_join.py                     # EPC parts joined into WIS cars (~5 s)
python tests/test_vm_jobs.py                      # VM import WIS/EPC/Both + progress, fake extractor (~12 s)
python tests/test_extraction_ledger.py            # a re-run pulls/builds/imports only what is new (~2 s)
python tests/test_suppliers.py                    # parts suppliers: built-in list, by make, Shop setup's checks (<2 s)
python tests/test_handoff.py                      # phone -> desk cars: who sees what (~2 s)
python tests/test_manager.py                      # account levels: a manager adds/removes their cars, nothing else of the PC's (~10 s)
python tests/test_history.py                      # question history: answers kept whole, who sees what (~2 s)
python tests/test_chat.py                         # AI chat follow-ups vs the fake API, who may follow up (~5 s)
python tests/test_chat_ui.py [--index <db>]       # AI chat reads top to bottom, earlier replies reshow, no AI in Keyword search, voice (~20 s, Playwright)
python tests/test_numbers.py                      # typed part / document numbers stay whole; words stay words (<1 s)
python tests/test_part_procedures.py              # a part's repair procedures: own group first, jobs first (<1 s)
python tests/test_vin.py                          # VIN check digit, I/O/Q, typos (~5 s)
python tests/test_vin_scan.py [--n 8]             # Scan VIN on generated barcodes/labels (~1 min, Playwright)
python tests/test_ui_picks.py [--index <db>]      # UI sends the car it shows (~3 min, Playwright)
python tests/test_car_history.py [--index <db>]   # recent cars: re-select sends the same car (~10 s, Playwright)
python tests/test_answer_tabs.py [--index <db>]   # one question fills the right box's tabs (~15 s, Playwright)
python tests/test_phone_ui.py [--index <db>]      # phone: reading view, turning, Back with a pop-up, diagram viewer (~15 s, Playwright)
python tests/test_drawing_ui.py                   # Manual contents, drawing picks (red, several, narrow the list), divider (~30 s, Playwright)
python tests/test_parts_list.py                   # copy digits, superseded tags, Add, the parts list pane by section (~30 s, Playwright)
python tests/test_rebuild_wis.py                  # WIS rebuild keeps EPC, other manuals, spend log (~5 s)
python tests/test_charm.py                        # one CHARM car: reader, plan, download, import, refusals (~10 s)
python tests/test_lemon_zip.py                    # "Add a car": LEMON zip found, unsafe zips refused, unpack + import (~10 s)
python tests/test_parts_fit.py                    # parts pages/lines that fit the car: cut code lists, other models' lines (<1 s)
python tests/test_load.py                         # many mechanics at once: Ask threads + busy, cached vehicles and labour (~10 s)
python tests/test_parse_sids.py                   # RTF stubs: hotspots are neither text nor graphics (<1 s)
python tests/test_lemon_tables.py                 # LEMON cars' Labour times and Parts tabs from their own tables (<1 s)
python tests/test_validity.py                     # WIS Validity lines: a wagon gets no sedan-only page, and back (<1 s)
python tests/test_linux_server.py                 # Linux server: Mercedes folder, Nashorn Java for the VM pull, systemd unit (<1 s)
python tests/test_tailnet.py                      # this PC's Tailscale name accepted, no other .ts.net name (~2 s)
python tests/test_mcp_server.py                   # MCP server: GET-only allow-list, no paths, every tool over stdio, read_figure images (~15 s)
python tests/test_ocr.py                          # scanned pages' OCR lines: searchable, never a value or a part number's proof (<2 s)
python tests/test_launcher.py                     # background launcher: always exits after a stop, stacks logged if forced (~20 s)
python tools/check_js.py                          # index.html's JS parses (needs node)
python tools/make_icons.py                        # the app's icons (web/icons/), drawn from code

# sample data and tools
python tools/make_sample_corpus.py                # stand-in WIS corpus -> sample_corpus/
python tools/make_sample_lemon.py                 # stand-in LEMON archive -> sample_lemon/
python tools/make_sample_epc.py                   # stand-in EPC parts + drawings -> sample_epc/ (dev.py ingests it)
python tools/make_sample_charm.py                 # stand-in CHARM torrent data -> sample_charm/ (dev.py's CHARM card uses it)
python tools/readme_gifs.py --url <box admin url>  # README GIFs -> docs/images/ (free; --answer is PAID)
python tools/build_lemon_catalogue.py <lemon/index.json>  # rebuild the catalogue snapshot
python extractor/parse_links.py                   # rebuild wis_links.sqlite (offline, ~1 min)
python tools/wis_job_numbers.py --index index.db [--apply]  # add "Job no.: 67-200" to an existing index's WIS pages
python tools/wis_validity.py --index index.db [--apply]     # WIS Validity lines into page_validity (the server does it once by itself)
python tools/wis_ocr.py run --index index.db --doc-id <doc>   # OCR a manual's scanned figures -> <corpus>/ocr.sqlite (needs Tesseract or RapidOCR)
python tools/wis_ocr.py apply --index index.db --doc-id <doc> [--apply]  # its text into the pages as "OCR: " lines; then eval_wis.py

# test environments
bash tools/container/remote.sh box up              # test box (Docker on ubuntuserver): admin + phone ports
bash tools/container/remote.sh tunnel <name>       # its ports on the PC's localhost (background)
bash tools/container/remote.sh box check <name>    # every CI check inside it (~35 s)
bash tools/container/remote.sh box down <name>     # when finished; `remote.sh clean` after an image build
bash tools/container/remote.sh run python eval_wis.py   # FREE, read-only, the live index on the server
bash tools/container/remote.sh server-test [--ubuntu 24.04]  # install.sh on a systemd+SSH Ubuntu container (needs network, ~3 min)
powershell -File tools/sandbox/start.ps1 [-Source] # fresh install in Windows Sandbox, :18756
```

**`python dev.py` is what a test box runs** (never on the PC). It builds sample data (invented text) into
`.dev/`, runs with its own `AUTORUNDOWN_HOME` there and serves on
localhost:8757, so the real index, spend log and the real server on 8756 are
never touched. It drops every provider's `*_API_KEY` / `*_BASE_URL`, so Ask
costs nothing unless someone types a key into its Shop setup. `--fake-api`
(what a box runs) points all four providers at `tools/fake_anthropic.py` on
port+1 (`ANTHROPIC_BASE_URL`, `GEMINI_BASE_URL`, `XAI_BASE_URL`,
`DEEPSEEK_BASE_URL`), so Ask runs its whole real path -- planner, search,
`_verify_citations`, spend log, UI -- with made-up replies on any provider,
and even a real key typed into Settings goes only to the fake (only the
Anthropic key is preset; type any dummy key for the others). Words in a
question pick the rare paths on every provider (`fake:badcite`,
`fake:steps`, `fake:notfound`, `fake:refusal`, `fake:error`,
`fake:nocredit`, `fake:slow`, `fake:malformed`, `fake:otherengine`). It proves the app's plumbing,
not the real model's judgement: prompt changes still need one scoped paid
answer. One of the three sample LEMON
vehicles is imported, two are left for the import page; `--empty` gives the
first-start checklist, `--reset` rebuilds. The sample WIS corpus uses the
real model catalogue when `../Mercedes Documents/autorundown_out/wis_applic/models.jsonl`
exists, so the picker and VIN lookup behave as on the real corpus; the
document text is always invented.

The Mercedes WIS pipeline (VM -> corpus -> index) and its commands are in
`docs/notes/wis-source.md`. One rule from it belongs here:

**Never rebuild by copying `index.before-wis.db` over `index.db` by hand.**
The spend log (`usage_log`) lives inside the index, so that silently deletes
every paid question asked since the backup — it happened on several rebuilds
in this project before `rebuild_wis.py` existed. It also deletes the EPC
parts catalogue and every manual imported after the backup -- which is what
`rebuild_wis.py` itself did until 2026-10-16. **The script now removes WIS
in place** (`remove_manuals.py --source mercedes-wis`) and re-ingests; it
never reads the backup, refuses a corpus that is not WIS, and checks every
other manual's page/chunk counts and the spend log before and after
(`tests/test_rebuild_wis.py`).

---

## Spend discipline — read this before running anything

The user pays per API call and has said so directly. Earlier in this project
~87% of all spend was *testing*, not use. Rules:

- **`python eval.py` is free** (no API calls). Run it freely after any change
  to extraction, indexing, chunking, or search.
- **`python eval.py --answers` costs ~$0.08 (Haiku) to ~$0.36 (Sonnet).**
  Only after changing prompts, the answer schema, or models. Not routinely.
  Scope it: `--case <id> --model claude-haiku-4-5` is ~$0.01.
- **Test Ask in a test box, where the fake API answers it** (or inject a
  payload into `renderAnswer()` from the console) rather than asking a real
  question. Free, and it exercises the same code.
- Every paid call is logged to `usage_log` in the index; `ask.py --usage`
  attributes spend to `web` / `cli` / `eval`.

---

## Architecture

```
autorundown/
  importers/       archive-specific code lives ONLY here
    base.py          Importer interface + VehicleRecord / PageRecord
    lemon.py         LEMON HTML manual archives
    records.py       normalized corpus: records.jsonl + manifest.json (WIS)
    folder.py        generic fallback: HTML / text / PDF
    data/            hand-made reference tables (years, engines, US years, LEMON catalogue)
  extract.py       HTML -> text; tables -> pipe tables; image + link refs
  index.py         FTS5 schema, chunking, dedup, connectors, usage log, migrations
  search.py        BM25 + mandatory vehicle filter, scopes, round-robin merge
  synonyms.py      shop words -> manual words for keyword search
  numbers.py       typed part numbers (one term, every printed form) and document numbers
  part_procedures.py  a parts subgroup's repair procedures: its group's manual pages by name
  query.py         planner + answerer + citation / other-vehicle checks
  providers.py     the AI providers (Anthropic SDK; Gemini, xAI, DeepSeek over HTTPS),
                   their models, prices, schemas and errors
  server.py        FastAPI local server; admin-only routes, hardening
  auth.py          the PC is admin; account levels (mechanic, manager); sign-in QRs (grants), tokens, caps
  handoff.py       cars a phone sends to the desk (auth.db `handoffs`)
  qr.py            QR codes as inline SVG (segno, pure Python)
  tls.py           local CA for --https
  config.py        ~/.autorundown/config.json (AUTORUNDOWN_HOME)
  importer_jobs.py import / remove / VM jobs started from Shop setup
  lemon_catalogue.py  LEMON torrent catalogue tree and picks; LEMON / CHARM page links, zip names
  lemon_zip.py     a LEMON car's zip from Downloads: found, checked (untrusted), unpacked
  lemon_tables.py  a LEMON manual's own Labor Times / Parts Information tables, for those tabs
  suppliers.py     the parts list's "Find it at" links: supplier search addresses, by make
  charm.py         Operation CHARM's data (SquashFS + LMDB) read a piece at a time; LEMON-style export
  charm_fetch.py   CHARM torrent pieces from the swarm (libtorrent, never seeds) or a local copy
  wis_links.py     WIS cross-refs, diagram hotspots, oil, labour
  wis_original.py  WIS "Original layout" renderer
  html_original.py LEMON / folder pages' "Original layout": the page's own HTML, allow-listed
  launcher.py autostart.py mdns.py   Windows tray, start at sign-in, autorundown.local
  web/index.html   the whole UI, one file
```

Everything downstream of `importers/` reads only the normalized records. A new
archive format = one new `Importer` subclass, nothing else changes. Keep that
boundary.

---

## Decisions already made — do not silently undo these

**No OCR -- except WIS's scanned pages, by hand, never a source.** The
archive is HTML, not scans. Spec tables are real `<table>` elements. The
W201-era WIS pages are scans, though, and the user asked for OCR on them
(2026-12-07): `tools/wis_ocr.py` (offline, an engine the user installs)
adds "OCR: " lines that make a page findable; the answer model, the
part-number check and the value tabs never read them (`ocr_text.py`,
`tests/test_ocr.py`). Claude sees the pictures through the MCP server's
`read_figure`. (`wis-source.md`, "Scanned pages")

**No embeddings.** BM25 + Claude-generated search terms. Manual text is dense
with exact tokens (`3.5L`, `coil-on-plug`, part numbers) where BM25 wins, and
this avoids a multi-GB model download. Add vectors *alongside* only if
retrieval starts missing on vague questions — measure first.

**Vehicle filter is applied in SQL before ranking**, not as post-filtering. A
wrong-vehicle spec must never be a candidate.

**Citations are verified, not trusted.** `_verify_citations()` drops any page
or figure the retrieval did not actually return, and withholds an answer left
with no surviving citation. This is the core safety property — a confident
wrong torque is worse than no answer. Do not weaken it.
Steps carry no citation of their own, so they never count as one: an
answer of steps whose cited pages were all invented is withheld, steps and
all (the user's rule, 2026-10-11: "only answers that have sources behind
it"; before, a steps-only answer survived with no citation). Tests:
`tests/test_citations.py`. A part number in the answer's text or a spec must
be printed on a page it cites (`_check_part_numbers`, 2026-10-28: Haiku named
the rear pad kit, from an uncited page, as a superseded front pad); one that
isn't is taken out and said so. Not yet seen on a paid answer -- if the model often
leaves `source_pages` empty on procedures, they will now show as withheld.

**Retrieval merges round-robin, not by global score.** Global ranking let one
half of a two-part question crowd out the other ("how much oil AND drain plug
torque" returned only the oil). Regression test: `multipart-oil-and-torque`.

**A scope is searched in one statement, ranked per bucket** (2026-10-09,
QA finding M13). FTS5 finds and scores every match in the whole index
before the `doc_id` filter applies, so one query per bucket did that
whole-index work 12-14 times for a generation (7-20 s per keyword search on
a full-size synthetic index). `search._run_scope` runs AND once over
`doc_id IN (…)` with `ROW_NUMBER() OVER (PARTITION BY doc_id …)`, then OR
only for the buckets that came up short -- the same filters, still in SQL
before ranking, and only the general bucket type-narrowed. Checked against
the old per-bucket code on that index: 42 searches, identical rows; median
1.37 s -> 0.80 s, worst 9.8 s -> 1.3 s. Not done: a `doc_id` column inside
the FTS table (narrows inside FTS5; ~10x more, but rebuilds the FTS table).

**The answer points at the manual page; it does not retell it** (the user,
2026-10-13: "it gets really messy having AI respond and have a bunch of images
on the side ... it's more to provide the correct document"). An answer is one
to three sentences, a table of the values the job uses (`specs`), and
`document_page` -- the procedure page for "how do I", the spec page for a
value -- which the UI opens on the right (on a phone, 700 px and less: loaded
into the "Document" view with a dot on that segment, opened by the answer's
"Open manual page" button, so it does not cover the answer; Back or a swipe
returns). An answer with no page clears the panel to "No manual page for this
answer". A withheld answer (`caveats` ends "Answer withheld: …"; there is no
separate field) is headed "No checked answer — the AI's sources couldn't be
verified", with "Search the manual instead", never "Not found".
The phone layout (car line + full-screen car sheet, Answer | Document, docked
question, bottom tab bar) is CSS under `@media (max-width:700px)` plus
`openRight`/`openSheet` in `index.html`; 701-900 px keeps the slide-over panel. Turning the phone keeps the page open (Document view <-> slide-over, `placeForWidth`); Back with the reference pop-up or the diagram viewer open closes that first (`dialogHistory`); on a phone with no saved choice a page opens in Reading view (the original fitted to a phone is ~5 px). `tests/test_phone_ui.py`. `steps` is left empty by the prompt and not rendered; the
side panel of "diagrams from cited pages" is gone; `figures` survive only as
links to a diagram on another page. `document_page` is checked like any
citation in `_verify_citations` (invented -> dropped, falls back to the first
real cited page; never counts on its own). A value is never "see Fig 15" --
that rendered in big type as though it were a torque. **Not yet tried on a
paid answer.**

**The extractor never powers the VM off; the user picks and checks the VM;
every run can be cancelled** (2026-10-16). A forced power-off after the
database didn't answer left the real VM's Windows 7 in Startup Repair. Now
`vm_down` saves the VM's state when ACPI shutdown doesn't finish, a saved
state is resumed (not discarded), and Windows not starting (Guest Additions
run level) stops the run with a screenshot of the VM's screen. Do not bring
back `controlvm poweroff` or `discardstate`. Before a run boots the VM it
takes its own snapshot ("AutoRundown-auto-…", one per 6 h, never deleted
automatically) and Shop setup can roll back to any snapshot, snapshotting
the current state first. The VM is chosen as its `.vbox` file in a
browser like the Folder tab's (the user, 2026-10-23: no list filled in for
them), remembered as `Config.vm_file`; nothing is preselected, and a VM
VirtualBox doesn't know is refused (never registered for them). Every
program a job starts is started with no terminal window (`NO_WINDOW`;
the installed app opened one per VBoxManage / Java call);
`vm_pipeline.py --check` (and `--check --boot`, "Test the VM") gates a run;
Cancel stops the pull and shuts the VM down cleanly, and the extractor stops
by itself if the server goes away. Details: `docs/notes/importing.md`.

**One question fills the right box's tabs, without another AI call**
(2026-10-16, the user's request). The right box has tabs -- Manual page,
Parts, Labour times, Capacities, Torque specs; on a phone they are the bottom
bar and open the Document view. Every Ask searches Parts and Labour with the
AI's own search terms (`queries`), every Search with the words typed
(`/api/search` `also=`, merged round-robin). The user chose this over the AI
writing each tab: 3-5x the spend, and it would retell the manual. Do not add
per-tab AI calls. Details: `docs/notes/epc-source.md` ("Result tabs").

**A paid answer is kept and shown again for free** (2026-10-23, the user:
"if we are having people pay for ai requests then it should be
retrievable"). Every Ask is stored whole in `auth.db` `history`
(`history.py`); opening it from History redraws the stored answer and
never calls the AI again. Who sees which entries follows sign-in (the PC
all, a mechanic their own). Do not make "open from history" re-ask.
Tests: `tests/test_history.py`. Details: `epc-source.md` ("Wider, Clear
question, History").

**AI chat: follow-ups answer from the manual only, checked like the first
answer** (2026-10-25, the user's request). The left side has two tabs, AI
chat and Keyword search. A chat's first answer is the usual brief + page;
a follow-up ("tests 1-4 OK, 0 V at A5 -- the culprit?") is answered from
the passages with `FOLLOWUP_SYSTEM`, the pages the chat cited sent again
from the index, through the same `_verify_citations` and checks. A chat is
one `history` entry; a follow-up's car and earlier turns come from that
entry, never from the request. Earlier answers are never a source. The
chat reads top to bottom (2026-10-30); a tap on an earlier reply shows its
page and tabs again with no AI call (`selectTurn`); Keyword search shows no
model or spend; the mic is the browser's speech to text and never sends. Do not
let a follow-up skip a check or answer from general knowledge. Tests:
`tests/test_chat.py`. First paid chat (Haiku, $0.032): an F-150 J2 reading
of 50 ohms was answered "go to J3", the page's own branch. Details:
`epc-source.md` ("AI chat and Keyword
search").

**An answer also sees the procedures its pages link to; still one AI call**
(2026-10-17, the user's request). Search finds only pages sharing the
question's words, so "replace oil level sensor" never reached "Remove/install
bottom part of oil pan", which its page links. `query.with_linked` adds the
in-scope AR/BA/BF documents linked from the top 3 pages *about the question*
(a title word in common; `_fits_car` = search's engine/code filters),
at most 4, after the first 6 passages, each leading with its tables' values
for this car (`wis_tables`), marked "linked from page N". Haiku still left
the pan screws out (twice, even with a prompt line asking), so
`_add_linked_torques` adds a cited page's linked torques after the model,
like `_add_omitted_parts` (`added_linked`, said in caveats). Checked with
Haiku: sensor 10 Nm + pan screws 14/10 Nm + drain 30 Nm, ~$0.018 per answer.
Tests: `tests/test_wis_tables.py`.

**Torque specs and Capacities show the job's values, in the car's column**
(2026-10-16, found on the live W210 index: "Oil level sensor … 20 Nm" was
the screw plug's 20 Nm -- a flattened table row put a value next to the
next row's name -- every engine's column side by side, and transmission
values for an oil level sensor from the old "+ torque" keyword search).
`/api/values` reads the answer's pages (or the top search hits) and, for
WIS, the AR/BA/BF/BE documents they link to (in scope only); WIS tables are
read from their SIDS layout (`wis_tables.py`: row and column kept, a column
kept only if its label fits the car -- `label_fits`, English and German
labels, "except", conditions shown as "Only for: …"; a dash is never a
value; a row it can't pair is left out, never guessed). `/api/fluids` is the
car's fluids card from WIS's capacity sheets (BF..-P-1000) with the oil
sheets (MB 229.x); none for ATF (per gearbox) or for cars WIS has no sheet
for (the W201). Other manuals use the text lines (`value_lines`), which no
longer give "Stage 1 Nm 20" as 1 Nm or a quarts column as litres. Do not go
back to keyword-searching these tabs. Tests: `tests/test_wis_tables.py`,
`test_answer_tabs.py`.

**A VIN is checked before it is decoded; a scanned one is never searched
by itself** (2026-10-16). `vinCheck()` (index.html, `vin-check` block):
I/O/Q refused with the fix offered; every 17-character VIN that is not a
FIN must pass its ISO 3779 check digit, else only the series is used (no
variant, engine or year) -- one-character typos named other cars with
other engines. Do not narrow it to WMIs starting 1/4/5: Mercedes' US VINs
start W. Scan VIN reads the photo in the browser (vendored zxing-wasm +
tesseract.js under `web/vendor/`, served by `GET /vendor/`, no CDN, no
upload route, no AI) and only fills the box; Find picks the car. Tests:
`tests/test_vin.py`, `tests/test_vin_scan.py`, `test_ui_picks.py` part 7.
Details: `vehicle-selection.md`, `shop-network.md`.

**Only the chosen car's values, checked after the model.** The user typed
"2001 E 320 4MATIC" (W210, M112) and got torque values for every W210
engine: a page listing M112, M113 and OM613 rows passes the SQL engine
filter because it names the M112 too, and the model copied every row.
`ANSWER_SYSTEM` now says to give only this vehicle's rows, and
`query._drop_other_vehicles()` enforces it like the citation check: a spec
whose `applicability` (+ name) names engines (`M113`, `OM 613`, `engines
112, 113`, `113.940`) or model codes of this series (`210.082`) and none of
the car's is removed. Unnamed, "all engines" and anything with "except" stay.
Only when a car or engine is chosen (`vehicle_codes()` is None for the whole
generation). Removed specs come back as `other_vehicle_specs` and render
collapsed ("2 values for other engines or models — not your car, hidden");
if nothing else is left the answer becomes not-found. Tests in
`tests/test_records.py` ("answers keep only the chosen car's values"). On 22
paid answers (agent review, 2026-10-28) no other car's value reached an
answer, but the check never had to remove one, so it is still unproven on a
real reply.

**A parts catalogue is joined into the manual's car at query time, and
its page numbers are prefixed** (2026-10-14). EPC builds its own vehicles;
`index.link_sources` gives a WIS car the EPC vehicles of the same
`model_code` (`joined_ids`) and the EPC engine buckets of its variants'
engines (`engine_joins`), and `scope_ids` adds them after the car's own
engine buckets, searched as a separate group appended after the manual's
results (the manual's top N never changes) and held in their own FTS
table (`parts_fts`; BM25 statistics are index-wide, and in `chunks_fts`
EPC shifted WIS rankings even with no join); the joined EPC vehicle is
left out of `/api/vehicles`.
Only `doc_type "parts"` vehicles are ever joined in. **EPC page numbers
are `P<dok_id>`** (`SOURCE_PAGE_STYLE` / manifest `page_no_prefix`):
page_no is the citation key, and an unprefixed EPC number could equal a
WIS DokID and verify a citation against the wrong page. Do not drop the
prefix. Tests: `tests/test_epc_join.py`. Details: `epc-source.md`.

**Parts the answer left out are added, checked after the model**
(2026-10-15). Two paid answers gave only the pencil-type glow plug for a
C 220 CDI and left out the standard one (A 001 159 66 01, "all models")
that the passage showed -- the second despite a prompt line to list every
current number. `query._add_omitted_parts()`, like the two checks above:
on parts pages the answer cites, every current line (no "replaced by")
that fits the chosen car ("all models", or its exact model/engine code)
and is not named in the answer is added as a spec citing that page, said
in `caveats`, and listed in `added_parts`. Only when a car or engine is
chosen, and only lines whose name shares a word with the question or the
planner's queries (less generic words like "brake", "front": a "front brake
pads" answer had calipers, disc and screw added, 2026-10-28). Tests: `tests/test_citations.py`, and end to end through the fake
API (`fake:onepart`) in `tests/test_epc_join.py`.

**The right box's tabs are plain, and labour shows the job** (2026-10-16,
the user's list). Capacities and Torque specs are one table each (Fluid /
Capacity, Part / Specification: `search.value_row`, the value as printed,
no paragraph). Labour times show the job a question names
(`wis_links._rank_labour`), both gearboxes' versions where they
differ -- the car box does not know the gearbox; other matches fold away.
Before a question the tab is the car's book to browse, group > subgroup >
operation (`wis_links.labour_tree` / `lemon_tables.labour_tree`,
`/api/wis/labour?browse=1[&group=]`, a group fetched when opened; the user,
2026-11-04), and below a question's result as "Browse all labour times".
A WIS row with scope text has "What it includes" (includes / only after
diagnosis / does not include / notes, fetched on tap from
`/api/wis/labour/{doc}/detail`; 2026-11-05). The Manual contents open with
"Service schedule (ASSYST)" and "Service bulletins" (dated, what each
replaces), and a WIS page says its kind and date (`doc_info`). All three
come from tables `pull_vehicles.js` pulls since 2026-11-05: **they appear
only after a new VM pull** (`wis-source.md`, G1-G3).
The Labour times and Option codes buttons beside VIN are gone (Option codes
entirely: nobody knows them; a data-card read may bring them back). Tests:
`tests/test_wis_links.py`, `tests/test_epc_join.py`, `test_answer_tabs.py`.
Details: `wis-source.md`, `epc-source.md`.

**Four AI providers, one set of checks** (2026-10-16). Anthropic (default),
Google Gemini, xAI and DeepSeek answer through `providers.call`; switching is
the Shop setup setting `Config.provider`. The citations rule is unchanged and
provider-blind: whatever answered, the reply is validated against the same
schema (malformed → "no parsable answer", never a crash) and then goes
through `_verify_citations`, `_drop_other_vehicles` and `_add_omitted_parts`
exactly as before -- do not move any of them into a provider, and do not
skip one for a provider. The Anthropic request is byte-for-byte what it was
(recorded and compared; again for SDK 2.x, 2026-10-21: same body, the key
now in `Authorization: Bearer`, API version 2026-10-21 -- `anthropic<3`
until the next major is recorded the same way). The others use the stdlib (no `openai` /
`google-genai` in the MSI). Prices carry the date checked and their source;
an unknown price is logged as NULL ("cost not tracked"), never guessed.
Keys are per provider, entered in Shop setup, never fetched or sent to a
phone. The question box's model menu lists every model of every provider
with a key (less `Config.hidden_models`, never the default); the model
picked decides the provider, and `pick_key` is asked for that provider.
The shipped default is Sonnet 5 (the user: Opus is overkill). Newer models
come from the provider's own model list (Shop setup, a free GET) and are
added by hand; an added model has no price (NULL, "cost not tracked") and a
Claude one gets the plain request -- never guess a price for it. Tests: `tests/test_providers.py`; details and what is unverified
(no real call to Gemini/xAI/DeepSeek yet): `ai-providers.md`.

**Prompt rules that exist for a reason** (in `ANSWER_SYSTEM`): never convert
units; one entry per fastener; a conflict is only *same unit, different
number* — different units are the same spec written twice; answer every part
of a multi-part question; shop words are not manual words ("cam magnet" =
camshaft solenoid: a passage covering the part under the manual's name is
the answer -- 2026-10-17, a 2014 E 350 "replaced cam magnets" was "not in the
archive" with "Remove/install solenoid camshaft" as passage #1; with the
rule Haiku answered from it, 4 Nm + 60°, and the W210 oil level sensor
answer was unchanged); everyday, American and British names count too
("front window" = windshield/windscreen, molding = moulding), judged by what
the part is, and the planner makes one query with the manual's likely name;
a question that only names a part wants its part numbers (and the fitting
page), the likeliest reading if ambiguous, never "not found" for wording
(2026-10-24: a W201 "Front window molding clip" was "not found" by Haiku
three times with CLIP, GARNISH MOULDING BELOW WINDSHIELD in its passages;
with both rules: A 201 988 05 78 up to chassis A 179755, A 124 988 21 78
from A 179756, ~$0.02). Each of these fixed an observed failure.

**Licence: MIT, "Copyright (c) 2026 cquester"** (the user's choice,
2026-10-08). It covers this repo's own code and docs only. Never commit
Mercedes software (`tbjdbc.jar`, the EWA JRE) or anything extracted from
WIS/EPC (records, images, VIN tables, raw TSVs) — no licence makes that
redistributable. `importers/data/*.csv` is hand-made reference knowledge and
NHTSA-derived years, which is why it is allowed.

More decisions of the same weight, each with the failure that caused it, are
in `docs/notes/`. The ones most likely to be undone by accident:

- **WIS's own "Validity:" line narrows search by body** (2026-11-04):
  "Applies to" is the filing, "Validity: MODEL 210.0" what WIS says a page
  is for; a wagon got sedan-only pages and back. `validity.py` reads it into
  `page_validity` (its own table: filling it never rewrites pages); a page
  naming the car's series and none of its codes is left out. Anything it
  can't read keeps the page ("except", a line naming no model). An engine
  page's title models count too ("Engine 102 … Models 210, 310": the vans'
  carburettor, not a 190 E's). Filled at ingest, or once in the background
  on an older index. (`wis-source.md`)
- **A title match only breaks ties in keyword search** (x1.05, 3+ words,
  `search.title_fit`); bigger boosts or two-word searches lost `eval_wis`
  cases. Old job numbers ("67-200") come from WIS figure names, only where
  the title's job agrees. (`wis-source.md`)
- **WIS model filing uses schema 1.2's WS/WC join, checked against page
  text** (98.4% wrong-vehicle under 1.1); `eval_wis.py` checks page *text*,
  never buckets. Slash lists like `MODEL 639.601/603` are variants, not
  series. (`wis-source.md`)
- **Do not look again** for per-variant model years in WIS, for EPC data
  cards (access-protected: a deliberate lock, do not get around it), or for
  option-code texts in EPC (they come from WIS). (`vehicle-selection.md`)
- **Years come from the hand-made `importers/data/mercedes_years.csv`**,
  filtered exactly; WIS catalogue dates are documentation validity and hide
  cars. Add a row when a new model appears. (`vehicle-selection.md`)
- **`_variants` order is the server's order — never sort it in place** (the
  E 500 → E 63 AMG bug); `tests/test_ui_picks.py` guards it.
  (`vehicle-selection.md`)
- **Recent cars store the structured pick, re-checked on use** (2026-10-16):
  `autorundown.carHistory.v1` keeps doc, variant index *and name*, engine,
  year, label, VIN; a re-select whose variant name no longer sits at that
  index falls back to the whole series and says so, and always goes
  through `applyCar`. Never re-pick from the stored label text.
  `tests/test_car_history.py`. (`vehicle-selection.md`)
- **A VIN sends the engine of the Baumuster it names** (`vin9_bm`), never
  the variant's first (320 prefixes sent a wrong engine until 2026-10-16);
  a Baumuster sold under several names gets all their engines. The live
  index gets `vin9_bm` at runtime from `vin2fin.json`. (`vehicle-selection.md`)
- **Admin = loopback peer AND loopback Host**; no reverse proxy on the same
  PC; no handler built from manual text. (`shop-network.md`)
- **Account levels: Mechanic, Manager; the owner is the PC** (2026-11-10,
  the user: a server with no screen made adding a car from another
  computer hard). A manager may use exactly `server.MANAGER_ROUTES` (Add a
  car: lemon-add, lemon-upload, the job's status -- no log, no path of the
  PC's) and `/api/manager/` (the cars *they* added, `auth.db cars_added`,
  and removing one of those). Keys, accounts, settings, other imports and
  the VM stay the PC's. Never widen a manager by prefix. **With sign-in
  off every device is a manager** (the user, 2026-11-10: "if they aren't
  going to secure the site"); its cars go on one shared list
  (`auth.ANYONE`) any such device may remove from.
  `tests/test_manager.py`. The owner from another computer is an SSH
  tunnel only (the user: "Lets just say ssh"): no Owner account level, no
  trusting a PC by its address. (`shop-network.md`)
- **Tailscale: the PC's own tailnet name, asked from Tailscale, never a
  pattern** (2026-11-11, the user: the PC now, the Ubuntu server later).
  `tailnet.py` reads `tailscale status --json` (`Self.DNSName`) in the
  background at start, and again at most once a minute when an unknown
  `.ts.net` name arrives; "anything under .ts.net" would let another
  tailnet's same-named machine through the rebinding check. A tailnet device
  is never admin (100.x peer). Never `tailscale serve` / Funnel in front of
  the app (a same-machine proxy). `tests/test_tailnet.py`. (`shop-network.md`)
- **The shop network stays on plain HTTP** (2026-11-10, the user: not
  pursued because every phone must install the certificate). The
  installed app never starts with HTTPS; `serve.py --https` and `tls.py`
  stay for anyone running from source. Phones' mic (AI chat) needs HTTPS
  and stays off there; copying part numbers has its own fallback.
- **Which API key pays is decided only in `config.pick_key`** (company key,
  or the signed-in mechanic's own in "A key per mechanic" mode, for the
  active AI provider). A mechanic with no key is refused -- never a fallback
  to another key, nor to their key for another provider. Keys never
  reach a phone (booleans, estimates only; the admin sees the last 4), and
  `usage_log.key_ref` tags spend with "company" / "user:<id>", never the
  key. Sign-in is by single-use 15-minute QR grants (hashes only), voided
  when the dialog closes. (`shop-network.md`)
- **WIS is never removed per model.** (`importing.md`)
- **A VM re-run does only what is new** (2026-11-05, the user: an hour every
  time "isn't ideal"). `extractor/ledger.py` keeps `extraction_state.json`:
  a pull is skipped while its script and files are unchanged, vehicle tables
  are pulled one by one (`vehicle_tables.json` + each table's `.sql`), the VM
  is not started when nothing is new, a build script runs only on new input
  or code; `corpus_stamp.py` skips the WIS rebuild / EPC re-import while the
  corpus is unchanged. A new table goes in `vehicle_tables.json`, never only
  in `pull_vehicles.js`. Never skip on the ledger's word alone -- every entry
  is checked against the files. (`importing.md`)
- **The app never downloads manuals from lemon-manuals.la by itself**
  (2026-10-09; clarified 2026-10-29, the user: the rule is that nothing is
  downloaded automatically -- people may pull data from there themselves).
  The server makes no request to LEMON; the user's own browser may ask the
  site if it is up (a favicon) and opens its page, and the user saves the
  zip. (`importing.md`)
- **"Add a car" opens LEMON's page; the user downloads** (2026-10-27).
  Which site is up is asked by the browser (`siteUp`, a favicon), never
  the server; CHARM's page is the backup when LEMON doesn't answer. The
  saved zip is untrusted (`lemon_zip.check`) and unpacked into
  `APP_DIR/manuals/<doc_id>/` with the download mark; the zip stays.
  Tests read `AUTORUNDOWN_DOWNLOADS`, never the PC's Downloads.
  "Upload the zip" (2026-11-05, for a headless server reached over SSH)
  sends it from the browser: `PUT /api/import/lemon-upload`, admin only,
  the one route above `MAX_BODY` (`UPLOAD_LIMITS`, streamed to disk),
  kept only if its folder names the car picked (`lemon_zip.same_car`).
  (`importing.md`)
- **Parts suppliers are links, never requests** (2026-11-08): the parts
  list's "Find it at" opens each supplier's own part-number search in the
  user's browser, chosen by the part's car's make (`suppliers.py`, Shop
  setup > Parts suppliers). No supplier offers prices without a partner
  agreement and several block automated requests; the server asks no
  supplier anything. Worldpac is left out until the user has looked into
  speedDIAL 2.0's API with Worldpac. (`epc-source.md`)
- **CHARM: one car from the swarm only, plan first, never seeds** (card
  hidden 2026-10-27, shown again 2026-12-05). The 4 KB/s upload cap
  counts payload only (`rate_limit_ip_overhead` off): counted with IP
  overhead it throttled the download to ~90 KB/s. Reads that need pieces
  ask for a whole pass's pieces at once, never one per image (the
  Corolla's big images cost ~1 min a piece). The `.torrent` is the one
  file from charm.li. Data from the swarm is untrusted: every offset is
  checked (`charm.BadData`). (`importing.md`)
- **The MCP server is read-only, loopback-only, and never Ask** (2026-11-15,
  the user: "only on this computer for now"; from outside it would be a
  connector, later). `mcp_server.py` asks the running app's routes, so
  it gets the same filtering; it does not read the index itself. A loopback
  request is admin, so it sends GET only, to `ALLOWED` (plus `/api/image`
  for `read_figure`, only for a figure the page lists). Never add a POST,
  `/api/ask` or an admin route there. `_verify_citations` doesn't run on
  Claude's own answers; `INSTRUCTIONS` carry the rules. Not in the MSI
  (`mcp` is a dev requirement). `tests/test_mcp_server.py`. (`shop-network.md`)
- **Embeddable Python, not a frozen exe; not a Windows service.**
  (`windows-installer.md`)

---

## Archive-specific traps

These are properties of the archive, discovered the hard way. A flat or
simple archive hides most of them.

| Trap | Handling |
|---|---|
| Each article filed under ~3.2 folders | dedup by content hash; citations name the canonical page |
| Manual contains other engines' pages (2,747) | flagged `other_variant` at import, excluded from search by default |
| Images flat *or* nested (`images/A/B/x.png`) | refs kept relative to `images/`, never basename |
| UI icons are `<img>` too | anything outside `images/` rejected |
| "Refer to: X" was a real link | preserved as `[[ref:N::label]]`, stripped before the model sees it |
| Connector IDs (`C906`) are bare text | indexed from page titles; 529 for the Ford, 0 for the Mercedes |

The Mercedes yielding zero connectors is correct, not a bug — a 1987 manual
predates the end-view format. Features here degrade quietly by design.

---

## Verifying changes

Everything here runs on the server (see "Testing a change"): the evals
through `remote.sh run`, the rest in a box through `remote.sh box exec` /
`box check`.

1. `python eval.py` — free, catches indexing/ranking/dedup/variant regressions
   on the F-150. `python eval_wis.py` — free, 28 WIS/EPC cases (~20 s): expected
   DokIDs plus wrong-vehicle guards that read page *text*. Guards that fail
   today are a ratchet (`KNOWN_BAD` ceilings): more offenders fails the run,
   fewer prints IMPROVED — lower the ceiling when it does.
2. The free suites in `tests/`, or all of CI at once in a test box
   (`remote.sh box check <name>`).
3. For UI work: drive a test box with the browser tools, and inject
   payloads into `renderAnswer()` rather than paying for answers.
   After any change to the vehicle picker (`#carInput`, Browse, VIN, the
   variant menu, `loadVehicles`, the recent-cars list -- that one also
   `python tests/test_car_history.py`): `python tests/test_ui_picks.py` — free,
   ~3 min, Playwright: run it in a box (`remote.sh box exec <name> python
   tests/test_ui_picks.py`, the sample index). A run against the real index
   would need Playwright on the server outside the live venv -- not set up;
   ask the user first. It loads the real page against the index
   (opened `mode=ro`; `--index` to point elsewhere), makes every pick the UI
   can make — typed queries, VIN and FIN, Browse + reload, every one-line
   suggestion (~2,500), every Variant option (~1,300), every US VIN prefix
   (~5,800, checked against `vin2fin.json`: Baumuster and engine sent), the
   VIN dialog sending what the box sends — and checks the `variant=` each
   sends against the stored `vehicles.variants`.
   Any non-GET or `/api/ask` request fails the run.
   A bare two-digit word is a year only when that finds cars ("09 e550"),
   else part of the name ("190 e 2.3 16" = the 2.3-16; it was read as 2016
   and found nothing until 2026-10-29).
4. For extraction changes: re-index (~40s) and re-run `eval.py`. Watch
   `unique_pages` — if it moves, dedup behaviour changed and that should be
   deliberate.
5. Only then, if prompts or schema changed: `eval.py --answers`.

Current baseline: 45,507 pages → 16,034 unique → 21,401 chunks, 189 MB, ~40 s.
Eval 7/7 on both Sonnet 5 and Haiku 4.5.

With Mercedes WIS (English, passenger mode, schema 1.3 with images) in the
same `index.db`: 272,607 records = 272,603 indexed + 4 figure-only, 531,847
page rows (x1.95), index 3.5 GB, ~6 min via `rebuild_wis.py`. Images live
outside the index: 272,181 graphics, 11 GB, in `wis_extract/images/`.
`index.before-wis.db` is the old pre-WIS backup (no longer used by the
script; it predates EPC and later manuals, so never restore it);
`index.v11.db` is the last schema-1.1 index, kept for rollback (both
gitignored). `eval_wis.py`: 28/28 pass, 26 known-bad guards within their ceilings (checked 2026-10-28).

---

## Known gaps

- `eval.py` cases are archive-specific (2015 F-150 page numbers). They will
  fail against any other archive; that is documented in the file.
- Sibling-engine pages exist in the main tree identified only by their title
  (e.g. "Generator - 2.7L EcoBoost"). The prompt requires flagging
  applicability, but this is prompt-level, not structural.
- The spend log lives inside the index. `rebuild_wis.py` and
  `remove_manuals.py` leave it in place; any *other* way of rebuilding
  (deleting `index.db`, copying a backup over it) still loses it.
- **The in-place WIS rebuild has not run on the real 3.5 GB index yet**
  (tested on sample data only). Removing ~530k WIS pages fires the FTS
  delete trigger per chunk, so expect it to take longer than the old
  backup restore; freed pages are reused by the re-ingest.
- **WIS retrieval is checked mostly by `eval_wis.py`.** 28 cases, 26
  known-bad guards left (other engines' documents in the general pool,
  engine buckets not type-narrowed, title-only applicability). The right page
  is found in every case but often at rank 4-7; one page can fill several of
  the top 10 as separate chunks (dedup is per chunk), visibly so in the UI's
  keyword list.
- **Answers over WIS: 22 paid questions so far** (agent review, 2026-10-28;
  19 Haiku 4.5, 3 Sonnet 5, W210/W203/W201 and the F-150, $0.63). No wrong
  torque, no unit converted, no other car's value; 17 right on the right
  page. The failures it found are fixed in PR 41 (drain plug withheld, a part
  number in the prose, the 2.3-16 page for the 8-valve, labour questions,
  added-parts noise) but **not re-asked on a paid answer since**. The answer
  prompt was tuned on LEMON HTML.
- WIS pages have no system taxonomy (`system` is left empty), so the
  connector index does nothing for that source (`/api/connectors` returns
  `[]`), as with the Mercedes HTML set.
- **The vehicle-type narrowing is a derived heuristic.** The thresholds
  (7+ bits = universal, ≥1% share, single-series documents) are fitted to the
  English corpus and verified on a handful of models. A general document with
  a type bit its model's own documents never carry is hidden — that is the
  point, but if WIS mis-flagged a genuinely relevant bulletin, it's hidden
  too. The "include other trims/engines" checkbox does *not* bypass this.
- **The W124 E-Class has no year range at all**, so it only appears under "Any
  year". One row in `W_Baumusterzeile` stamps it `1194-03-01` (a transposed
  1984) — the only implausible date in all 33,085 — and the importer refuses
  it rather than guessing. This is the one case where the year filter is
  *under*-inclusive, which is the unsafe direction. Fixed by the extractor
  ignoring out-of-range dates in the rollup; reported in `HANDBACK.md`.
- **The real corpus lives outside the repo** at
  `Mercedes Documents/autorundown_out/wis_extract/` (records.jsonl 861 MB,
  models.jsonl, manifest.json). Real numbers: `records_with_models` is
  197,658 — 72%, not the ~98% the IMPORT_SPEC example claims — and
  `model_series_count` is 406, not 190. Treat that example as illustrative.
- **Leftover font fragments** ("MATH A 10", "CLASSIC 12") show as their own
  lines on WIS pages; the "Tightening torques: Passenger cars: …" summary
  documents (e.g. 10010804) carry component names but no values — an
  extraction gap in the extractor, not a rendering problem.
- **4 wiring diagrams don't convert** (malformed DXF, e.g. 6/190775
  "Invalid group code VERTEX"); their records stay figure-only and dropped.
- **Scanned manual pages (classes 10/30, ~2,700 records for old cars) are
  findable by title only** — no text layer, and no OCR by decision.
- **Wiring diagrams rank behind text pages.** A component-code search
  (`X63/4 N3/10`) finds the W203 engine-CAN diagram at #7 with "All
  variants": every engine bucket gets a slot per round. Picking a variant
  narrows it.
- **Transmission-only documents stay general.** Most gearbox documents name
  their cars and are filed under them (schema 1.2); the ~700 that name only a
  transmission go to the general pool, since no car→gearbox map exists. The
  `MODEL 722` bucket is down to 1 page.
- **Engine-titled documents in the general pool.** Untied documents like
  "Repair notes for the cylinder heads … Engines 601, 602" still reach a
  petrol 190E. The type filter can't catch them (same vehicle-type bit);
  their applicability is visible and the prompt must flag it.
- **More buckets, slower search.** A whole-series scope for the W140 queries 7
  buckets: ~0.7 s per keyword search, more for an answer (several planner
  queries). Picking a specific variant narrows it.
- Series with no sales names keep "MODEL xxx" labels; engine buckets are
  labelled "Engine xxx" and sit at the end of the Model list.

---

## Where we left off (updated 2026-10-29) — start here in a new session

Since the last update: a 12-agent review of the whole app (2026-10-28).
PR 41 fixed its 14 criticals and eight annoying items; PR 44 the rest of its
list (fresh browser with no car, phone readability, search words, AI
fallbacks, sign-in on by default); released as 0.1.8 and installed on this PC.
The review report (every finding, with its fix status) and its screenshots
are kept outside the repo, in `Desktop\AutoRundown agent review 2026-10-28\`
(not committed: screenshots of the user's data). The next branch
(`fix/pre-public-polish`) is the "before the repo goes public" pass: README
install steps, phone rotate / Back, the car box's two-digit year, the
full-size diagram viewer, the app's icons, the workflows (MSI + release on
merges to main), `tools/github_setup.py`, SECURITY.md, CODEOWNERS and
Dependabot.

**The plan now: the repo goes public, after a fresh start.** The user will
reclone, delete everything in the app and redo it from scratch, "showing
what we are going to release". Before making it public:
1. Decide about the commit e-mails (below), then make it public.
2. `python tools/github_setup.py --apply` (needs `gh` signed in as the
   owner), then `python tools/github_setup.py` to confirm; it turns on the
   rulesets, secret scanning, fork-PR approval and the CI + installer
   workflows. `docs/notes/github-repo.md` says what each setting is for.
3. The first merge to main after that builds the MSI and, if `__version__`
   has no release yet, publishes `v<version>` (untested until Actions runs:
   watch the first run).

**Commit e-mails**: 214 commits carried `(personal e-mail, removed)`, 2
`(personal e-mail, removed)`. The user chose to rewrite them to the no-reply
address before going public (`docs/notes/github-repo.md`: a force push
leaves them on old PRs' `refs/pull/*`). Commits now use
`14364346+Cquester@users.noreply.github.com` (global git config).

**Merging once the rulesets are on**: only the owner merges without a
review (`main reviews` ruleset, admin bypass); the checks still must pass.
With `gh`: `gh pr merge N --merge --admin`.

**Reminders the user asked for**: try shop access on an iPhone and an
Android phone (HTTPS is dropped, 2026-11-10); run "Add a car" in the
installed app. The VM extractor ran from the repo copy on the new site
(2026-11-10, the user: "Extraction works on the new site").

Still open, in rough order of value:

1. **Paid checks, 2026-10-29 (the user's OK; live site, $0.09 in all).**
   Haiku, W210 E 320 drain plug: 30 Nm, cited, no longer withheld ($0.022).
   Haiku, 190 E 2.3 cylinder head: cited 49014339 (not the 2.3-16's page)
   but printed **no torque value** -- it said the passage has the tightening
   diagram only; safe, not complete; where the value lives is not found.
   Haiku, 190 E 2.3 front pads: the front pad A 001 420 81 20 and its
   superseded number, no rear-pad number in the text -- but the disc, its
   screw and the wear sensor were still added as "also listed" (the
   planner's words "disc", "lining" matched them). Fixed the same day
   (`_add_omitted_parts`: the question's own words first), **not re-asked**.
   Gemini 3.5 Flash-Lite, the drain plug: 30 Nm, cited, $0.009 -- the first
   real Gemini answer. xAI and DeepSeek have never answered
   (`ai-providers.md`, "Not verified"): one cheap question each with the
   user's key.
2. **Install.** `serve.py` on a taken port now says so; the README's quick
   start builds the index where `serve.py` looks. Not seen on a clean
   machine.
3. **Shop access not yet tried on the user's phones** (see the
   reminder above; HTTPS is not pursued). Sign-in is on by default now, so a phone must be signed
   in with a QR.
4. **Older figure numbers ("P01-5220-13") and the RTF hotspot junk: both
   fixed in `parse_sids.py`, neither in the corpus.** To land:
   `python extractor/reparse_bodies.py --dry-run` (18 min), then without
   `--dry-run`, then `apply_images.py`, then `rebuild_wis.py`. Most of the
   corpus is rebuilt on the new site anyway.
5. **"Original layout"**: not yet seen by the user on their phone. Open:
   the undecoded MATH/SYMBOLS glyphs and most LOGO icons (deliberate: a
   guessed symbol in a spec is worse than an obvious unknown) and RTF
   hotspots as links (they are damage-code menus, off by default). Done: the
   full-size diagram viewer with tap targets, the hotspot junk (code).
6. **The extractor has not been re-run end to end from the repo copy** (the
   next VM run is the real check).
7. **"Add a car" has not run in the installed app yet.** The Honda Civic's
   LEMON zip went through a second instance on a throwaway index
   (2026-10-28), after the user typed "human" on LEMON's page.

Done since 2026-10-12: the sedan/wagon split is in the real index (99 wagon
variants), and so is EPC (2026-10-23).

**The live app is on the Ubuntu server** (since 2026-12-05): its index is
the server's `~/.autorundown/index.db` and its Mercedes data
`~/Mercedes Documents/`. On 2026-12-12 the PC's last install (0.1.15), its
`~/.autorundown`, `%LOCALAPPDATA%\AutoRundown\Mercedes data` (186 GB), WSL
and Docker were removed; the PC keeps only this repo and the
`Mercedes_Ultimate_207` VirtualBox VM (the user's, kept for now). What
follows describes the Windows install, for other people's PCs.

**The installed app's live index is `~/.autorundown/index.db`** (the
default, since the fresh start on 2026-10-29; `config.json` `index_path`
names it), and the spend log lives inside it. The repo folder holds no
index the app uses, so recloning or moving the repo changes nothing for the
installed app. The manuals and images it points to live outside the repo
(`Downloads`, the Mercedes data folder). The MSI ships the extractor
(`app\extractor`, 2026-10-31), which the VM tab runs when `extractor_dir`
is blank; it reads and writes `%LOCALAPPDATA%\AutoRundown\Mercedes data`
(`wis_paths.installed_home`, 2026-10-31, the user: not on the Desktop; the
server moves an older install's `Desktop\Mercedes Documents` there once,
`importer_jobs.move_mercedes_home`, and repoints the index) and copies the
EWA Java and `tbjdbc.jar` out of the VM when that folder has none
(`vm_pipeline.copy_ewa_from_vm`). Uninstalling leaves it; "Delete all
Mercedes data" (VM tab) removes WIS + EPC and recycles it. Browse buttons
open Windows' own Open dialog (`native_dialog.py`, the PC only).
`Mercedes Documents\autorundown_extractor` is the old standalone copy, used
only by an older MSI.

On 2026-10-29 the user started fresh: the old working copy
(`Desktop\AI Mechanic`, with its 3.5 GB index and `index.before-epc.db`) is
deleted, the app was reinstalled empty and the VM reverted to its
`AutoRundown-base` snapshot, to go through setup as a new user would.
The live index is rebuilt from that run.

---

## Working style the user prefers

- Verify claims by running things, not by asserting them. Several bugs here
  were found only because a "done" result was actually tested.
- Say plainly when something is broken, unverified, or self-inflicted.
- Don't spend their API credit to prove a UI change works.
- Keep docs in step with the code: a change that moves a file, renames a UI
  label or adds a command updates README.md, this file and the matching
  `docs/notes/` file in the same PR.

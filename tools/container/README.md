# Test boxes

A test box is AutoRundown running in a throwaway Linux container (Docker
Engine on the Ubuntu test server, `ubuntuserver`, since 2026-12-12 -- the
user's PC keeps no AutoRundown install, data or Docker): a copy of this repo, serving invented
sample data, with **no outbound network and nothing of the user's** -- not
their files, index, settings, spend log or Claude sign-in. Ask works: fake
AI APIs inside the box (`tools/fake_anthropic.py`, via `dev.py --fake-api`;
Anthropic, Gemini, xAI and DeepSeek wire formats) answer it from the passages
the app sends, so the whole answer path runs for free on any provider. Its answers start "[fake API]".
Use one whenever you want to test "like a user", let an agent loose on the
app, or show the user a change.

Run everything from the PC (Git Bash) through `tools/container/remote.sh`.
Each call sends a copy of this working tree to a throwaway folder on the
server (`~/ar-test/src-*`), runs `box.sh` there and removes the folder; the
server is `AR_TEST_HOST` (default `ubuntuserver`, SSH key sign-in). On the
server itself, `box.sh` runs as it is.

## The loop

```bash
R="bash tools/container/remote.sh"
$R box build                   # the image, once (and after the changes listed below)
$R box up                      # your own box; prints its name + two addresses
$R tunnel <name>               # its two addresses on the PC's localhost (run in the background)
$R box check <name>            # every CI check inside it (~35 s)
$R box exec <name> <command>   # run something inside it
$R box fetch <name> <path>     # copy a file/folder out to .dev/box/<name>/ on the PC
$R box down <name>             # when you are finished -- your box only
$R box list                    # every box, with both addresses
$R clean                       # Docker build cache on the server, after a rebuild
```

`up` ends with one machine-readable line -- keep it, it is how you (and any
agent you start) find your box:

```
BOX name=box-18800 admin=http://localhost:18800 phone=http://localhost:18801
```

| Address | Who the app thinks you are |
|---|---|
| **admin** (`N`) | "This PC": Shop setup, imports, admin pages, settings |
| **phone** (`N+1`) | A mechanic's phone on the shop network: no Shop setup, admin pages 403, sign-in applies |

The addresses are on the server's 127.0.0.1. `remote.sh tunnel <name>`
(`ssh -L`; run it in the background and stop it with the box) puts them on
the PC's localhost, where they work in the user's browser and in this app's
browser pane; "admin" still arrives from loopback. Change something as admin (turn on "require sign-in", issue a
code) and look at what the phone side gets; test the phone side at 375x812.

## Rules

- **One box per chat, and only yours.** Several chats test at once: `up`
  picks free ports and, without a name, names the box after its port. Never
  `down` or `exec` into a box you didn't start; never `down --all` unless
  the user asks.
- **A box is a snapshot.** It holds the working tree as it was at `up`
  (uncommitted changes included). After changing code: `down`, then `up`.
- **Rebuild the image** (`remote.sh box build`, ~2.5 min) after changing
  `requirements*.txt` or anything in `tools/container/`. Code changes don't
  need it.
- **Agents stay on the PC** and work on the box only through its addresses
  (the tunnel) and `remote.sh box exec`; QA agents follow `.claude/qa/RUNBOOK.md`. Give them the
  `BOX …` line.
- **Free.** Nothing in a box can reach Anthropic, so nothing spends; the
  "$ this session" figure is the fake's made-up token count. Don't type an
  API key into a box's Shop setup (it would still go only to the fake).
- **`entrypoint.sh` and the `Dockerfile` are baked into the image**: after
  changing either, `remote.sh box build` before `up`.
- **Clean up when finished**: `down` your box, stop your tunnel, and
  `remote.sh clean` if you built an image (the build cache grows by GBs).
  The `autorundown-test` image stays on the server for the next chat.
  Nothing of a box is ever on the PC except what you `fetch` (into the
  repo's ignored `.dev/`). Never start the app, Docker or WSL on the PC.
- **Edit the `.sh` files with the Write/Edit tools.** Python on Windows
  writes CRLF, and bash then fails on `\r`.

## Not for

- **The Windows installer** (wizard, shortcuts, tray, SmartScreen): that is
  `tools/sandbox/start.ps1`, a Windows Sandbox.
- **The real manuals** (`eval.py`, `eval_wis.py`, the real index): those
  run on the server against the live index, read-only, from a copy of this
  tree: `remote.sh run python eval_wis.py`. Only read-only, free commands
  go through `run` (never `--answers`, `ingest.py`, `rebuild_wis.py` or
  `remove_manuals.py`): it uses the live app's venv and config.
- **A real phone:** a box's ports are on the server's loopback only;
  opening one to the shop Wi-Fi is the user's call.
- **The Linux server install** (`packaging/linux/install.sh`): that is
  `server_test.sh` beside this file. It makes its own throwaway Ubuntu
  container with systemd and sshd, which needs network for apt and pip,
  and removes it at the end (`--keep` leaves it running):
  `bash tools/container/remote.sh server-test [--ubuntu 24.04]`

## Files

`Dockerfile` (the image), `entrypoint.sh` (firewall, then `dev.py --lan --fake-api` +
`forward.py`), `init-firewall.sh` (drops all outbound traffic, proves it),
`check.sh` (what `box.sh check` runs), `box.sh` (everything else),
`remote.sh` (the PC's way to all of it on the server). The
design notes and what was measured are in CLAUDE.md, "Test boxes".

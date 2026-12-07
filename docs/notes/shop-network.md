# Shop network: who may do what

<!-- Moved out of CLAUDE.md on 2026-10-12 to keep that file short; the text
is unchanged apart from file paths (tests/, tools/). "Above" / "below" and
section names may refer to CLAUDE.md or another file in docs/notes/. -->

### Shop network: who may do what (2026-10-09, the user's decisions)

**The PC running the server is the admin, and the only one.** `auth.py`:
a request is admin when its socket peer is loopback *and* its Host header is
loopback (`localhost`, `127.0.0.1`, `[::1]`) -- the second check stops DNS
rebinding, where a web page's own name resolves to 127.0.0.1. Admin needs no
sign-in. `server.ADMIN_PREFIXES` (`/api/settings`, `/api/browse`,
`/api/vms`, `/api/import`, `/api/admin/`) answer 403 to anything else; the
middleware `who_is_asking` enforces it in one place. Before this,
`POST /api/settings` was open to the LAN: a phone could replace the API key.
uvicorn runs with `proxy_headers=False` so `X-Forwarded-For` can never make a
request look local -- **do not put a reverse proxy on the same PC** in front
of it; every request would then come from loopback.

**Account levels (2026-11-10, the user: a server with no screen of its
own -- the Ubuntu box -- made adding a car from another computer hard; an
SSH tunnel for each car was too much).** `users.role` is `mechanic`
(default; added to an older auth.db at connect) or `manager`
(`auth.ROLES`); the owner is still the PC, never an account. Only the PC
sets a level (`POST /api/admin/users/{id}` `role`), and it applies to the
next request (`user_for_token` reads it each time). A manager may use
exactly `server.MANAGER_ROUTES` -- `POST /api/import/lemon-add`, `PUT
/api/import/lemon-upload`, `GET /api/import` -- matched by method and
whole path, never a prefix, plus `/api/manager/`: `GET cars` (the cars
they added and still in the index, `auth.db cars_added`, noted when their
Add a car starts an import) and `POST cars/remove` (one of those only;
the same `remove` job as Shop setup). `_added` strips every path of the
PC's from their answers (`folder`, `zip`, `downloads`, the job's
details), and their job status is state, elapsed and progress only, no
log. The cross-site check covers their routes as it does the admin's.
Their Add a car card never waits for the zip in the server's Downloads
(their browser saved it on their computer): Upload the zip. Tests:
`tests/test_manager.py`.

**Sign-in off = every device is a manager** (2026-11-10, the user: "if
they aren't going to secure the site then no login appears for the user"
-- with sign-in off a device is never asked to sign in, so it could not
become a manager). `who_is_asking` sets `who.manager` for every non-admin
request while `require_signin` is false, signed in or not. Cars added by a
device not signed in are noted under `auth.ANYONE` (0): one list, shared
by every such device, like "Send to desk" with sign-in off; `/api/me`
says `shared_cars` and the page shows a **Cars added** button for it. The
risk taken: any device on the Wi-Fi can upload (up to 20 GB) and remove
what such devices added; nothing more. Turning sign-in on ends it at the
next request. `tests/test_manager.py` ("sign-in off").

**The owner from another computer is SSH, nothing else** (2026-11-10, the
user: "Lets just say ssh, i dont know how many people will be using it").
Considered and not built: an "Owner" account level (a copied cookie, read
off the plain-HTTP Wi-Fi, would give keys, spend and accounts) and trusting
a PC by its LAN address (changes, and is easy to fake). On a headless
server the owner is `ssh -L 8756:localhost:8756 you@server` +
`http://localhost:8756`: the tunnel's requests reach uvicorn from loopback
with a loopback Host, so `is_admin_request` holds with no change. The
README's Linux section says so, with first setup (API key, a Manager
account for yourself) done over the tunnel and everyday use without it.

**HTTPS is not pursued** (2026-11-10, the user: every phone would have to
install the certificate). The installed app starts on HTTP; the section
on `serve.py --https` below stays true for a source install.

**Mechanic accounts can be turned off** (`Config.require_signin`; on by
default since 2026-10-29 -- off let any device on the shop's Wi-Fi spend the
company key; a `config.json` that says `false` keeps it, and `dev.py` keeps
a test box's phone side open). No passwords: the admin issues an 8-character code
(15 min, single use, no 0/O/1/I/L; since 2026-10-16 the fallback under a
sign-in QR, see below), a phone swaps it for a 32-byte token in
an HttpOnly cookie. **A token ends after 30 days unused** (`TOKEN_DAYS`;
each use renews it; until 2026-10-29 it was 365 days fixed, which tokens
made then still carry -- the 30-day idle rule ends them too). **The cookie
is named per port** (`ar_token_<port>`, `auth.cookie_name`): browsers send
a host's cookies to every port, so a second copy of the app on the PC (a test
copy, `dev.py`) replaced this one's sign-in; the old shared `ar_token` is
still read, and replaced at the next sign-in. Only SHA-256 hashes of codes and tokens are
stored. Disabling a user deletes their tokens at once. 10 wrong codes from
one address = 429 for 15 min. Cross-site POSTs are refused by `Origin` check
(`_origin_ok`), for the admin too. Accounts are in `~/.autorundown/auth.db`,
**not in the index**, so a rebuild cannot lose them.

**Public paths** (no sign-in): `/`, `/manifest.webmanifest`, `/ca.crt`,
`/api/me`, the sign-in routes, and (2026-10-29) `/favicon.ico` and
`/icons/<file>` -- the app's own icons, a fixed folder, `png`/`ico`/`svg`
only, with the same plain-name check as `/vendor/`; the sign-in screen has
a tab icon. Everything else answers 401 to a device not signed in.

**Sign-in QRs replace typed codes (2026-10-16).** The admin's "Sign-in QR"
button (and adding a mechanic) opens a dialog: `POST
/api/admin/users/{id}/qr` makes a *grant* (`auth.db` table `grants`) with a
32-byte link token (in the QR: `<lan>/signin?t=…`) and an 8-character typed
code (shown under the QR for a camera that can't scan -- kept, same alphabet,
same throttle). Only SHA-256 hashes are stored; the secrets go to the
admin's page once. Using either one uses both (one conditional UPDATE, so
two phones racing get one sign-in); 15 minutes, checked on the server;
closing the dialog (or leaving the page: `pagehide` + keepalive) voids it;
opening a new one voids the mechanic's older one; disabling a mechanic voids
theirs. `GET /signin` is public: throttled like the code, refused when
`Sec-Fetch-Site` says another site sent the phone there (a camera app is
"none"), sets the usual cookie (and ends the phone's previous token, if it
was someone else), and 303s to `/` with `Cache-Control: no-store`, so the
token leaves the address bar. Failures go to `/#signin=expired|refused|wait`
and the page says why. The dialog polls `GET …/qr/{grant}` and shows
"signed in" when used; a grant id under another mechanic is 404.
Migration: the old `codes` table is emptied at connect (codes lived 15
minutes); tokens are untouched, so signed-in phones stay signed in. The QR
holds the PC's LAN address (`lan_ip()`), not autorundown.local: Android
camera apps often can't resolve .local; both addresses are written beside
the site QR. QRs are SVG from `segno` (pure Python, `qr.py`).

**Whose key pays (2026-10-16).** `Config.key_mode` = `"company"` (default)
or `"per_mechanic"`; `Config.mechanic_keys = {"<user id>": {"api_key",
"loaded_usd", "since"}}` in config.json (0600, atomic). `config.pick_key(cfg,
user_id, admin)` is the one place that chooses: company mode and the PC ->
`api_key`/env; a mechanic -> their own key, or `NoKeyForRequest` (a plain 400,
never a fallback); a device not signed in, in per-mechanic mode -> refused.
Spend is tagged `usage_log.key_ref` ("company" / "user:<id>", never the key).
Anthropic gives an ordinary key no balance (cost reports need an Admin key
with analytics scope), so "remaining" = `loaded_usd` minus the logged spend
with that key_ref since `since`; a new key or "Topped up / new key" resets
`since`. The admin sees the last 4; a phone gets only its own
`own_key {has_key, loaded_usd, spent_usd, remaining_usd}` in `/api/me`, and
`/api/stats.has_api_key` says whether *it* may ask. `/api/me` has `can_ask` (any
provider with a key this requester may use, `config.menu_models`) and, when
false, `ask_off` (why): the AI chat then greys out the box and Ask and says
why, with "Add an API key" (the PC) and "Use Keyword search" (2026-10-30, the
user: on a PC with no key a question looked like a search that never ended). Per-mechanic routes:
`POST /api/admin/users/{id}/key` (`api_key`, `loaded_usd`, `reset`,
`clear_loaded`, `remove`). `/api/settings` adds `key_mode`, this month's
`month_questions` / `month_spend_usd` (everyone, every source) and
`company_key_last4`.

**Keys per AI provider (2026-10-16).** `pick_key(cfg, user_id, admin,
provider=None)` picks the key of the active provider (`Config.provider`):
the Anthropic company key is still `api_key`, the others
`provider_keys[provider]`; a mechanic's non-Anthropic keys sit under
`mechanic_keys["<id>"]["providers"]`. key_ref gains ":<provider>" for
non-Anthropic keys ("company:gemini", "user:7:gemini"), so old rows still
count for the Anthropic keys. A mechanic's key for one provider never pays
for another; switching provider keeps every key. `/api/settings` adds
`provider` and `providers` (per provider: label, key page, `has_key`,
last 4 -- never a key); `/api/me` adds `provider`. Details:
`ai-providers.md`.

**Send this car to the desk (2026-10-16, `handoff.py`).** The user's story:
scan or type a VIN on a phone in the bay, walk to the PC, and the car is
waiting there. A phone (any device but the PC) has a **Send this car to the
desk** button under the scope note; it is a button, not automatic, so only
cars the mechanic means to hand over reach the desk (every car typed while
looking something up would otherwise pile up there). `POST /api/handoff`
stores the *structured pick* -- `doc_id`, variant index, engine families,
year, VIN -- in `auth.db` table `handoffs` (not the index: a rebuild must
not touch it). `check_pick` validates it against `index.vehicles` (known,
listed doc_id; variant in range of the stored order; engines among that
car's/variant's `engine_families` or `engine_by_bm`; year 1900..now+2; VIN
`[A-HJ-NPR-Z0-9]{10,17}`) and builds the label from the index; a label sent
by the phone is ignored. The PC cannot send (it is the desk). 30 sends per
sender per 10 minutes (in memory, 429); 10 kept per sender, 200 in all;
24 h expiry; Origin check like every POST. **Who sees what**: the PC sees
all (the latest 5, labelled with the sender's name -- a snapshot, like
`usage_log.user_name`); a signed-in mechanic sees only their own, from any of
their devices; a device not signed in (possible only with sign-in off) sees
only cars sent by devices not signed in -- a shop-wide list, which the phone
says under the button ("Sign-in is off in this shop, so a car sent from here
is shown on the desk PC and on any device on the shop network that is not
signed in. Its VIN goes with it."). That is no wider than sign-in off
already is: such a device can use the whole site. With sign-in required, a
device not signed in is 401 at `who_is_asking` like every other route.
Dismiss (`POST /api/handoff/{id}/dismiss`) works only on a car the caller
can see; anything else is 404. The desk (`#deskCars`, under the header)
asks `GET /api/handoff` every 15 s while the page is visible and at once on
focus (other devices every 60 s) -- no websockets: one small SQLite read,
and the PC is right there. **Open** re-checks the pick against the page's
own `/api/vehicles` list (`waitingEntry`), applies it with `applyCar` -- the
car box's own path, so `variant=`/`engine=`/`year` are exactly what a typed
pick sends -- restores "Any M272" from Browse, and dismisses it. Names and
labels are escaped (`esc`), ids are numbers. The sending device hides its
own sends (`localStorage` `autorundown.sentToDesk`). Hook for a VIN scanner:
`applyCar(carFromVin(vin))`, then `sendToDesk()`. Tests:
`tests/test_handoff.py`; driven end to end in a box (phone signed in by QR
link, VIN typed, sent; desk opens it; the search carries the same
doc_id/variant/engine).

**Spend per mechanic.** `usage_log` gained `user_id`, `user_name` (nullable,
`ADDED_COLUMNS`); the name is a snapshot so reports survive account changes.
A monthly cap (`users.monthly_cap_usd`, UTC calendar month) is checked
before the API is called (402); keyword search stays free. (`rebuild_wis.py`
used to carry log rows across from a restored backup, comparing on the
backup's columns; since 2026-10-16 it rebuilds in place and never moves the
log.)

Phones keep their model choice in `localStorage` and send it per question;
only the PC changes the default. `/api/stats` hides this PC's paths from
others. The UI asks `/api/me` first and shows the gear (admin), an account
button (mechanic) or the sign-in box. `#code=XXXX` in the URL pre-fills it.

**HTTPS (`serve.py --https`, `tls.py`).** Own CA (EC P-256, 10 years,
`~/.autorundown/tls/`), Name Constraints (critical): DNS `localhost`,
`.local`; private IPv4/IPv6 ranges only -- a leaked CA key cannot sign for a
real site. Server cert 397 days, SANs = localhost, `<host>.local`, loopback
and every private address of the PC; re-issued at start when an address is
missing or <30 days remain. `/ca.crt` is public. Verified with Python's ssl
(OpenSSL) for `localhost` and `127.0.0.1` in `tests/test_access.py`. **Not yet
tried on a real iPhone or Android phone** -- in particular whether iOS
accepts the critical Name Constraints. A CA made since 2026-10-09 also
carries EKU serverAuth (a leaked key can't sign code or mail); keys are
created 0600, never written then chmod'ed.

**Hardening from the QA review (2026-10-09; `docs/qa/REPORT.md`).** All in
`server.py` unless named; `tests/test_access.py` covers each.
- **Every request must name this PC** (`auth.host_allowed`): an IP address,
  localhost, the PC's name, `<name>.local`, `autorundown.local`, else 421.
  The admin check alone let a DNS-rebinding page search and *ask on this
  PC's key* as an ordinary LAN user.
- **Admin routes refuse cross-site browser requests** (`Sec-Fetch-Site`
  other than same-origin/none) -- an `<img src=…/api/vms>` on any site ran
  the extractor. Clients without the header (curl, `launcher --stop`) pass.
- **No handler is built from manual text.** Page/connector/view links are
  buttons with `data-page`/`data-doc` and one delegated listener in
  `index.html`; `esc()` escapes `'`. A LEMON page file named `9');…('.html`
  ran script as the admin, and through `extractor_dir` + `/api/vms` ran code
  on the PC. The `lemon` importer skips pages not `[A-Za-z0-9._-]+`;
  `extractor_dir` must be a local absolute folder holding `vm_pipeline.py`.
- `/api/image` serves picture types only, with a sandboxing CSP + nosniff
  (an SVG in `images/` ran as the admin). Every response: X-Frame-Options
  SAMEORIGIN, frame-ancestors 'self', nosniff, no-referrer.
- Bodies over 256 KB are refused unread (`BodyLimit`) -- except a PUT to
  `/api/import/lemon-upload` (admin only, a LEMON zip streamed to disk, up
  to 20 GB: `UPLOAD_LIMITS`, `importing.md`); search `limit` 1-50,
  `q` 500 chars; a question 2,000 chars (paid input); monthly caps 0-100,000
  and finite (-5 blocked a mechanic for good, Infinity meant no limit).
- No `/docs`, `/redoc` or `/openapi.json` (2026-10-16): they mapped every
  route for any device, and `/docs` loaded Swagger's script from a CDN on
  this origin. A NUL in an `/api/image` name (`x.png%00.db`) is a 404 -- it
  was an unhandled 500 without the security headers.
- **Scan VIN adds no upload route** (2026-10-16). The photo is read in the
  phone's browser (zxing-wasm + tesseract.js) and never sent; the 256 KB
  body cap is unchanged. The only new route is `GET /vendor/<path>`: the
  vendored libraries in `autorundown/web/vendor/`, read-only, not public
  (sign-in rules as for any other path -- signed-out phones get 401), only
  `.js .wasm .gz .txt .md`, resolved inside that folder (`..` and `%2e%2e`
  are 404), `Cache-Control: private, max-age=1 year, immutable` (the version
  is in the folder name). A file input with `capture` is used, not the live
  camera: `getUserMedia` needs a secure context, which plain-http LAN
  access is not. Tests: `tests/test_access.py` ("Scan VIN's libraries").
- On Linux/macOS the app folder is created 0700 and `auth.db` 0600 (sqlite
  made them 0644; an older 0644 `auth.db` is tightened). Windows unchanged.
- Phones get no `file_path` (vehicles, page, image/original errors); Settings
  refuses an empty or missing index, a non-index file, an unknown model and
  a network-share extractor; `config.json` is written atomically (a
  half-written file made other requests 500).

### Tailscale (2026-11-11, the user: on this PC now, the Ubuntu server later)

The server listens on every address, so a tailnet device reaches it by the
PC's 100.x address with no change. Its MagicDNS name
(`<pc>.<tailnet>.ts.net`) was refused as an unknown Host (421): the DNS
rebinding check accepts only IP addresses, localhost and this PC's own
names. `tailnet.py` adds exactly this PC's names -- the full `Self.DNSName`
from `tailscale status --json` and its first label -- asked in a background
thread at start (a missing or stopped Tailscale is no names, never an error)
and asked again, off the event loop and at most once a minute, when a
request names an unknown `.ts.net` host (Tailscale started after the app,
or the PC was renamed). Not a suffix match: any tailnet can name a machine
`shop-pc`, and a public name under `ts.net` is not ours. Shop setup's
addresses list the Tailscale name after autorundown.local.

Who is admin is unchanged: a tailnet request comes from a 100.x peer, so it
is a mechanic, a manager, or (sign-in off) a manager by default. **Never put
`tailscale serve` or Funnel in front of the app**: Serve is a reverse proxy
on the same machine (every request from 127.0.0.1; whether it passes the
`.ts.net` Host through or rewrites it to localhost was not checked, and the
second would make every tailnet device admin), and Funnel publishes the app
on the internet. Windows' firewall rule for python.exe/pythonw.exe is
Private-profile only, so a Tailscale adapter Windows calls Public is
blocked: not checked here (Tailscale is not installed on the dev PC).
Tests: `tests/test_tailnet.py` (Tailscale faked; no binary run).

### The MCP server for Claude (2026-11-15, the user: "only on this computer for now")

`mcp_server.py` is a stdio MCP server that Claude Desktop / Claude Code on
this PC start. It asks the running app's routes over loopback, and **a
loopback request is admin**. So the MCP server can do whatever the PC can,
and it is fenced in by its own code:
- `AUTORUNDOWN_URL` must be a loopback address (`check_url`); anything else
  stops it at start.
- GET only, and only the routes in `ALLOWED` (`/api/vehicles`, `/api/search`,
  `/api/page`, values, fluids, oil, labour, service, bulletins, history).
  Never `/api/ask` (no spend on the shop's keys), and no import, setting,
  key, account, VM or removal route. Don't widen `ALLOWED` to a prefix that
  holds admin routes.
- A tool argument that goes into the path (a doc_id, page number, history
  id) is one checked segment (`_segment`): no `/`, `\`, `%`, `?`, `#`, dot
  segments or control characters, and it is quoted with `safe=""`. A
  `doc_id` of `../settings` never reaches the app.
- Results drop every `file_path`.
- A search hit's own `doc_id` (the general pool, an engine bucket, the parts
  catalogue) is handed back as `filed_under`, never as `doc_id`. Claude
  passing a bucket back as the car would lose the car's scope; the car's
  doc_id opens any in-scope page.
- `find_vehicle` mirrors the page's VIN rules (I/O/Q refused, check digit
  required for a US VIN, the exact Baumuster's engine from `vin9_bm` /
  `engine_by_bm`, market us/row). It is a second copy of `vinDecode`'s
  essentials, so change the two together.
- `_verify_citations` runs only inside Ask; Claude's own answers here are
  checked by nobody. `INSTRUCTIONS` give it the answer rules.
- **`read_figure` sends a page's picture** (2026-12-07, the user: a scanned
  W201 page "is 26 diagrams and zero text, so it's useless right now"). It
  reads `/api/page` first and serves only a figure that page lists, then
  the picture from `/api/image` (`IMAGE_ROUTE`, outside `ALLOWED`: only
  `AppClient.get_image` may ask it, each part of the name a checked
  segment). Pillow cuts an optional region (fractions of the figure) and
  scales the long edge to `max_px` (default 1600, at most 2400; a small
  region up to 4x), greyscale PNG, returned as an MCP image block after a
  JSON text block. A bad figure or region is refused before any picture is
  asked for. An SVG (a WIS wiring diagram) gets a note instead: its codes
  are already text. Pillow is in requirements-dev and `install.sh`.

### The claude.ai custom connector (2026-12-06, the user: "the same tools as a claude.ai custom connector, through Tailscale")

claude.ai calls a custom connector **from Anthropic's cloud**, not from the
user's phone or browser. So a tailnet-only address (100.x, or `*.ts.net`
without Funnel) can't be reached from there. Tailscale **Funnel** publishes
one port of the server on the internet over HTTPS at
`https://<host>.<tailnet>.ts.net:<port>`. That port is the connector's,
never the app's, and nothing else of the tailnet is reachable through it.

**It runs on ubuntuserver** (the user, 2026-12-06: "We are using the ubuntu
server now for this. Not cams-beast"), beside the app, as the systemd user
service `autorundown-connector`, **behind its own Tailscale node**,
`autorundown-mcp.<tailnet>.ts.net`, with Funnel on that node's 443:
`https://autorundown-mcp.<tailnet>.ts.net/mcp`. The node is a second
tailscaled, run as the user in userspace networking mode
(`autorundown-tailscale.service`, state in `~/.local/state/autorundown-ts`,
socket `$XDG_RUNTIME_DIR/autorundown-ts.sock`). The machine's own tailscaled
and its name `ubuntuserver` are never given Funnel. How it got there, each
step a failure:
- **Funnel port 10000 on `ubuntuserver`.** 443 there serves tailnet-only
  pages (`/` 8787 Take Shelter, `/audit` 8788, `/status` 8789), Funnel opens
  a whole host:port, and 8443 is held by another program on 0.0.0.0. It
  worked with curl through the relay, but **claude.ai's "Add custom
  connector" got "No response from this URL"**. Users report the same in
  anthropics/claude-ai-mcp #1146, #1129, #1113 and #214: Funnel on 8443 or
  10000 gets no request from claude.ai at all, and 443 works.
- **Moving the pages to :4443 and Funnel on 443.** That broke the pages for
  the user's devices: tailnet-only pages at a new port.
- **Back to 443, Funnel off: the pages still hung** in Edge and Chrome on
  the PC and the iPhone. While a node has Funnel on, Tailscale publishes its
  name in *public* DNS at the Funnel relays (208.111.34.11, .35.209).
  Browsers using secure DNS (DoH) skip MagicDNS, get the relay and hang,
  because the relay serves only the Funnel ports. Public DNS went back to
  the 100.x address within minutes of Funnel going off; browsers and iOS
  held the old answer until their caches were cleared.

So Funnel never goes on a name that serves anything else. A node of its
own gets 443 and its own public DNS record, and nothing else changes. In
userspace mode nothing reaches the machine through that node except what
its Serve/Funnel setup forwards. Setting it up (once, as the user; no sudo):
`mkdir -p ~/.local/state/autorundown-ts`, `install.sh`, `tailscale
--socket=$XDG_RUNTIME_DIR/autorundown-ts.sock up
--hostname=autorundown-mcp` (approve the link), then `... funnel --bg
8795`. The first local port, 8790, is an nginx of another user's on that
server, so the default is 8795.

- `python mcp_server.py --http` serves the same 12 tools as Streamable HTTP
  (stateless, JSON responses) on **127.0.0.1:8795**, path `/mcp`. Every
  fence above still holds: GET only, `ALLOWED` only, loopback app, no
  paths, never Ask.
- Funnel's setting persists across reboots, in Tailscale's own Serve
  config. Changing it on Linux needs root or `tailscale set
  --operator=<user>`.
- **The token.** `python mcp_server.py --new-token`
  writes 43 random characters to `~/.autorundown/mcp_token`. It writes what
  to type into claude.ai (both forms below, with the port) to
  `mcp_connector.txt` beside it, and prints neither.
  `AUTORUNDOWN_MCP_TOKEN` overrides the file, and it won't start without a
  token of 32+ characters. A request is let in only:
  - on `/mcp` with `Authorization: Bearer <token>` (claude.ai: Add custom
    connector > Request headers, which is beta and not on every account), or
  - on `/mcp/<token>` (the "No sign in" form, for an account with no headers
    field; the URL is the secret, kept in claude.ai's settings).

  Anything else gets 401 (`/mcp`) or 404 (any other path, or a wrong
  secret path), before the MCP layer. The token is compared in constant
  time and never read from a query string. Only POST and DELETE get
  through; GET (an event stream that never ends) gets 405, and a WebSocket
  is closed. The token file and `mcp_connector.txt` are written private
  from the start (0600, in a 0700 folder, swapped in whole). A new token
  voids the old one within a minute, without a restart. No OAuth: one shop, one owner, and claude.ai
  accepts either form. Add OAuth (or per-customer tokens mapped to app
  accounts) only if other people get their own access.
- **The Host** must be loopback or the connector node's MagicDNS name
  (the machine's when it has no node of its own), on one of Funnel's
  ports. The name is asked from that node's tailscaled (`ts_socket()`,
  `tailnet.ask(socket=)`), never a pattern; `AUTORUNDOWN_MCP_PUBLIC_HOST`
  overrides it. Anything
  else gets MCP's DNS-rebinding answer, 421. Origin, when sent, must be
  claude.ai / claude.com.
- **Never the app on Funnel or Serve, and nothing else on the connector's
  Funnel port.** `--http` reads `tailscale serve status --json` at start
  and again every minute (`tailscale_problem`), and won't run:
  - while it can't read it (Tailscale stopped, no rights, junk). That
    exits 1, so systemd tries again (at boot, before tailscaled); a check
    that can't see Serve never passes;
  - while any handler, on the machine's tailscaled or the connector's node
    (`serve_statuses`), proxies or forwards to :8756 or the
    `AUTORUNDOWN_URL` port (`proxies_to`);
  - while Funnel is on for a host:port that carries any handler other than
    the connector (`funnel_exposes`; it names them);
  - on a port made of 8756's digits (8756, 8765, ...). The first draft's
    8765 was one typo, `tailscale funnel 8756`, from publishing the app as
    loopback admin.

  The last two (and the port) exit 78: a config problem, and the unit
  doesn't restart it. Leave other Serve entries alone, and never
  `tailscale funnel reset`.
- **Fences against the app itself** (security review, 2026-12-06): the app
  client (`http.client`) follows no redirect (it would skip `ALLOWED`) and
  uses no system proxy. Results lose `file_path` and any string value that
  is an absolute path, whatever its key. At most 4 tools ask the app at
  once (30 s wait for a slot), so a token holder can't tie up the shop's
  app.
- **The app down, or slow** (2026-12-07: one `search_manual` from claude.ai
  failed with "isn't running" while the app was up; the cause wasn't
  found, because every failure got that message).
  - Connect and read timeouts are split: 3 s to connect, 45 s to read. A
    real search is 1-4 s.
  - A refused or dropped connection is retried after 0.5, 1.5 and 3 s.
    Only then comes one error that says which it was: not running (with how
    to start it), dropped, or no answer within 45 s. A timeout is not
    retried.
  - On Linux a still-down app is started once (`systemctl --user start
    autorundown`, only the unit `install.sh` enabled, at most once a
    minute, `AUTORUNDOWN_MCP_AUTOSTART=0` switches it off), then waited
    for up to 30 s. On Windows the app is the tray app, so it is never
    started; the error says to start it. Windows takes ~2 s per refused
    connection, so "not running" there comes after ~8 s.
  - Every failed call is logged to stderr: the journal, or Claude's MCP
    log, never stdout.
  - The connector unit also `Wants=` the app, so starting one starts both.
- **Tool metadata:** every tool has a title and the annotations readOnly,
  not destructive, idempotent and closed-world (`TITLES`). The server
  reports its own version, `SERVER_VERSION` (1.1.0), not the app's.
- **What the token opens:** all 11 read tools, History included. Because
  loopback is admin, that is every mechanic's stored questions, not only
  the owner's. It does not open Ask, spend, settings, keys or imports.
- **Starting it.**
  - Linux: `packaging/linux/autorundown-connector.service`. `install.sh`
    puts it in place, and enables and restarts it only once
    `~/.autorundown/mcp_token` exists (it also pip-installs `mcp`, which is
    not in `requirements.txt`). A refusal exits 78 and is not restarted
    (`RestartPreventExitStatus=78`); `NoNewPrivileges`. Log:
    `journalctl --user -u autorundown-connector`.
  - Windows: `python mcp_server.py --autostart on` puts "AutoRundown
    connector.lnk" in the Startup folder (`autostart.set_enabled(name=…)`).
    It runs `pythonw mcp_server.py --http` and logs to
    `~/.autorundown/logs/mcp_connector.log`.

  It is not in the MSI. The app must be running too, because the tools ask
  it.

Tests: `tests/test_mcp_server.py`, `tests/test_mcp_http.py` (both ways in,
401/404/405/421, Funnel ports in the Host, no token / the app's port /
Serve-to-app / Funnel exposing other handlers / unreadable Tailscale
refused, no redirect followed, paths dropped, the token file, no token
printed, a new token taking over while running), `tests/test_linux_server.py` (the connector unit).

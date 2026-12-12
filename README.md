# AutoRundown

Turn a local archive of vehicle service manuals into a searchable, AI-queryable
repair reference that runs entirely on your own machine.

Ask *"torque for the front brake caliper anchor plate bolts"* and get the value,
the page it came from, and the diagram — for any vehicle in your archive.

**AutoRundown ships no manual content.** You point it at documents you already
have.

![AutoRundown on a PC: picking a 2005 E 500 4MATIC in the car box, a keyword
search for front-axle tightening torques, and the matching page opening beside
the results with its torque values highlighted](docs/images/search.gif)

<p align="center"><img src="docs/images/search-phone.gif" width="300"
alt="The same search on a phone over the shop wifi"></p>

*Keyword search (free, no API key) over the built-in sample data. The manual
text in these recordings is invented sample data, not from any real manual;
`python tools/readme_gifs.py` records them again.*

An AI answer reads like this (text output of `ask.py`):

```
SPECIFICATION
  Front Brake Caliper Anchor Plate bolts (2 bolts, discard after removal)
  184 lb.ft (250 Nm)
  Front Disc Brake System — 2015 F-150
  [page 6706]

SOURCES
  p6706  Front Brake Caliper Anchor Plate: Removal
  p6709  Front Disc Brake: Removal
```

---

## Why it refuses to guess

A confident wrong torque value is worse than no answer. Two mechanisms enforce
that:

**Citations are verified, not trusted.** The model is told to cite its sources,
but instruction is not proof. Every page and figure it cites is checked against
what retrieval actually returned. Anything else is dropped, and an answer left
with no surviving citation is withheld rather than shown.

**Vehicle filtering happens before ranking, not after.** A spec from the wrong
year or engine can never outrank the right one, because it is never a candidate
in the first place.

"Not found in this archive" is a correct and useful answer here, and the tool is
built to prefer it over a plausible guess. A withheld answer says so instead —
"No checked answer — the AI's sources couldn't be verified" — with a button
that runs the same question as a (free) keyword search.

---

## Install

### Windows: the installer

Download `AutoRundown-<version>.msi` from the repo's
[Releases](https://github.com/Cquester/AutoRundown/releases) (with a
`.sha256` beside it; every version a merge to main bumps is published
there), or build the current one yourself with
`packaging\windows\build.ps1` (it lands in `dist\`), and double-click it. It needs no admin rights and no Python. It installs for your
user only, in `%LOCALAPPDATA%\Programs\AutoRundown`, and adds AutoRundown to
the Start menu and desktop. The installer asks whether to **start AutoRundown
when you sign in** (ticked by default) and, on the last page, offers to
**launch it now** -- so after installing it is running, with no window to
keep open. A silent install (`msiexec /i AutoRundown-<version>.msi /qn`)
turns sign-in start on too; add `AUTOSTART=0` to leave it off.

Starting AutoRundown opens your browser; the server runs in the background
with an **AR icon in the tray** (bottom-right, maybe under the ^ arrow):
click it to open AutoRundown, right-click for *Start when I sign in* and
*Stop AutoRundown*. The same option is under **Shop setup → This PC**.
The first time, Windows Firewall asks whether to allow it on private
networks: allow it to use AutoRundown from a phone on your wifi, or decline
to keep it on this PC only. With no manuals indexed yet, AutoRundown opens a
short *Set up AutoRundown* checklist: add manuals (required), then an API key
and phones (both optional). All of it lives under **⚙ Shop setup**
afterwards: Manuals, AI answers, Phones & mechanics, Parts suppliers, This PC, Advanced.

**On your phone:** open **http://autorundown.local:8756** (same wifi), then
*Add to Home Screen* -- it opens like an app. AutoRundown announces that name
on your network itself (mDNS, like a printer), so it keeps working when the
PC's IP address changes, with no router setup. iPhones support it; Android
does in recent versions of Chrome. If the name doesn't open (some guest or
mesh networks block it), Shop setup → *Phones & mechanics* shows the numeric address,
and a QR code that opens it from the phone's camera; to keep that
one from changing, reserve the PC's IP in your router's DHCP settings
("address reservation" / "static lease").

It is not a Windows service on purpose: a service would need admin rights
and run as a system account that can't see your VirtualBox VMs or your
files. "Start when I sign in" runs it as you, in the background.

- **"Windows protected your PC"**: releases are being set up for code
  signing through SignPath Foundation (see [Code signing
  policy](#code-signing-policy)); until then the installer is unsigned. Click
  *More info* -> *Run anyway*. A signed release names the publisher, but
  Windows may still show this screen for a new version until enough people
  have downloaded it.
- **Your data is not in the install folder.** The index, settings and spend
  log are in `%USERPROFILE%\.autorundown`. Upgrading (just run a newer
  `.msi`) or uninstalling (Settings -> Apps) never touches them.
- **Importing from a Mercedes VM**: the installer includes the WIS/EPC
  extractor; all it needs is the VM. What the extractor runs -- the EWA
  install's Java and its database driver (`tbjdbc.jar`) -- is Mercedes
  software, so it is not in the installer: the first run copies it out of
  the VM (about 175 MB, once, typed into the VM like the firewall rule
  below). It and the extracted manuals are kept in the app's own data
  folder, `%LOCALAPPDATA%\AutoRundown\Mercedes data` (an older install's
  `Desktop\Mercedes Documents` is moved there when the app starts).
  Uninstalling leaves it; **Delete all Mercedes data** on the VM tab removes
  WIS and EPC from the index and sends the folder to the Recycle Bin. To use
  another extractor copy, set it under Shop setup → *Advanced* →
  *Mercedes extractor folder*. Choose the VM with
  *Choose VM file…*: Windows' own Open window comes up; pick its `.vbox`
  file (usually in its own folder under `VirtualBox VMs`). The choice is
  remembered. The *Folder* tab's *Browse…* opens it too. The same tab can pull
  the **EPC parts catalogue** (*What to extract* → *EPC*): part
  numbers and exploded drawings then show under each car beside its manual.
  *Both* runs WIS and then EPC as one job (EPC is not started if WIS fails);
  a progress bar under the tab shows the step, phase and counts, and comes
  back after a page reload.
  **Choose the VM** first: the tab then checks what the run needs (network,
  Java, the extractor's scripts, disk space) and lists anything missing.
  A VM whose network adapter isn't on VirtualBox's host-only network gets a
  **Fix it** button that sets Adapter 1 to *Host-only Adapter* for you.
  If Windows in the VM blocks the database, the run types a Windows
  Firewall rule into the VM for you (connections from this PC's host-only
  network only); it needs a Windows account that is signed in by
  itself and is an administrator, as the Mercedes VM's is.
  It checks again only when you pick another VM or change what to extract
  (or click *Check now*), not each time you open the tab; Import checks it
  anyway before it starts.
  **Test the VM** boots it, checks Windows starts and the database answers,
  and shuts it down. **Cancel** stops a run and shuts the VM down cleanly; a
  re-run resumes. AutoRundown keeps track of what it has already extracted
  (shown as *Already extracted* in the tab), so a later run pulls and builds
  only what is new: with nothing new the VM isn't started and the index is
  left as it is. *Pull everything again* ignores that. The VM is never switched off by force: if Windows doesn't
  start, the tab shows a picture of the VM's screen and the VM is paused
  there for you to open in VirtualBox. Before each run AutoRundown takes its
  own **snapshot** of the VM; *Snapshots and rolling back* restores one (the
  VM as it was is snapshotted first, so that can be undone too).
  **If your manuals are already extracted**, skip the VM: Shop setup → *Manuals* → the *Folder* tab,
  and pick the `autorundown_out\wis_extract` folder.
  WIS also holds ~18,000 **damage-code menus** (pictures for picking a warranty
  fault code, filed under no car). They are left out of search, answers and the
  manual's contents; Shop setup → *Manuals* → *Mercedes VM* → *Show Mercedes damage-code menus*
  turns them on. Retrofit and accessory fitting (~6,700 documents) and Mercedes shop papers (forms,
  disposal, new-model overviews: ~1,600) are left out the same way, each with its own checkbox there.
- The command-line tools are installed too:
  `"%LOCALAPPDATA%\Programs\AutoRundown\python\python.exe" "%LOCALAPPDATA%\Programs\AutoRundown\app\ask.py" --usage`.

To build the installer yourself, see `packaging/windows/build.ps1`.

### macOS and Linux: run from source

There is no installer for these yet. Install Python and run the commands
below. Everything works the same, including the phone access.

### A headless Linux server (Ubuntu, over SSH)

AutoRundown runs on a server with no screen, as a systemd service:

```bash
sudo apt install git python3-venv
git clone https://github.com/Cquester/AutoRundown.git && cd AutoRundown
bash packaging/linux/install.sh
```

The script makes a venv in the checkout, installs the packages, and starts
the app as a systemd *user* service (`journalctl --user -u autorundown -f`
for its log). If it can, it also turns on lingering, so the app starts at
boot without anyone signed in. If it can't, it prints the `sudo loginctl
enable-linger` command to run. Run it as the user who will own the app,
not as root. `--check` only says what is missing; after a `git pull`, run
it again.

- **The owner (Shop setup) is reached over SSH, and only over SSH.** There
  is no owner password and no owner account: the app treats a browser that
  comes in through the server itself as the owner. From your own computer
  (SSH is built into Windows 10 and 11, macOS and Linux):

  ```bash
  ssh -L 8756:localhost:8756 you@server
  ```

  Sign in with your Ubuntu password, keep that window open, and open
  `http://localhost:8756` in a browser on the same computer: you have all of
  Shop setup. Closing the SSH window ends it. If your computer runs
  AutoRundown too (so 8756 is taken), use another local port:
  `ssh -L 9756:localhost:8756 you@server` and `http://localhost:9756`.
  The install script prints the command with your user and server name.
- **First setup, then everyday use without SSH.** Over SSH, add your API key
  (Shop setup → *AI answers*), then an account for yourself in *Phones &
  mechanics* with the **Manager** level (and one per mechanic). On the
  computer or phone you use every day, open `http://<server address>:8756`
  and sign in with that account's QR or code. A manager searches, asks and
  adds cars without SSH; open the SSH window again only for owner jobs --
  keys, accounts, settings, removing other manuals, the Mercedes VM.
- **Phones** use the server's address on the shop network, as on Windows.
  If a firewall is on, run `sudo ufw allow 8756/tcp`. Sign-in is on by
  default, so each phone needs its account's QR first.
- **Add a car** (the PC over SSH, or a manager): your browser saves LEMON's
  zip on your own computer, and **Upload the zip** sends it to the server.
- **The Mercedes VM import** works on Linux too. The VM's `.vbox` file
  must live on the server, and you need two packages:
  `sudo apt install virtualbox openjdk-8-jre-headless`. Java 8 to 14
  still has Nashorn, which the database pulls run on; the VM's own
  `java.exe` can't run on Linux. `AR_JAVA` or `--java` picks another
  Java. Only the JDBC driver is copied out of the VM.

### Requirements (running from source)

- Python 3.10+
- An API key from one AI provider (yours — billing and rate limits are
  yours): [Anthropic](https://platform.claude.com/settings/keys) (the
  default), [Google Gemini](https://aistudio.google.com/apikey),
  [xAI](https://console.x.ai/team/default/api-keys) or
  [DeepSeek](https://platform.deepseek.com/api_keys). Shop setup → *AI
  answers* has a "Get a key" button for each.
- A local archive of service manuals you have the right to use

No OCR engine, no GPU, no vector database, no cloud services beyond the LLM call.

> **API credit is billed separately from a Claude Pro/Max subscription.** A
> balance shown against a subscription cannot pay for API calls. Top up at
> [console.anthropic.com/settings/billing](https://console.anthropic.com/settings/billing).
> If your key is valid but unfunded you get a clear message, and keyword search
> keeps working regardless.

---

## Quick start (from source)

```bash
git clone https://github.com/Cquester/AutoRundown.git
cd AutoRundown
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

(On macOS, `python3` comes with the Xcode command-line tools or from
python.org. On Linux, use your distribution's `python3` and `python3-venv`.)

Build the index from your archive directory:

```bash
python ingest.py --archive /path/to/your/manuals
```

The index goes where the app looks for it -- `~/.autorundown/index.db`, or
the path chosen in Shop setup -- so `ingest.py` and `serve.py` always agree
(add `--index <file>` to both to use another one).

Indexing is resumable — interrupt it and re-run, and it picks up where it
stopped. `--force` rebuilds from scratch.

Start the server:

```bash
python serve.py
```

If the installed Windows app is already running, port 8756 is taken and
`serve.py` says so; start this copy beside it with `python serve.py --port 8757`.

It prints a `localhost` URL and a LAN URL. The LAN one works from a phone on the
same wifi — same responsive UI, no app to install, no native build. Add it to
your home screen and it opens like an app.

Add manuals and your API key under **⚙ Shop setup** (the first start walks
you through it), or set the key in the environment:

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

Keys are stored in `~/.autorundown/config.json` (override the location with
`AUTORUNDOWN_HOME`) and are sent only to Anthropic.

### Trying a change without touching your real setup

```bash
python dev.py            # opens http://localhost:8757 with sample data
python dev.py --empty    # starts with no index: the first-start setup checklist
python dev.py --reset    # throw the dev data away and start over
```

A separate, throwaway AutoRundown: its own settings, accounts and index in
`.dev/` (never your real `~/.autorundown`), on port 8757 so it can run next
to the real one, and reachable only from this PC. The sample manuals are
invented text — never use a value from them on a car. No API key is copied in,
so nothing costs money unless you add one.

### In a shop: who can use it

**The PC running AutoRundown is the admin.** Shop setup -- the API key,
imports, removing manuals and mechanics' accounts -- is only available in a
browser *on that PC* (`http://localhost:8756`). Phones and other computers
can search and ask -- they never see Shop setup, and the server refuses
those requests from them. The one exception is **Add a car** for a
*manager* account (below).

**Two account levels** (Shop setup → *Phones & mechanics* → *Level* on
each account, saved as soon as you pick it):

| Level | Can |
|---|---|
| **Mechanic** | search, AI chat, the parts list, send a car to the desk |
| **Manager** | all of that, plus **Add a car** from their own computer: pick a car the box marks *Not downloaded*, download its zip from LEMON in that browser, **Upload the zip**; the import runs on the server. Their account (tap their name) lists the cars they added, each with **Remove** for one added by mistake |
| *Owner* | the PC itself (or a headless server through its SSH tunnel): everything, keys and accounts included. Never an account |

A lost manager phone can add cars until you **Disable** it; it can't see
or change keys, accounts or spending. Changing a level takes effect at
once, no new sign-in.

**With sign-in off, every device is a manager**: any computer or phone on
the shop network can add a car, with no account. Its **Cars added** button
lists the cars added that way -- one list shared by every device that
isn't signed in, so any of them can remove one. Keys, accounts and
settings still stay with the PC. Turn sign-in on to limit adding cars to
the accounts you make managers.

**Mechanics sign in** (on unless you turn it off: Shop setup → *Phones &
mechanics* → *Require each mechanic to sign in*):

- On the same page, add a mechanic's name (and, if you like, a monthly
  dollar limit). Their **sign-in QR** opens on the PC's screen.
- The mechanic scans it with their phone's camera: the phone opens
  AutoRundown already signed in, and stays signed in while it is used (30
  days unused ends it, or you sign it out). The QR works once, for 15 minutes, and stops working when
  you close it. A phone whose camera can't scan it types the 8-character
  code shown under the QR instead (same rules). A new phone later: the
  mechanic's **Sign-in QR** button.
- Lost phone or someone leaves: **Sign out devices** or **Disable**. It takes
  effect immediately.
- Every paid question is logged against the mechanic who asked; the same
  page shows each one's questions and dollars this month, with a bar against
  their limit, and the mechanic sees their own by tapping their name on the
  phone. `python ask.py --usage` lists it by user. Over the limit, asking is
  refused; keyword search keeps working.
- The top of the page has a QR that just opens AutoRundown, with its
  addresses written beside it.

**Who pays for AI answers** (Shop setup → *AI answers*):

- **One company key** (the default): every question goes on the key you
  saved; the page shows this month's total for everyone.
- **A key per mechanic**: you make one API key per mechanic at the
  provider's key page ("Get a key") and enter it there with the credit you loaded on
  it. Each mechanic's questions go on their own key; the page shows what was
  spent on it and roughly what is left. *Left* is AutoRundown's own estimate
  (the amount you entered minus what it logged on that key) -- the provider
  doesn't tell an ordinary key its balance -- so after adding credit or
  swapping the key, use **Topped up / new key**. A mechanic with no key sees
  the AI chat greyed out with the reason (so does the PC before its key is
  added); their questions never go on another key. Questions asked on the PC
  itself still use the PC's key.

**From the phone to the desk.** Pick the car on a phone in the bay -- type
it, Browse, or type or paste its VIN -- and tap **Send this car to the desk**.
The PC shows *Car waiting from Daxton: 1987 Mercedes-Benz 190 E 2.3 16 (VIN
…) -- Open*; Open picks the same car, model and engine there, ready for the
big-screen diagrams and parts views. The PC lists the latest five from every
mechanic; a mechanic's other devices see only their own. Cars disappear
after 24 hours, when opened, or with the ×. With sign-in off there are no
names: a car sent from a phone that isn't signed in also shows on every
other device on the network that isn't signed in (the phone says so under
the button).

With sign-in off, anyone who can reach the PC on the network can search and
ask (on your API key), as before. Either way, also keep customers off that
network: put the PC on the staff network, not the guest wifi (most routers
isolate guest-wifi devices from everything else).

### Reaching the shop from outside it: Tailscale

[Tailscale](https://tailscale.com) puts your own computers and phones on a
private network of their own (a "tailnet"), wherever they are, without
opening anything on the shop's router. Install Tailscale on the PC (or the
Ubuntu server) and on each device that should reach it, and sign them in to
the same Tailscale account. Then open, from any of them:

```
http://<pc name>.<your tailnet>.ts.net:8756
```

(the name Tailscale shows for the PC; its short name and its 100.x address
work too). AutoRundown asks Tailscale for this name itself; nothing to set
up. Everything else is as on the shop network: a device that comes in over
Tailscale is never the owner, and with sign-in off it is a manager. Only
devices on your tailnet can reach the server that way, which makes running
without sign-in safer than on an open shop network.

- **Windows**: the firewall rule Windows made when the app first ran allows
  *Private* networks only. If a tailnet device can't connect, check the
  Tailscale network's category in Windows' network settings.
- **Ubuntu**: `curl -fsSL https://tailscale.com/install.sh | sh`, then
  `sudo tailscale up`. With `sudo tailscale up --ssh` the owner's SSH tunnel
  (above) also works over Tailscale, from anywhere.
- **Don't use `tailscale serve` or Funnel in front of AutoRundown.** They
  are a proxy on the same machine: every request would come from the
  machine itself, which is how the app recognises its owner. Funnel would
  also put the app on the public internet.

### HTTPS on the shop network (from source only)

The installed app runs on plain HTTP: HTTPS needs every phone to install
a certificate, which the shop decided against (2026-11-10). On plain HTTP
the AI chat's microphone works on the PC but not on phones. Running from
source, you can still have it:

```bash
python serve.py --https
```

No public certificate authority will sign for an address like
`192.168.1.20`, so AutoRundown makes its own small one, once, in
`~/.autorundown/tls/`, and issues a certificate for this PC's addresses
(re-issued by itself when the PC's address changes). Each phone installs the
authority once from `https://<PC address>:8756/ca.crt`:

- **iPhone/iPad:** open that link in Safari → Allow → Settings → *Profile
  Downloaded* → Install; then Settings → General → About → *Certificate Trust
  Settings* → turn it on.
- **Android:** download it, then Settings → Security → *Encryption &
  credentials* → *Install a certificate* → *CA certificate*.

Until a phone has it, the browser shows a warning that can be clicked
through; the connection is still encrypted. The authority is restricted to
private addresses and `.local` names, so it cannot be used to impersonate
any real website, even if its key were copied off the PC.

### Command line

```bash
# ask a question
python ask.py --vehicle f-150 "torque for the front caliper anchor plate bolts"

# keyword search — no API call, no key needed, costs nothing
python ask.py --vehicle f-150 --search "caliper anchor plate"

# what have I spent?
python ask.py --usage

# list indexed vehicles
python ask.py --list
```

### Use it from Claude (MCP)

`mcp_server.py` lets Claude Desktop or Claude Code **on this PC** look
things up in your library: find a car (by name, year, VIN or FIN), search
its manuals and parts, read a page, look at a page's figures as images
(a scanned page or a wiring diagram, zoomed into a region if the print is
small), and get the job's torque values,
fluids, labour times, service schedule, bulletins and your question
history. It asks the running app (http://127.0.0.1:8756), so Claude sees
what the web page shows, filtered to the car. It is **read-only and free**:
it never runs Ask, so it spends nothing on your AI keys, and it cannot
change settings, accounts, keys or imports. It accepts only this PC's own
address. It tells Claude to cite the pages it used and to give values
as printed, but the app's own citation check runs only inside Ask, so
check what Claude tells you against the page.

```bash
pip install "mcp>=2.3,<3" pillow
# Claude Code:
claude mcp add autorundown -- python C:\path\to\AutoRundown\mcp_server.py
```

For Claude Desktop, add this to `claude_desktop_config.json` (Settings >
Developer > Edit config):

```json
{"mcpServers": {"autorundown": {"command": "python",
  "args": ["C:\\path\\to\\AutoRundown\\mcp_server.py"]}}}
```

The app must be running. If yours is on another port, set
`AUTORUNDOWN_URL` (an `"env"` entry in the config). It runs from a source
checkout; the installer does not ship it.

#### From claude.ai (custom connector, through Tailscale Funnel)

claude.ai reaches a custom connector from Anthropic's servers, not from
your phone, so the connector needs a public HTTPS address. Tailscale
Funnel gives one, and it publishes **only the connector's port (8795),
never the app**. Every request must carry a long random token.

claude.ai calls Funnel on port 443 only, and Funnel publishes a whole
port: every page that name serves. While a name has Funnel on, browsers
that use secure DNS also look it up at Tailscale's relays, and its
tailnet-only pages hang. So give the connector **a Tailscale node of its
own**: a second tailscaled that runs as you, in userspace mode. On a Linux
server set up with `packaging/linux/install.sh`, once, with no sudo:

```bash
cd ~/AutoRundown
mkdir -p ~/.local/state/autorundown-ts
bash packaging/linux/install.sh                  # starts autorundown-tailscale
S=$XDG_RUNTIME_DIR/autorundown-ts.sock
tailscale --socket=$S up --hostname=autorundown-mcp    # open the link, approve it
tailscale --socket=$S funnel --bg 8795                 # https://autorundown-mcp.<tailnet>.ts.net
.venv/bin/python mcp_server.py --new-token       # writes ~/.autorundown/mcp_connector.txt
bash packaging/linux/install.sh                  # starts autorundown-connector (127.0.0.1:8795)
```

The connector refuses to start if Funnel on either node would publish
anything besides itself, or the app. On Windows, use `pip install -r
requirements-dev.txt`, `python mcp_server.py --new-token`, `--autostart on`
(start at sign-in) and `tailscale funnel --bg 8795`, on a machine whose
name serves nothing else.

Then, in claude.ai, go to Settings > Connectors > Add custom connector and
copy the values from `mcp_connector.txt`. If the dialog has Request
headers, use the `/mcp` URL plus the `Authorization: Bearer …` header
(the dialog may say "No response from this URL" first, because `/mcp`
needs the token: Continue anyway).
If it doesn't, choose "No sign in" and use the URL that ends in the
token. The token opens the same read-only tools as above, including
question history. Keep the file private. `--new-token` replaces the token,
and the old one stops working within a minute. The connector
refuses to start while Tailscale Serve or Funnel points at the app's port
8756.

---

## What you can look up

The left side has two tabs, each with its own box and results, so you can
switch between them without losing either:

- **AI chat**: ask a question and the AI gives a short answer from the manual
  and opens the page it comes from. Then tell it what you tested and what you
  found ("did tests A1-A4, all OK; A5 shows 0 V -- is the switch the
  culprit?") and press **Send**: it answers from the manual again -- what the
  page says those results mean, or its next step -- citing the page, and says
  so when the manual doesn't settle it. It never answers from outside your
  manuals. Each reply's sources are checked like the first answer's, and the
  pages the chat already used are sent again so the test stays in view. Each
  message is one AI call; a chat holds 10 follow-ups, and **New chat** starts
  another. The chat reads top to bottom like any chat window, the box under
  it; the newest reply's page and tabs are shown, and tapping an earlier
  reply brings its page and tabs back (no new AI call). The AI model menu and
  the session's spend show in this tab only.
- **Voice**: the microphone beside **Ask** fills the box from speech (the
  browser's own speech to text -- Chrome and Edge send the sound to Google's
  or Microsoft's speech service; it needs HTTPS or this PC; on a phone the
  keyboard's own microphone works too). It never sends: you still press
  **Ask**. **Read aloud** on an answer reads it and its values with the
  device's own voices.
- **Keyword search**: the manual's own words, free, no AI. Numbers work too:
  a part number as printed (`A 201 880 25 71`, `A2018802571`, or its start,
  `A 201 880`) finds the parts that carry it, and a manual document number
  (`AR20.10-P-1271A`, or an older manual's job number such as `88-0220`)
  opens that document first, your car's version before other models'.

One question fills every source at once. The answer (or the search's
matching pages) stays on the left; the **right box** has a tab for
each source -- on a phone, the bar at the bottom with the short names Manual,
Parts, Labour, Fluids, Torque, each opening the **Document** view. After an
AI answer, every tab is searched with the same search terms the AI made from
your question; after a keyword search, with the words you typed. That is a keyword
search, not another AI call, so the tabs cost nothing, and each tab shows how
many results it has (a tab with none is dimmed). Always within the car you
chose:

| Tab | Shows |
|---|---|
| **Manual page** | Before a question: **your car's manual as contents** -- a Mercedes WIS car by function group and subgroup (42 Brakes - hydraulic and mechanical systems > 42.10 Service brake > its documents; names from WIS, pulled with the vehicle tables), other manuals by their own chapters; open a section, then a page (**← Manual contents** goes back with your sections still open). After a question: the page the answer points at, or any page you open. |
| **Parts** | For a LEMON car, the parts lists in its manual (part, maker, OEM number, price, as printed) for the job asked about. The Mercedes parts catalogue (EPC), when imported. Before a question: **your car's parts diagrams**, by group as the catalogue reads (chassis, each engine, options > group > subgroup) -- open one and its exploded drawing and parts list show right there; **tap a number on the drawing** and the list below shows just its parts, as in Mercedes' viewer (tap more numbers to show more; tap one again, or **Show all parts**, to undo) -- the view stays where it is and the picked numbers turn red. Old numbers say so: **Superseded by A 201 820 52 44**, and the callout's current line is marked **Current**. **Tap a part number** to copy it -- digits only, "A 210 321 23 04" copies as 2103212304. **Add** on a line puts that part in your **Parts list**, which opens over the whole page (the **Parts list** tab on the window's edge, or the button under the drawing): your parts by car and by section of the catalogue ("82 Electrical system / 120 Pane wiper"), each section's drawing one tap away to check a part or add more, with quantities, Copy all (number, quantity and name per line, for an order form or a spreadsheet), and **Find it at** links per part: each supplier's own part-number search, opened in a new tab -- FCP Euro, ECS Tuning and RockAuto for a Mercedes or another European car, RockAuto for the rest. **Shop setup → Parts suppliers** changes the list: add your local store (its search address with `{pn}` where the number goes), take one off, or say which makes each is for. The list is kept in that browser (each phone has its own); the app asks no supplier for prices. A line of the drawing's list marks (and shows) its number on the drawing. A page with several drawings puts each in its own dropdown with the parts printed on that drawing. After a question: each matching page's part lines -- callout, number, name, which models it fits and how many, supersessions and footnotes ("up to engine 32946334") -- each page's drawing and full list one tap away, and the diagrams folded underneath. Under every parts drawing, **Repair procedures**: the manual's jobs for that part (rear bumper: "Removal and installation of rear bumper"), found by the part's name in your car's manual, its own group first -- a match by name, not a link the manual makes; each opens in a pop-up. |
| **Labour times** | Mercedes flat-rate times for the exact model (WIS), or for a LEMON car its manual's own labour-time pages (standard and warranty hours, as printed) -- empty until you ask or search, then the job itself (both versions where an automatic and a manual gearbox differ), with any other operations that mention it folded away below. |
| **Capacities** | On top, **Fluids for your car** (WIS, once you pick the model or engine): engine oil with its Mercedes oil sheets (MB 229.x), coolant, axles, transfer case, power steering, brake fluid, refrigerant, fuel tank -- each in your car's column of WIS's capacity sheets. Below, the capacities on this job's pages. |
| **Torque specs** | The torque values of this job, part then specification: on the answer's pages (or the top search hits) and, for WIS, on the procedures they link to ("remove the oil pan bottom section" brings its bolts). |

Under the question, **History** lists earlier chats and searches (on the PC
everyone's; a signed-in mechanic sees their own): opening a chat shows it
again exactly as it was, every follow-up included, with no new charge, and you
can carry on from there. **New chat** (or **Clear search**) puts every tab back
to browsing the car (Parts diagrams, Fluids) without changing the car. On a
wide screen, **⇤ Wider** at the end of the tab row hides the question column
so the results get the whole window; for a little more or less, drag the line
between the two sides (double-click it to put it back). Both are remembered on
that device.

WIS value tables are read from the document's own table layout, so each value
stays with its own part and only your engine's or model's column is shown;
a column that also depends on something the car box can't know (an option
code, a chassis number) is shown with "Only for: …". Automatic transmission
fluid is not on the fluids card: WIS lists it per gearbox, which the car box
doesn't know.

Values that name only another engine or model are left out, and every row
links to the page it came from: tables often list several engines, so the page
is where you confirm the row is yours. A manual page opens in its **Original
layout** -- a WIS page redrawn from WIS, a LEMON page as the manual's own page
(without LEMON's website around it) -- with **Reading view** (the extracted
text) a tap away; a page with no original shows its text. A parts page opens
as its list.

## How it answers

1. Claude rewrites your question into manual terminology
   (*"how much oil does it take"* → `engine oil capacity`).
2. Those queries run against a SQLite FTS5 index, BM25-ranked, scoped to the
   selected vehicle.
3. Results from each query are merged **round-robin**, so a multi-part question
   keeps a share of context for every part rather than letting one sub-question
   crowd out the rest.
4. Claude answers from the retrieved passages only, copying values exactly.
5. Every citation is verified against the retrieved set.

Claude does not retell the manual. An answer is one to three sentences, a
table of the values the job needs, and **the manual page itself, opened beside
the answer**: the procedure for "how do I…", the spec table for "what is the
torque…". The page is the authority; the summary only points at it.

| Field | Holds |
|---|---|
| `document_page` | The one page to open beside the answer (verified like any citation) |
| `specs` | Values only — a torque, a capacity, a clearance — shown as a table |
| `figures` | A diagram on *another* page that the job needs (shown as a link) |
| `caveats` | Applicability warnings, or a genuine conflict between pages |

A value is a number, never *"see Fig 15"*: a picture belongs to its page, which
is one tap away. An answer with no page (not found, or withheld) clears the page
panel to "No manual page for this answer", so an earlier answer's page never
reads as this one's source.

**On a phone** the screen is one column: the car as a single line at the top
(tap **Change** for the car box, Browse, VIN, the scope note and Options, full
screen), **Answer | Document** under it, then **AI chat | Keyword search**,
the question docked at the bottom (**Ask** / **Send**, or a magnifier in
Keyword search), and the right box's tabs as a
bottom bar (Manual, Parts, Labour, Fluids, Torque; a tap opens that tab in
**Document**). An answer's page loads into
**Document** (a dot says one is waiting) and opens with *Open manual page*;
the phone's Back, or a swipe to the right, returns to the answer.

**Recent cars.** Clicking into the car box (on a phone: tapping **Change**)
lists the last ten cars picked on that device, newest first -- one tap, or the
arrow keys and Enter, picks one again with the same model, engine and year it
had. Each row has a **×** to drop it, and **Clear history** empties the list.
The list is kept in that browser only, so each phone in the shop has its own;
typing in the box replaces it with the usual suggestions.

**Cars not downloaded yet.** Typing a car also lists, under your own manuals,
cars from the LEMON catalogue (the same list as Shop setup → Manuals → LEMON)
that aren't on this PC, marked **Not downloaded** -- "2016 Ford F-150" gives
the 2016 F-150s; more words narrow it. Picking one shows **Add this car** under
the box (on this PC only): if the car's LEMON folder is already on the PC,
beside LEMON manuals imported before, it is imported in the background with a
progress bar and selected when done. Otherwise it opens the car's page on
LEMON's site in your browser: click *Download .zip for offline use*, type
*human* where LEMON asks, press *Download manual*, save the zip in Downloads,
and AutoRundown imports it as soon as it arrives (the card waits 45 minutes).
If AutoRundown runs on another computer (a server you reach over SSH), the
zip lands on the computer you browse from: press **Upload the zip** on the
card and pick it; it is checked, kept only if it is this car's, and imported
the same way. If LEMON's site
isn't answering, Operation CHARM's page is offered instead (1982-2013, to read
online). AutoRundown never downloads from either site itself. Shop setup →
Manuals → LEMON → **Add a car** does the same from a search.

**Scan VIN.** In the car sheet (or the VIN dialog, Browse → VIN) **Scan VIN**
opens the phone's camera: photograph the VIN label, its barcode (Code 39 on
the door jamb, Data Matrix or QR on newer labels) or the VIN plate. The photo
is read on the phone itself — a barcode reader and OCR, no AI, nothing
uploaded, no internet needed (the libraries ship with AutoRundown, ~5 MB
fetched by the phone the first time). What was read fills the VIN box with
the part of the photo it came from; check it against the car and tap
**Find**. Every VIN — typed, pasted or scanned — is checked first: I, O and
Q are refused with the 1/0 fix offered, and a US VIN whose check digit
(position 9) doesn't match gives only the model series, never an exact
model or engine, because one wrong character can name another car.

Citations name the page rather than just numbering it — `p6706 · Front Brake
Caliper Anchor Plate: Removal`. Titles are resolved locally from the index, so
they cost no tokens and cannot be invented.

### Following the wiring

Two kinds of link are reconstructed in the source pane, both free — no API
call is involved in either.

**The manual's own cross-references.** "Refer to: Interior Lamps for schematic
and connector information" was a real link in the source HTML. Those are
preserved and clickable, plus listed under "Referenced pages". A Mercedes WIS
page's references to other documents ("AR42.10-P-0100A", or an older manual's
"Removing and installing air cleaner (09-0400)") are links too, in both
Reading view and Original layout. Any reference opens the page in a pop-up
over the one you are reading: pick another model's version if the document
has several (your car's first), follow references inside it with Back, or
"Open as page".

**Connector IDs.** `C906` appears as bare text, but the archive files its
pinout and its physical location on two separate pages. Those are indexed by
id at ingest, so any mention becomes a chip: click it and you get one card
with the connector end view (pin numbers, wire colours, circuit functions,
pigtail part numbers) above the harness routing diagram showing where it sits
on the vehicle.

Only ids that actually resolve to pages are linked — matching the `C###`
pattern blindly would turn DTC codes and table data into dead links. This is
archive-dependent: the tested Ford manual yields 529 connectors, while a 1987
Mercedes manual predates the format and yields none, in which case no chips
appear and nothing else changes.

### Why keyword search rather than embeddings

Manual text is dense with exact terms — part names, `3.5L`, `coil-on-plug`,
`anchor plate` — which is where BM25 is strong and pure vector search is weak.
Letting Claude choose the search terms recovers the natural-language phrasing
embeddings would have given, without a multi-gigabyte model download or an
embedding pass over every chunk.

If retrieval starts missing on vague questions, that is the point to add vectors
alongside BM25 — not before.

---

## Choosing an AI provider

Shop setup → *AI answers* → **Default AI provider**: Anthropic (Claude, the
default), Google Gemini, xAI (Grok) or DeepSeek. Each has a **Get a key**
button that opens that provider's API-key page: sign in and create a key,
copy it, paste it in -- the key box has its own provider menu, so a second
provider's key can be added without changing the default. Every provider
with a key is offered in the question box's model menu (below); in "A key
per mechanic" mode a mechanic sees the providers they have a key for.

Whichever provider answers, the answer goes through the same checks: every
value and page must be one the search actually returned, values for other
engines of the car are hidden, and an answer left with nothing behind it is
not shown. Answers were tuned and evaluated on Claude; the other providers
have been tested only against a stand-in (no paid question yet), so try one
before relying on it.

**Gemini's free tier**: Google offers Gemini Flash and Flash-Lite free of
charge with low request limits (not Gemini 4 Argon). On the free tier Google
says it may use what is sent to improve its products -- here, your questions
and the manual pages sent with them; with billing turned on it does not.
Check [Google's pricing page](https://ai.google.dev/gemini-api/docs/pricing)
for the current terms.

## Choosing a model

Pick it from the menu beside the question box: every model of every
provider with a key, grouped by provider, the default first. The model
picked says which provider answers; the choice is remembered on that device
until the default changes. The default is under Shop setup → *AI answers*,
and **Models in the question box's menu** unticks the ones you don't want
offered (the default always is). Out of the box the default is Sonnet 5:
an answer is a few sentences and the page, so Opus costs more than it adds.
**Check ... for newer models** asks that provider for its current model
list (free: no tokens) and offers what the menu lacks, each with **Add**;
an added model's price isn't known to AutoRundown, so its questions show
"cost not tracked", and the prompts were tuned on the built-in models -- try
one before relying on it.
On the command line, `ask.py --model`
(any provider's model; its company key pays).

Prices as listed by each provider on 2026-10-16 (USD per million tokens):

| Model | Price /M in–out | Per question | Eval |
|---|---|---|---|
| `claude-opus-5` | $5 / $25 | ~$0.05 | — |
| `claude-sonnet-5` | $2 / $10 | ~$0.02 | 7/7 |
| `claude-haiku-4-5` | $1 / $5 | ~$0.01 | 7/7 |
| `gemini-4-argon` | $2 / $10 ($4 / $20 from 2026-12-01) | ~$0.02 | — |
| `gemini-3.8-flash` | $0.75 / $3.75 ($1.50 / $7.50 from 2027-01-01) | ~$0.008 | — |
| `gemini-3.5-flash-lite` | $0.30 / $2.50 | ~$0.004 | — |
| `grok-4.7` | $2 / $6 | ~$0.02 | — |
| `grok-4.3` | $1.25 / $2.50 | ~$0.01 | — |
| `deepseek-v4-pro` | $1.32 / $3.96 peak, half off-peak | ~$0.01 | — |
| `deepseek-flash` | $0.30 / $1.20 peak, half off-peak | ~$0.003 | — |

The spend log records the provider and model of every question
(`python ask.py --usage`). A model whose price AutoRundown doesn't know is
logged as "cost not tracked" rather than with a made-up number.

Retrieval does the finding, so the model's remaining job is reading passages and
copying values exactly — which Haiku handles well at roughly half of
Sonnet's cost.

One difference the eval does not capture: when the same spec is printed on
several pages in several units, Sonnet reliably folds it into one entry citing
every page, while Haiku tends to split it into two entries for the same
fastener. Both are correct; Haiku is just noisier to read.

Diagnostic questions ("why is X not working") pull far more pages into context
than a spec lookup and cost proportionally more — expect $0.07–$0.10 on Sonnet
versus ~$0.03 for a torque value.

Request parameters adapt per model: Haiku 4.5 predates adaptive thinking and the
effort setting, so those are omitted rather than sent and rejected.

---

## Validation

```bash
python eval.py           # free — no API calls
python eval.py --answers # spends credit, prints an estimate first
python eval.py --answers --case caliper-anchor-torque --model claude-haiku-4-5
```

The default check is free and catches indexing, dedup, ranking, and
variant-filter regressions — most of what actually breaks. The answer check is
opt-in, announces its estimated cost, prints a running total so a Ctrl-C still
tells you what was spent, and can be scoped to a single case and a cheap model.

Run the paid check after changing prompts, retrieval, or models — not routinely.
It has already caught a prompt tweak that fixed one problem while silently
breaking another.

The rest of the checks are free and need no real manuals -- they build
their own small corpora:

```bash
python tests/test_records.py      # any of tests/test_*.py; CI runs them all
python eval_wis.py                # Mercedes WIS retrieval + wrong-vehicle guards (real index)
```

Contributors: `tools/container/README.md` starts a throwaway test box (Docker
on a Linux machine, sample data, no network) and runs every CI check inside
it; `tools/container/remote.sh` drives one on a Linux server from Windows.

**The shipped cases are archive-specific** — they cite page numbers from one
particular manual set and will not pass against a different archive. Replace
them with known answers from your own: look a spec up by hand, note its page,
add an entry. A handful is enough to catch what matters.

Every paid question is logged with its source (`web` / `cli` / `eval`), model,
tokens, and cost, so spend can be attributed after the fact rather than guessed
at.

---

## Adding a new archive format

Everything downstream reads one normalized shape, so supporting a new archive
layout is a single file. Subclass `Importer`, emit `VehicleRecord` and
`PageRecord`, and register it:

```python
@register
class MyImporter(Importer):
    name = "my-archive"

    @classmethod
    def detect(cls, root): ...      # recognize the layout
    def discover(self, root): ...   # yield VehicleRecord
    def pages(self, vehicle): ...   # yield PageRecord
```

Indexing, search, the query layer, and the UI need no changes.

Three importers ship:

- **`lemon`** — HTML manual archives (one directory per vehicle, `pages/*.html`
  plus `images/`).
- **`records`** — a normalized corpus (`records.jsonl` + `manifest.json`, the
  contract in [`extractor/IMPORT_SPEC.md`](extractor/IMPORT_SPEC.md)). The
  Mercedes WIS extractor in `extractor/` writes one from your own licensed WIS
  installation; any other source can do the same and needs no code here.
- **`folder`** — generic fallback for a plain directory of HTML, text, or PDF,
  inferring what metadata it can from paths. PDF support needs
  `pip install pypdf`.

All three can be run from Shop setup → *Manuals*, which detects which one a
folder needs.

**One car from Operation CHARM** (Shop setup → *Manuals* → *LEMON*). CHARM
(charm.li, 1982-2013) shares its whole archive as one 758 GB torrent.
`charm_download.py` downloads a single car from it, with no website needed:
point it at `operation-charm.torrent` (charm.li's About page, "Download our
data!"), name the car, and *Check size* fetches the car's text and shows what
the rest needs before anything big starts. A 2013 Toyota Corolla took about
40 minutes in all: 1.4 GB for its text and the archive's index, 1.1 GB for
its images, 580 MB kept. Speed depends on who is sharing CHARM at the time;
*Text only* skips the images. It only uses the swarm, never seeds, and deletes
the torrent data afterwards; the car is imported like a LEMON manual. Needs
libtorrent: bundled in the Windows installer; on a Linux server
`sudo apt install python3-libtorrent`, then run `install.sh` again; elsewhere
`pip install libtorrent`.

---

## Design notes

Findings from building this that are worth knowing before you extend it.

**HTML archives need no OCR.** The obvious design for scanned manuals puts OCR
at the center — layout-aware table detection, bounding boxes, long resumable
runs. If your archive is already HTML, none of that applies: spec tables are
real `<table>` elements, so row/column association survives intact and a
torque-angle spec like `Stage 1: 62 lb.in (7 Nm), Stage 2: 50°` is preserved
verbatim. Indexing is minutes, not hours. The OCR stage is deliberately absent;
if you point this at genuine scans, that is the piece to add, and the importer
interface is where it plugs in.

**Archives duplicate themselves.** The tested archive files each article under
several folders — roughly 3.2 copies each. Indexed naively, the top 10 results
were really 3 distinct answers repeated. Pages are deduplicated by content hash;
the first copy is indexed and later copies point at it, so citations always name
a canonical page.

**One manual can contain several engines.** A 3.5L manual may also carry pages
for the 2.7L and 5.0L variants — thousands of them. Answering a torque question
from the wrong engine's page is the exact failure this tool must not have, so
such pages are flagged at import and excluded from search by default. A toggle
reveals them, labelled.

Residual risk: some sibling-engine pages sit in the main tree identified only by
their title. The prompt requires stating exact applicability and flagging any
mismatch, but check the cited page when the spec matters.

**Keep the manual's own cross-references.** Manual text is full of "Refer to:
Interior Lamps for schematic and connector information", where the name was a
link to another page. Strip the `href` and you leave a dead reference the
reader can see but not follow — which is precisely the trail needed when
chasing a connector during diagnosis. Roughly half the pages in the tested
archive carry such links. They are preserved as inline markers, rendered as
clickable cross-references in the source pane plus a "Referenced pages" list,
and stripped before the text reaches the model — showing them would invite
citing a page whose content was never retrieved.

**Diagram paths vary.** Images may be flat (`images/GFD41117.jpeg`) or nested
(`images/IMP49Q313/euro210/551068321.png`). References are kept relative to
`images/` rather than reduced to a filename, or nested ones cannot be resolved.
UI chrome under `icons/` is also served as `<img>` and is excluded. A flat
archive hides this bug completely.

Measured on two vehicle archives (~46k source pages, ~865 MB of HTML and
images): 16,034 unique pages after dedup, 21,401 searchable chunks, 189 MB
index, 39 seconds to build.

---

## Project layout

```
autorundown/             the app (everything the installer ships)
  importers/             archive-specific code lives ONLY here
    base.py                Importer interface + normalized records
    lemon.py               LEMON HTML archives
    records.py             normalized corpus (records.jsonl), e.g. Mercedes WIS
    folder.py              generic fallback (HTML / text / PDF)
    data/                  hand-made reference tables (years, engines, LEMON catalogue)
  extract.py             HTML -> text, tables -> pipe tables
  index.py               SQLite FTS5 schema, chunking, dedup, connectors, usage log
  search.py              BM25 retrieval with mandatory vehicle filter
  synonyms.py            shop words -> the manuals' words ("valve cover")
  query.py               Claude planner + answerer + citation verification
  server.py              local web server (FastAPI)
  auth.py                the PC is admin; optional mechanic accounts, sign-in QRs
  handoff.py             cars sent from a phone to the desk ("Send this car to the desk")
  qr.py                  QR codes as SVG (segno)
  tls.py                 local certificate authority for --https
  importer_jobs.py       imports started from Shop setup
  lemon_catalogue.py     the LEMON catalogue tree
  charm.py, charm_fetch.py   one car from Operation CHARM's torrent (reader, swarm)
  wis_links.py           WIS cross-references, wiring-diagram hotspots, codes, labour
  wis_original.py        WIS "Original layout" view
  html_original.py       LEMON / folder HTML pages' "Original layout" (cleaned)
  launcher.py, autostart.py, mdns.py   Windows tray, start at sign-in, autorundown.local
  web/index.html         the whole UI, one responsive page

serve.py                 start the server
ingest.py                build / update the index
ask.py                   command-line questions, keyword search, spend
rebuild_wis.py           replace the Mercedes WIS part of the index in place (keeps other manuals and the spend log)
remove_manuals.py        remove a manual (or all Mercedes WIS) from the index
charm_download.py        one car from Operation CHARM's torrent (--plan sizes it first)
unzip_lemon.py           unpack a LEMON car's zip from Downloads (run by "Add this car")
dev.py                   throwaway local instance with sample data (port 8757)
eval.py, eval_wis.py     retrieval checks against a real index (free)
mcp_server.py            read-only MCP server: Claude on this PC (stdio) or claude.ai (--http, a connector) looks things up in the running app

tests/                   free test suites (python tests/test_<name>.py)
tools/                   sample-data makers, README screenshots, JS check, catalogue builders
  container/             test boxes: the app in Docker with sample data, no network
  sandbox/               a fresh install of the MSI in Windows Sandbox
extractor/               Mercedes WIS extractor (reads your own licensed install)
packaging/windows/       the MSI (WiX) and its first-start UI check
packaging/linux/         install.sh + systemd unit for a headless Linux server
docs/                    setup on a new PC, WIS extraction notes, QA reports, images
```

---

## Non-goals

No ads. No hosting or redistributing manual content. No native mobile app. No
multi-tenant cloud version.

---

## Safety

AutoRundown's answers are written by an AI model from the manual pages it
retrieves. It checks that every cited page was actually retrieved and refuses
rather than guessing, but the model can still misread a page, pick the wrong
row of a table, or miss a note that applies to your vehicle. **Always open the
cited page and check the value or procedure yourself before you tighten, fill,
wire or replace anything.** Torque, fluid and electrical mistakes can damage a
vehicle and injure people. You use this software at your own risk; see the
warranty disclaimer in [LICENSE](LICENSE).

---

## Legal

**This project is a document parser and search tool. It ships no manual
content, and none is bundled, hosted, or distributed with it.**

Service manuals are generally copyrighted, and public availability is not the
same as a licence. You are responsible for having lawful rights to whatever
archive you point this at.

AutoRundown works equally well on legitimately purchased factory PDFs, on
manufacturer subscription exports you are entitled to, and on manuals that came
with a vehicle — and that is its intended use. Pointing it at material
redistributed without the publisher's permission does not become lawful because
a tool made it searchable; that remains the archive owner's decision and
responsibility, not something this software grants.

**Trademarks.** Mercedes-Benz, WIS, EPC and other names are trademarks of their
owners and are used here only to describe what the software works with.
AutoRundown is an independent project, not affiliated with, endorsed by or
sponsored by Mercedes-Benz Group AG or any other manufacturer. The Mercedes WIS
extractor reads only an installation the user is licensed to use; the user is
responsible for complying with the terms of that licence.

---

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io),
certificate by [SignPath Foundation](https://signpath.org). *(Applied for;
releases are unsigned until it is approved.)*

Only the Windows installer (`AutoRundown-<version>.msi`) is signed. It is
built from this repository's source by GitHub Actions on GitHub's own
runners (`.github/workflows/windows-msi.yml`), tested there, and only then
sent to SignPath by the `sign` job in `.github/workflows/ci.yml`. Nothing
built on a personal computer is ever signed.

**Team roles**

- Committers and reviewers: [cquester](https://github.com/Cquester)
- Approvers (each signing request is approved by hand on SignPath):
  [cquester](https://github.com/Cquester)

Changes reach `main` only through pull requests; who must approve what is in
[`.github/CODEOWNERS`](.github/CODEOWNERS).

**Privacy policy**

This program will not transfer any information to other networked systems
unless specifically requested by the user or the person installing or
operating it. In particular:

- A question typed into *Ask* is sent, with the manual passages it needs, to
  the AI provider the shop chose and gave a key for in Shop setup
  (Anthropic, Google, xAI or DeepSeek). Keyword search sends nothing.
  Shop setup asks that provider for its list of models when you click to
  check for newer ones.
- A CHARM download, when someone starts one, fetches that car's pieces from
  BitTorrent peers (and never uploads more than libtorrent needs to trade).
- On the shop network the app announces its name (`autorundown.local`) so
  phones can find it, and serves the people the shop signs in.
- *Add a car* and the parts suppliers' *Find it at* links open those sites in
  the user's own browser; the app's server makes no request to them.

Nothing is sent to the author of this program. There is no telemetry.

---

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 cquester.

The licence covers this project's own code and documentation only. It grants
nothing in any service manual, in Mercedes-Benz WIS/EPC software or data, or
in anything extracted from them; none of that is, or may be, committed to this
repository.

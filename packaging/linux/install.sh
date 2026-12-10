#!/usr/bin/env bash
# Set up AutoRundown on a headless Linux server (Ubuntu), from this checkout:
# a venv with the app's and the extractor's packages, and a systemd user
# service that starts at boot. Run it as the user who will own the app (and
# the Mercedes VM, if any) -- not as root. Re-running it is safe.
#
#   bash packaging/linux/install.sh            # install / update and start
#   bash packaging/linux/install.sh --check    # only say what is missing
#
# It installs no system packages itself; it says which `sudo apt install`
# to run when something is missing.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
USER="${USER:-$(id -un)}"
CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

if [ "$(id -u)" = 0 ]; then
    echo "Run this as the user who will own AutoRundown, not as root." >&2
    exit 1
fi

missing=()
command -v python3 > /dev/null || missing+=(python3)
python3 -c "import venv, ensurepip" 2> /dev/null || missing+=(python3-venv)
echo "AutoRundown in $REPO"
if [ ${#missing[@]} -gt 0 ]; then
    echo "Needed first:  sudo apt install ${missing[*]}" >&2
    exit 1
fi

# optional pieces: said, never required
if command -v VBoxManage > /dev/null; then
    echo "  VirtualBox: $(VBoxManage --version 2> /dev/null | head -1)"
else
    echo "  VirtualBox: not installed -- only needed for the Mercedes VM import"
    echo "              (sudo apt install virtualbox)"
fi
nashorn=""
for j in /usr/lib/jvm/java-8-*/jre/bin/java /usr/lib/jvm/java-11-*/bin/java; do
    [ -x "$j" ] && { nashorn="$j"; break; }
done
if [ -n "$nashorn" ]; then
    echo "  Java for the VM import: $nashorn"
else
    echo "  Java for the VM import: none with Nashorn -- only needed for the Mercedes VM import"
    echo "              (sudo apt install openjdk-8-jre-headless)"
fi
# libtorrent for "Add a car" from Operation CHARM's torrent (charm_fetch.py).
# PyPI has no Linux wheel for current Pythons, so it is the distro's package,
# linked into the venv below.
lt_so="$(python3 -c 'import libtorrent; print(libtorrent.__file__)' 2> /dev/null || true)"
if [ -n "$lt_so" ]; then
    echo "  libtorrent for CHARM cars: $lt_so"
else
    echo "  libtorrent for CHARM cars: not installed -- only needed to add a car from"
    echo "              Operation CHARM's torrent (sudo apt install python3-libtorrent)"
fi
[ $CHECK_ONLY = 1 ] && exit 0

# start at boot, before anyone signs in (a server nobody logs in to)
linger_hint=""
if [ "$(loginctl show-user "$USER" -p Linger --value 2> /dev/null)" != "yes" ]; then
    if ! loginctl enable-linger "$USER" 2> /dev/null; then
        linger_hint="sudo loginctl enable-linger $USER"
        echo "To start it at boot without signing in, run:  $linger_hint"
    fi
fi

# `systemctl --user` needs this user's systemd session: an SSH login has
# one; `su` / `sudo -u` leave XDG_RUNTIME_DIR unset even when it exists
if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -d "/run/user/$(id -u)" ]; then
    export XDG_RUNTIME_DIR="/run/user/$(id -u)"
fi
if ! systemctl --user show-environment > /dev/null 2>&1; then
    echo "No systemd session for $USER, so the service can't be set up." >&2
    echo "Sign in as $USER over SSH (not su / sudo -u) and run this again," >&2
    echo "or first run:  ${linger_hint:-sudo loginctl enable-linger $USER}" >&2
    exit 1
fi

if [ ! -x "$REPO/.venv/bin/python" ]; then
    echo "Creating $REPO/.venv"
    python3 -m venv "$REPO/.venv"
fi
"$REPO/.venv/bin/pip" install --quiet --upgrade pip
"$REPO/.venv/bin/pip" install --quiet -r "$REPO/requirements.txt" -r "$REPO/requirements-extractor.txt"
# the distro's libtorrent module, and only it, into the venv (not
# --system-site-packages: every other distro package would come along). It is
# built for the system python3 the venv was made from; if the two ever differ
# the import fails and the CHARM card says "libtorrent missing", nothing worse.
site="$("$REPO/.venv/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
find "$site" -maxdepth 1 -name 'libtorrent*.so' -type l -delete
if [ -n "$lt_so" ] && ! "$REPO/.venv/bin/python" -c 'import libtorrent' 2> /dev/null; then
    ln -s "$lt_so" "$site/"
    if "$REPO/.venv/bin/python" -c 'import libtorrent' 2> /dev/null; then
        echo "  libtorrent linked into the venv"
    else
        echo "  libtorrent is installed but the venv's Python can't load it" >&2
        find "$site" -maxdepth 1 -name 'libtorrent*.so' -type l -delete
    fi
fi

mkdir -p "$UNIT_DIR"
sed "s#@REPO@#$REPO#g" "$REPO/packaging/linux/autorundown.service" > "$UNIT_DIR/autorundown.service"
systemctl --user daemon-reload
systemctl --user enable autorundown.service > /dev/null
systemctl --user restart autorundown.service

# the claude.ai connector: only once its token exists (mcp_server.py --new-token)
connector="off -- see README, \"From claude.ai\""
sed "s#@REPO@#$REPO#g" "$REPO/packaging/linux/autorundown-connector.service" \
    > "$UNIT_DIR/autorundown-connector.service"
systemctl --user daemon-reload
if [ -s "$HOME/.autorundown/mcp_token" ]; then
    "$REPO/.venv/bin/pip" install --quiet "mcp>=2.3,<3" "Pillow>=10.1"   # Pillow: read_figure
    systemctl --user enable autorundown-connector.service > /dev/null
    systemctl --user restart autorundown-connector.service
    connector="on, 127.0.0.1:8795 (journalctl --user -u autorundown-connector)"
fi
# the connector's own Tailscale node (a userspace tailscaled as this user):
# only once its state folder exists -- see autorundown-tailscale.service
tsd="$(command -v tailscaled || true)"
if [ -n "$tsd" ] && [ -d "$HOME/.local/state/autorundown-ts" ]; then
    sed "s#@TAILSCALED@#$tsd#g" "$REPO/packaging/linux/autorundown-tailscale.service" \
        > "$UNIT_DIR/autorundown-tailscale.service"
    systemctl --user daemon-reload
    systemctl --user enable autorundown-tailscale.service > /dev/null
    systemctl --user start autorundown-tailscale.service
    connector="$connector; its Tailscale node: autorundown-tailscale"
    if [ -s "$HOME/.autorundown/mcp_token" ]; then
        systemctl --user restart autorundown-connector.service
    fi
fi

sleep 2
systemctl --user --no-pager --lines=0 status autorundown.service || true
cat << EOF

AutoRundown runs on port 8756.
  Shop setup (admin) from your own computer, over SSH:
      ssh -L 8756:localhost:8756 $USER@$(hostname)
      then open http://localhost:8756
  Phones on the shop network: http://$(hostname -I 2> /dev/null | awk '{print $1}'):8756
      (allow it through the firewall if one is on: sudo ufw allow 8756/tcp)
  Log:     journalctl --user -u autorundown -f
  claude.ai connector: $connector
  Update:  git pull, then run this script again
EOF

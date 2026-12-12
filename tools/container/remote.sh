#!/bin/bash
# Test boxes and checks on the Ubuntu test server, driven from the PC (Git
# Bash). Nothing runs on the PC: each call sends a copy of this working tree
# (uncommitted edits too, nothing generated or private) to a throwaway folder
# on the server, runs there, and removes the folder again.
#
#   bash tools/container/remote.sh box up [NAME]       # box.sh on the server; prints BOX name=... admin=... phone=...
#   bash tools/container/remote.sh box check NAME      # every CI check inside the box (~35 s)
#   bash tools/container/remote.sh box exec NAME CMD   # build | exec | list | down work the same
#   bash tools/container/remote.sh box fetch NAME PATH # copies it to .dev/box/NAME/ on the PC
#   bash tools/container/remote.sh tunnel NAME         # the box's admin + phone ports on the PC's localhost, until stopped
#   bash tools/container/remote.sh server-test [--ubuntu 24.04]   # install.sh in a throwaway systemd Ubuntu
#   bash tools/container/remote.sh run CMD...          # a READ-ONLY command in a copy of this tree with the
#                                                      # server's venv, e.g. python eval_wis.py (the live index)
#   bash tools/container/remote.sh clean               # Docker build cache + dangling images on the server
#
# The server is AR_TEST_HOST (default: ubuntuserver), reached over SSH with
# key sign-in. The box's addresses are the server's 127.0.0.1: open them on
# the PC through `tunnel` (ssh -L), which keeps "admin" arriving from
# loopback exactly as before.
set -euo pipefail

HOST="${AR_TEST_HOST:-ubuntuserver}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SSH=(ssh -o BatchMode=yes "$HOST")
DIR=""

die() { echo "remote: $*" >&2; exit 1; }
q() { printf '%q ' "$@"; }

cleanup() { [ -n "$DIR" ] && "${SSH[@]}" "rm -rf $(q "$DIR")" || true; }
trap cleanup EXIT

upload() {
    # the same files box.sh's snapshot takes, into ~/ar-test/src-XXXXXX
    DIR="$("${SSH[@]}" 'mkdir -p ~/ar-test && mktemp -d ~/ar-test/src-XXXXXX')"
    [ -n "$DIR" ] || die "could not make a folder on $HOST"
    tar -C "$ROOT" -c \
        --exclude-vcs --exclude=.git \
        --exclude=./.dev --exclude=./.sandbox --exclude=./sample_corpus \
        --exclude=./sample_lemon --exclude=./sample_epc --exclude=./sample_charm \
        --exclude=./dist --exclude=./build \
        --exclude='*.db' --exclude='*.db-wal' --exclude='*.db-shm' \
        --exclude=__pycache__ --exclude=node_modules --exclude=./tools/out \
        --exclude=./.claude/worktrees --exclude='*.log' \
        . | "${SSH[@]}" "tar -C $(q "$DIR") -x"
}

on_server() { "${SSH[@]}" "cd $(q "$DIR") && $*"; }

case "${1:-}" in
    box)
        shift
        upload
        if [ "${1:-}" = fetch ]; then
            [ $# -ge 3 ] || die "usage: remote.sh box fetch NAME PATH"
            on_server "bash tools/container/box.sh $(q "$@")"
            mkdir -p "$ROOT/.dev/box"
            on_server "tar -C .dev/box -c $(q "$2")" | tar -C "$ROOT/.dev/box" -x
            echo "on the PC: .dev/box/$2/"
        else
            on_server "bash tools/container/box.sh $(q "$@")"
        fi
        ;;
    tunnel)
        name="${2:-}"
        [[ "$name" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || die "usage: remote.sh tunnel NAME"
        ports="$("${SSH[@]}" "docker inspect -f '{{index .Config.Labels \"ar.ports\"}}' ar-$name")" \
            || die "no box ar-$name on $HOST"
        a="${ports%,*}"; p="${ports#*,}"
        echo "admin http://localhost:$a  phone http://localhost:$p  (until this stops)"
        exec ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes \
            -L "$a:127.0.0.1:$a" -L "$p:127.0.0.1:$p" "$HOST"
        ;;
    server-test)
        shift
        upload
        on_server "bash tools/container/server_test.sh $(q "$@")"
        ;;
    run)
        shift
        [ $# -ge 1 ] || die "usage: remote.sh run CMD..."
        upload
        on_server "PATH=\$HOME/AutoRundown/.venv/bin:\$PATH $(q "$@")"
        ;;
    clean)
        "${SSH[@]}" 'docker builder prune -af > /dev/null; docker image prune -f > /dev/null; rm -rf ~/ar-test/src-*; docker system df'
        ;;
    *) sed -n '2,/^set -e/{/^set -e/!p}' "$0"; exit 2 ;;
esac

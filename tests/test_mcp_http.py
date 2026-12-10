"""mcp_server.py --http (the claude.ai custom connector) -- FREE, loopback only.

    python tests/test_mcp_http.py

A fake app; the connector on a free port, with its own AUTORUNDOWN_HOME.
The token is let in two ways (Bearer header on /mcp, or /mcp/<token>);
anything else is 401/404, a foreign Host 421. It won't start without a
token, on a port next to the app's, or while Serve/Funnel points at the app.
Needs `pip install mcp` (requirements-dev.txt).
"""
from _paths import ROOT

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(ROOT))
import mcp_server  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += not ok


class FakeApp(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/vehicles/redirect"):
            self.send_response(302)
            self.send_header("location", "/api/admin/settings")
            self.end_headers()
            return
        if self.path.startswith("/api/admin"):
            body = b'{"secret":"admin"}'
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)
            return
        b = json.dumps([{"doc_id": "car-1", "make": "Mercedes-Benz", "model": "W201 190",
                         "year_range": "1982-1993", "doc_type": "manual",
                         "variants": "[]"}]).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeApp)
threading.Thread(target=fake.serve_forever, daemon=True).start()
HOST = "cams-beast.tail1.ts.net"
tmp = Path(tempfile.mkdtemp(prefix="ar-mcp-http-"))
env = {**os.environ, "AUTORUNDOWN_HOME": str(tmp),
       "AUTORUNDOWN_URL": f"http://127.0.0.1:{fake.server_address[1]}",
       "AUTORUNDOWN_MCP_PUBLIC_HOST": HOST}
env.pop("AUTORUNDOWN_MCP_TOKEN", None)
env["AUTORUNDOWN_MCP_WATCH_S"] = "1"
SCRIPT = str(ROOT / "mcp_server.py")


def run(*args, timeout=30):
    return subprocess.run([sys.executable, SCRIPT, *args], env=env, capture_output=True,
                          text=True, timeout=timeout)


# --- refusals before anything listens -------------------------------------------
r = run("--http", "--port", str(free_port()))
check("no token -> won't start (78: not restarted)", r.returncode == 78
      and "--new-token" in r.stderr)
for port in ("8756", "8765"):
    r = run("--http", "--port", port)
    check(f"port {port} (the app's, or a typo of it) refused",
          r.returncode == 78 and "too close" in r.stderr)
status = {"Web": {"pc.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8756"}}}},
          "TCP": {"8788": {"TCPForward": "127.0.0.1:8788"}}}
check("Serve/Funnel to the app is found", mcp_server.proxies_to(status, 8756)
      == ["http://127.0.0.1:8756"])
check("other Serve entries are not the app", mcp_server.proxies_to(
    {"Web": {"x:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:87560"}}}},
     "TCP": {"1": {"TCPForward": "127.0.0.1:8788"}}}, 8756) == [])

live = {"AllowFunnel": {"srv.ts.net:8443": True, "srv.ts.net:443": False},
        "Web": {"srv.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8790"}}},
                "srv.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8787"},
                                                "/audit": {"Proxy": "http://127.0.0.1:8788"}}}}}
check("Funnel on the connector's own port: nothing else public",
      mcp_server.funnel_exposes(live, 8790) == [])
live["AllowFunnel"]["srv.ts.net:443"] = True
check("Funnel on a port with other services: they are named",
      mcp_server.funnel_exposes(live, 8790) == ["srv.ts.net:443/ -> http://127.0.0.1:8787",
                                                "srv.ts.net:443/audit -> http://127.0.0.1:8788"])

# --- the app client: no redirect, no paths ---------------------------------------
cl = mcp_server.AppClient(env["AUTORUNDOWN_URL"])
try:
    cl.get("/api/vehicles", "redirect")
    check("a redirect from the app is not followed", False)
except mcp_server.AppError as e:
    check("a redirect from the app is not followed", "302" in str(e))
check("absolute paths are dropped, whatever the key",
      mcp_server._strip_paths({"archive": "C:/manuals/x", "unc": r"\\nas\m", "home": "/home/u/a",
                               "list": ["/var/x", "ok"], "keep": "Torque 30 Nm",
                               "file_path": "x", "route": "/api/page/1"})
      == {"list": ["ok"], "keep": "Torque 30 Nm", "route": "/api/page/1"})
check("Tailscale unreadable is a problem, not a pass",
      mcp_server.tailscale_problem(None, 8756, 8795) is not None
      and mcp_server.tailscale_problem({}, 8756, 8795) is None)

# the connector's own Tailscale node: its setup is checked as well as the machine's
real = mcp_server.serve_statuses
to_app = {"AllowFunnel": {"mcp.ts.net:443": True},
          "Web": {"mcp.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8756"}}}}}
mcp_server.serve_statuses = lambda: [{}, to_app]
why, retry = mcp_server.tailscale_problems(8756, 8795)
check("the second node funnelling the app is refused, not retried", bool(why) and not retry)
mcp_server.serve_statuses = lambda: [{}, None]
why, retry = mcp_server.tailscale_problems(8756, 8795)
check("the second node unreadable: retried later", bool(why) and retry)
mcp_server.serve_statuses = lambda: [{}, {"AllowFunnel": {"mcp.ts.net:443": True}, "Web": {
    "mcp.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8795"}}}}}]
check("the second node with only the connector on Funnel: fine",
      mcp_server.tailscale_problems(8756, 8795) == (None, False))
mcp_server.serve_statuses = real
sock = tmp / "ts.sock"
os.environ["AUTORUNDOWN_MCP_TS_SOCKET"] = str(sock)
check("no socket file: no second node", mcp_server.ts_socket() is None)
sock.write_text("")
check("its socket there: the second node is used", mcp_server.ts_socket() == str(sock))
del os.environ["AUTORUNDOWN_MCP_TS_SOCKET"]
sock.unlink()

# --- the token file ---------------------------------------------------------------
r = run("--new-token")
tok = (tmp / "mcp_token").read_text(encoding="utf-8").strip()
info = (tmp / "mcp_connector.txt").read_text(encoding="utf-8")
check("--new-token writes a long token", r.returncode == 0 and len(tok) >= 40)
check("the token is not printed", tok not in r.stdout + r.stderr)
r8 = run("--new-token", "--public-port", "8443")
check("--public-port 8443 is in the URL", f"https://{HOST}:8443/mcp/" in
      (tmp / "mcp_connector.txt").read_text(encoding="utf-8"))
r = run("--new-token")
tok = (tmp / "mcp_token").read_text(encoding="utf-8").strip()
info = (tmp / "mcp_connector.txt").read_text(encoding="utf-8")
check("settings name the header and the secret URL",
      f"https://{HOST}/mcp\n" in info and f"Bearer {tok}" in info
      and f"https://{HOST}/mcp/{tok}" in info)

# --- the connector ----------------------------------------------------------------
PORT = free_port()
p = subprocess.Popen([sys.executable, SCRIPT, "--http", "--port", str(PORT)], env=env,
                     stderr=subprocess.DEVNULL)
for _ in range(50):
    try:
        socket.create_connection(("127.0.0.1", PORT), 0.2).close()
        break
    except OSError:
        time.sleep(0.2)


def post(path, headers):
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}",
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
        headers={"content-type": "application/json",
                 "accept": "application/json, text/event-stream", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req) as x:
            return x.status
    except urllib.error.HTTPError as e:
        return e.code


def get(path, headers):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
                                 headers={"accept": "text/event-stream", **headers})
    try:
        with urllib.request.urlopen(req, timeout=10) as x:
            return x.status
    except urllib.error.HTTPError as e:
        return e.code


AUTH = {"authorization": "Bearer " + tok, "host": HOST}
check("no token -> 401", post("/mcp", {"host": HOST}) == 401)
check("wrong token -> 401", post("/mcp", {"authorization": "Bearer nope", "host": HOST}) == 401)
check("token in a query string doesn't count", post("/mcp?token=" + tok, {"host": HOST}) == 401)
check("wrong secret path -> 404", post("/mcp/" + "x" * 43, {"host": HOST}) == 404)
check("other path -> 404", post("/", AUTH) == 404 and post("/.well-known/x", AUTH) == 404)
check("header token, foreign Host -> 421",
      post("/mcp", {"authorization": "Bearer " + tok, "host": "evil.com"}) == 421)
check("secret path, foreign Host -> 421", post("/mcp/" + tok, {"host": "evil.com"}) == 421)
check("header token -> 200", post("/mcp", AUTH) == 200)
check("GET with the token -> 405 (no endless stream)", get("/mcp", AUTH) == 405)
check("GET without the token -> 401", get("/mcp", {"host": HOST}) == 401)
check("secret path -> 200", post("/mcp/" + tok, {"host": HOST}) == 200)
check("Funnel port 8443 in the Host -> 200", post("/mcp/" + tok, {"host": HOST + ":8443"}) == 200)
check("another port in the Host -> 421", post("/mcp/" + tok, {"host": HOST + ":8444"}) == 421)


async def session(url, headers):
    from mcp.client.streamable_http import streamable_http_client
    from mcp import ClientSession
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx
    async with httpx.AsyncClient(headers=headers) as hc:
        async with streamable_http_client(url, http_client=hc) as t:
            async with ClientSession(t[0], t[1]) as s:
                await s.initialize()
                tools = await s.list_tools()
                r = await s.call_tool("find_vehicle", {"query": "190"})
                return len(tools.tools), r.content[0].text


try:
    n, text = asyncio.run(session(f"http://127.0.0.1:{PORT}/mcp", AUTH))
    check("header: every tool, find_vehicle works", n == len(mcp_server.TITLES) and "car-1" in text)
    n, text = asyncio.run(session(f"http://127.0.0.1:{PORT}/mcp/{tok}", {"host": HOST}))
    check("secret path: every tool, find_vehicle works", n == len(mcp_server.TITLES) and "car-1" in text)
    # a new token takes over in the running connector (AUTORUNDOWN_MCP_WATCH_S=1)
    run("--new-token")
    new = (tmp / "mcp_token").read_text(encoding="utf-8").strip()
    for _ in range(30):
        if post("/mcp/" + tok, {"host": HOST}) == 404:
            break
        time.sleep(0.5)
    check("a new token voids the old one without a restart",
          post("/mcp/" + tok, {"host": HOST}) == 404
          and post("/mcp/" + new, {"host": HOST}) == 200)
    check("the connector is still running after its checks", p.poll() is None)
finally:
    p.terminate()
    p.wait(10)
    fake.shutdown()

sys.exit(1 if fails else 0)

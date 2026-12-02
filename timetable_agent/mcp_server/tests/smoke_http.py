"""Start the HTTP server, call it like a remote client, then stop it.
    python tests/smoke_http.py
"""
import os, subprocess, sys, time, urllib.error, urllib.request
import anyio
from mcp import Client

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def start(port, **env):
    p = subprocess.Popen([sys.executable, "-m", "saptagiri_mcp.server", "--http"], cwd=ROOT,
                         env={**os.environ, "PORT": str(port), **env},
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/mcp", timeout=1)
        except urllib.error.HTTPError:
            return p
        except Exception:
            time.sleep(0.2)
        else:
            return p
    p.kill()
    raise SystemExit("server did not start")


async def ask(url):
    async with Client(url) as c:
        print("tools:", [t.name for t in (await c.list_tools()).tools])
        r = await c.call_tool("get_my_timetable", {"day": "Tuesday"})
        print("error:", r.is_error, r.content[0].text[:700])


p = start(8766, AUTH_MODE="dev", DEV_USER_EMAIL="student.cse@example.edu")
try:
    anyio.run(ask, "http://127.0.0.1:8766/mcp")
finally:
    p.kill()

p = start(8767, AUTH_MODE="google", GOOGLE_CLIENT_ID="test-client", PUBLIC_URL="http://127.0.0.1:8767/mcp")
try:
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8767/mcp", data=b"{}", method="POST"), timeout=5)
    print("FAIL: unauthenticated request accepted")
except urllib.error.HTTPError as e:
    print("google mode without token ->", e.code)
finally:
    p.kill()

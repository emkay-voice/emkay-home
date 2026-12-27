"""The walk through a house in the cloud (tools/cloud_check.sh runs it, beside the house)."""
import json
import ssl
import sys
import time
import urllib.error
import urllib.request

ip, key = sys.argv[1:3]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None


def ask(path, body=None, ctx=None, base=None):
    req = urllib.request.Request((base or f"https://{ip}") + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), NoRedirect)
    try:
        with web.open(req, timeout=20) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


# Pebble makes a new root each time, and says which on its own port
anyone = ssl.create_default_context()
anyone.check_hostname, anyone.verify_mode = False, ssl.CERT_NONE
root = ask("/roots/0", ctx=anyone, base="https://127.0.0.1:15000")[2].decode()
ctx = ssl.create_default_context(cadata=root)       # a browser: this root and no other

for i in range(60):
    try:
        status, _, answer = ask("/api/info", ctx=ctx)
        break
    except (OSError, ssl.SSLError) as e:
        last = e
        time.sleep(1)
else:
    raise SystemExit(f"no certificate a browser trusts: {last}")
info = json.loads(answer)
assert status == 200 and info["needs_key"] and info["password_min"] == 10 and info["ca"] is None, info
print(f"• a certificate for the address itself, after {i} s")

# (this client names the address; a browser doesn't)
import socket  # noqa: E402
quiet = ssl.create_default_context(cadata=root)
quiet.check_hostname = False
with quiet.wrap_socket(socket.create_connection((ip, 443))) as s:
    names = dict(s.getpeercert()["subjectAltName"])
    left = ssl.cert_time_to_seconds(s.getpeercert()["notAfter"]) - time.time()
assert names == {"IP Address": ip} and left < 7 * 86400, (names, left)
print(f"• also for a browser that doesn't say which address; good for {left / 86400:.1f} days")

status, headers, _ = ask("/", base=f"http://{ip}")
assert status == 308 and headers["Location"] == f"https://{ip}/", (status, headers["Location"])
assert ask("/ca.crt", base=f"http://{ip}")[0] == 308
print("• nothing over plain http")

first = {"password": "a long password", "lang": "en-us"}
assert ask("/api/setup", first, ctx)[0] == 403
assert ask("/api/setup", {**first, "key": "guess"}, ctx)[0] == 403
assert ask("/api/setup", {**first, "key": key}, ctx)[0] == 200
assert ask("/api/setup", {**first, "key": key}, ctx)[0] == 409
print("• the first start: only with the key, and once")

codes = [ask("/api/login", {"password": "no"}, ctx)[0] for _ in range(6)]
assert codes == [403] * 3 + [429] * 3, codes       # two went on the key
assert ask("/api/join", {"name": "me"}, ctx)[0] == 403
print("• guessing stops, and nobody asks to join")

status, headers, _ = ask("/", ctx=ctx, base=f"https://{ip}:8500")
assert status == 302 and "next=panel" in headers["Location"], (status, headers["Location"])
print("• the control panel sends a stranger to sign in")

for port in (5678, 8099, 8181, 8395, 8599):
    try:
        socket.create_connection((ip, port), 2).close()
        raise SystemExit(f"port {port} is open to the internet")
    except OSError:
        pass
print("• nothing else is open")

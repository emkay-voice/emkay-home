#!/usr/bin/env python3
"""Pack a running house, forget something in it, and unpack it again (emkay_home/move.py; e2e.yml).

    python3 tools/move_check.py <address> pairing.json <the house's password>
"""
import base64
import http.cookiejar
import json
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

host, pairing, password = sys.argv[1:4]
FILE = "a password for the file"
NOTE = "/home/ovos/.local/share/mycroft/filesystem/skills/moved.test/note.txt"
LEARNED = "/home/ovos/.local/share/ovos-teacher-core/learners.json"
web = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=json.load(open(pairing))["ca"])),
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def ask(path, body=None, headers=None):
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"https://{host}{path}", data=data, headers=headers or {"Content-Type": "application/json"})
    with web.open(req, timeout=60) as r:
        return r.read()


def core(*args):
    return subprocess.run(["sudo", "docker", "exec", "ovos_core", *args], capture_output=True, text=True)


ask("/api/login", {"password": password})
core("sh", "-c", f"mkdir -p $(dirname {NOTE}) && echo remembered > {NOTE}")
learned = core("cat", LEARNED).stdout
if "learners" not in learned:
    learned = '{"current": "emma", "learners": {"emma": {"name": "Emma", "grade": "g3", "teachers": {}}}}'
    core("sh", "-c", f"mkdir -p $(dirname {LEARNED}) && echo '{learned}' > {LEARNED}")
sealed = ask("/api/move/out", {"password": FILE})
print(f"• packed: {len(sealed) / 1e6:.1f} MB")
assert sealed.startswith(b"EMKAYHOME1") and b"remembered" not in sealed
core("rm", NOTE, LEARNED)


def unpack(word):
    return ask("/api/move/in", sealed, {"X-Password": base64.b64encode(word.encode()).decode(), "Content-Type": "application/octet-stream"})


try:
    unpack("not the password")
    raise SystemExit("a wrong password opened it")
except urllib.error.HTTPError as e:
    assert e.code == 409 and json.loads(e.read())["why"] == "password"
unpack(FILE)
print("• unpacking")
t = time.time()
while time.time() - t < 600:
    time.sleep(3)
    try:
        info = json.loads(ask("/api/info"))
    except OSError:
        continue
    if not info["logged_in"]:       # it has started again: nobody is signed in
        break
else:
    raise SystemExit("the house never started again")
print(f"• the house is back after {time.time() - t:.0f} s")
assert core("cat", NOTE).stdout.strip() == "remembered", "what a skill remembered didn't come along"
assert core("cat", LEARNED).stdout.strip() == learned.strip(), "what the children have learned didn't come along"
ask("/api/login", {"password": password})
assert not json.loads(ask("/api/move/out"))["busy"]
print("• the same password, and what was forgotten is there again")

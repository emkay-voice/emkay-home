#!/usr/bin/env python3
"""Does the house know its people? Emma is put on the list, says "det er Emma nu" at a paired Emkay, and is
greeted; then the Emkay is hers, and she is taken off again (emkay_home/people.py). For the end-to-end test,
in a house that speaks Danish.

    python3 tools/people_check.py <address> pairing.json <the house's password>
"""
import http.cookiejar
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ip, pairing, password = sys.argv[1:4]
CA = json.loads(Path(pairing).read_text())["ca"]
opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=CA)),
                                     urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def api(path, body=None):
    r = urllib.request.Request(f"https://{ip}{path}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(opener.open(r, timeout=60).read())


def do(**body):
    assert api("/api/people", body)["ok"], body


def ask(what):
    said = subprocess.run(["node", str(Path(__file__).with_name("ask.mjs")), pairing, what, "60"], capture_output=True, text=True,
                          env={**os.environ, "NODE_EXTRA_CA_CERTS": CA})
    print(said.stdout, said.stderr)
    return said.stdout


api("/api/login", {"password": password})
for _ in range(24):
    now = api("/api/people")
    if now["running"]:
        break
    time.sleep(5)
assert now["running"], "the people plugin doesn't answer in the house"
do(do="put", name="Emma", picture="cat")
emma = next(p["id"] for p in api("/api/people")["people"] if p["name"] == "Emma")
assert "Emma" in ask("det er Emma nu").split("speak:")[-1], "nobody said hello to Emma"
assert "speak:" in ask("hvad er klokken"), "the house answers no more, with somebody on the list"
do(do="pictures", person=emma, pictures=["cat", "boat", "moon"])
assert api("/api/people")["people"][0]["pictures"] is True, "Emma's three pictures aren't kept"
now = api("/api/people")
do(do="give", emkay=now["emkays"][0]["id"], person=emma)
assert api("/api/people")["emkays"][0]["whose"] == emma
do(do="remove", person=emma, learned=True)       # the teachers answer, though they know no Emma
now = api("/api/people")
assert not now["people"] and not now["emkays"][0]["whose"], now
print("the house knows its people")

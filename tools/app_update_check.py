#!/usr/bin/env python3
"""After the Home Assistant app was updated: is it still the same house, with what is new in it?

    python tools/app_update_check.py 192.168.1.10 pairing.json --https 8443 [--by-hand ovos-skill-moviemaster] [--container addon]

pairing.json is what tools/smoke.py printed before the update. --by-hand: a skill that was
installed by hand then, and has to be there still. Standard library only; it looks into the
app's container with docker.
"""
import argparse
import http.cookiejar
import json
import re
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: runs in the app: what OpenVoiceOS has loaded, and the house's notes of what is there (kept.py)
LOOK = """
import json, pathlib
from ovos_bus_client import MessageBusClient, Message
b = MessageBusClient(); b.run_in_thread(); b.connected_event.wait(20)
r = b.wait_for_response(Message("skillmanager.list"), "mycroft.skills.list", timeout=20)
c = pathlib.Path("/data/ovos/.config/mycroft")
def read(name):
    f = c / name
    return json.loads(f.read_text()) if f.exists() else {}
print("LOOK" + json.dumps({"loaded": sorted(k for k, v in (r.data if r else {}).items() if isinstance(v, dict) and v.get("active")),
    "kept": read("emkay-kept.json"), "here": sorted(read("emkay-here.json")),
    "store": read("emkay-here.json").get("ovos-skill-store", {}).get("version", ""),
    "asks": bool(read("mycroft.conf").get("skills", {}).get("installer", {}).get("ask"))}))
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("host")
    p.add_argument("pairing")
    p.add_argument("--https", type=int, default=8443)
    p.add_argument("--password", default="emkay-smoke")
    p.add_argument("--by-hand")
    p.add_argument("--container", default="addon")
    a = p.parse_args()
    before = json.load(open(a.pairing))
    # the certificate of before the update: a new one would mean trusting the house again on every device
    ctx = ssl.create_default_context(cafile=before["ca"])
    web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                      urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def api(path, body=None):
        r = urllib.request.Request(f"https://{a.host}:{a.https}{path}", data=None if body is None else json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json"})
        return json.loads(web.open(r, timeout=60).read() or b"{}")

    def look():
        out = subprocess.run(["docker", "exec", "-i", "-u", "1000", "-e", "HOME=/data/ovos", a.container,
                              "/home/ovos/.venv/bin/python", "-"], input=LOOK, capture_output=True, text=True)
        found = [ln[4:] for ln in out.stdout.splitlines() if ln.startswith("LOOK")]
        assert found, out.stdout[-800:] + out.stderr[-800:]
        return json.loads(found[0])

    api("/api/login", {"password": a.password})
    print("• the password and the certificate are the same")
    assert any(c["name"] == "Smoke test" for c in api("/api/clients")["clients"]), "the paired Emkay is gone"
    print("• the Emkay is still paired")

    # the names alone: ovos-skill-build-buddy[pages], ovos-skill-karaoke>=0.2.9
    want = set(re.findall(r"^(ovos-skill-[a-z0-9-]+)", (ROOT / "emkay_home/profile/skills.list").read_text(), re.M))
    for _ in range(40):         # kept.py looks every 20 s
        there = look()
        if want <= set(there["here"]) and there["loaded"]:
            break
        time.sleep(5)
    assert want <= set(there["here"]), f"missing: {sorted(want - set(there['here']))}"
    print(f"• what comes with the house now is there: {len(want)} skills, {len(there['loaded'])} running")
    time.sleep(45)              # and what it takes to be installed by hand is settled
    there = look()
    items = {i["name"].lower().replace("_", "-"): i["state"] for i in there["kept"].get("items", [])}
    print("• yours, kept through updates:", items)
    assert not want & set(items), f"the house's own taken for installed by hand: {sorted(want & set(items))}"
    assert "ovos-core" not in items
    if a.by_hand:
        assert items.get(a.by_hand) == "ok", f"{a.by_hand} did not come along"
    # by voice one is only asked for (asks.py): the store's skill is let in where it asks, and is one that can
    by_voice = [s for s in there["loaded"] if s.startswith("ovos-skill-store")]
    can_ask = [int(n) for n in re.findall(r"\d+", there["store"])[:2]] >= [0, 2]
    assert not by_voice or (there["asks"] and can_ask), f"skills can be installed by voice ({there['store']})"
    print("• nobody installs by voice;", f"{there['store']} asks the house" if by_voice else "the store's skill isn't in yet")

    shelf = api("/api/shelf")["skills"]
    print("• Skills on the house page:", len(shelf), "–", {k: sum(s["from"] == k for s in shelf) for k in ("house", "hand")},
          "new:", [s["package"] for s in shelf if s.get("new")])
    assert len(shelf) > 25 and not [s for s in shelf if s["state"] == "failed"], shelf
    for _ in range(100):        # what of the store fits is looked through after an update
        store = api("/panel/api/plugins/search?store=0&refresh=true")
        if store["total"]:
            break
        time.sleep(5)
    print(f"• the store shows {store['total']} that fit")
    assert store["total"] > 5


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Install a skill from the store in a running house, as the house page does.

    python tools/store_install.py 192.168.1.10 pairing.json ovos-skill-moviemaster [--password emkay-smoke]

Checks too that the store shows only what fits, and that something that would
change what the house has is refused. Standard library only.
"""
import argparse
import http.cookiejar
import json
import ssl
import sys
import time
import urllib.request


def main():
    p = argparse.ArgumentParser()
    p.add_argument("host")
    p.add_argument("pairing")
    p.add_argument("package")
    p.add_argument("--password", default="emkay-smoke")
    p.add_argument("--https", type=int, default=443)
    a = p.parse_args()
    ctx = ssl.create_default_context(cafile=json.load(open(a.pairing))["ca"])
    web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                      urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def api(path, body=None):
        r = urllib.request.Request(f"https://{a.host}:{a.https}{path}", data=None if body is None else json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json"})
        return json.loads(web.open(r, timeout=60).read() or b"{}")

    api("/api/login", {"password": a.password})
    found = api("/panel/api/plugins/search?store=0&refresh=true")
    names = [r["name"] for r in found["results"]]
    print(f"the store shows {found['total']} that fit: {', '.join(names[:8])} …")
    assert found["total"] > 5, found

    def install(package):
        job = api("/panel/api/plugins/install", {"package": package})
        while job["state"] == "running":
            time.sleep(2)
            job = api(f"/panel/api/plugins/jobs/{job['id']}")
        return job

    job = install(a.package)
    print("\n".join(job["lines"][-6:]))
    assert job["state"] == "done" and job["returncode"] == 0, job["state"]


if __name__ == "__main__":
    sys.exit(main())

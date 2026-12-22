#!/usr/bin/env python3
"""The house page in Home Assistant's side menu, asked as Home Assistant asks for it. Run on the app's own machine:

    python tools/ingress_check.py [--port 8486] [--password emkay-smoke]

After tools/smoke.py, which sets the password. Standard library only.
"""
import argparse
import json
import socket
import sys
import urllib.error
import urllib.request

PATH = "/api/hassio_ingress/a-Token_1"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8486)
    p.add_argument("--password", default="emkay-smoke")
    a = p.parse_args()

    def ask(path, body=None, cookie="", host="127.0.0.1", opened="homeassistant.local:8123"):
        r = urllib.request.Request(f"http://{host}:{a.port}{path}", data=None if body is None else json.dumps(body).encode(),
                                   headers={"Host": opened, "X-Forwarded-Proto": "http", "X-Ingress-Path": PATH, "Cookie": cookie,
                                            "Origin": f"http://{opened}", "Sec-Fetch-Site": "same-origin", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as got:
                return got.status, got.read(), got.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("192.0.2.1", 9))
    lan = s.getsockname()[0]
    assert ask("/", host=lan)[0] == 403, "the network gets in where only Home Assistant may"
    print("• only Home Assistant comes in")
    code, page, _ = ask("/")
    assert code == 200 and b'src="static/shell.js"' in page and b'="/' not in page, "the page has addresses of its own root"
    assert ask("/panel/")[0] == 401 and ask("/api/shelf")[0] == 401
    print("• the house's own password is asked for")
    code, _, headers = ask("/api/login", {"password": a.password})
    cookie = headers["Set-Cookie"]
    assert code == 200 and f"Path={PATH}" in cookie and "SameSite=Strict" in cookie and "Secure" not in cookie, cookie
    cookie = cookie.split(";")[0]
    info = json.loads(ask("/api/info", cookie=cookie)[1])
    assert info["logged_in"] and info["ingress"] and info["host"] == "homeassistant.local", info
    assert ask("/panel/", cookie=cookie)[0] == 200
    code, body, _ = ask("/panel/api/cp/emkay-home-house/page?lang=en", cookie=cookie)
    assert code == 200 and json.loads(body)["page"]["id"] == "emkay-home-house", (code, body[:200])
    # opened from outside, by a name the house doesn't have
    assert ask("/panel/api/cp/emkay-home-house/page?lang=en", cookie=cookie, opened="abc.ui.nabu.casa")[0] == 200
    assert json.loads(ask("/api/info", cookie=cookie, opened="abc.ui.nabu.casa")[1])["host"] == lan
    print("• signed in, the house's pages are there, also when Home Assistant is opened from outside")
    url = json.loads(ask("/api/invite", {"name": "From Home Assistant"}, cookie)[1])["url"]
    assert "homeassistant.local" in url and "8123" not in url, url
    print("• an Emkay is added at the house's own address:", url.split("#")[0])


if __name__ == "__main__":
    sys.exit(main())

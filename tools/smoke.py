#!/usr/bin/env python3
"""Walk through Emkay Home the way a person would, against a running house:
the welcome page, the certificate, first start, "Add an Emkay", pairing,
the list – and print the pairing link Emkay would open.

    python tools/smoke.py 192.168.1.10                 # ports 80/443
    python tools/smoke.py 192.168.1.10 --http 8080 --https 8443 --password secret1
    python tools/smoke.py 192.168.1.10 --panel 8500    # and the control panel

A house that is already set up needs its --password. Standard library only.
"""
import argparse
import base64
import http.cookiejar
import json
import re
import ssl
import sys
import tempfile
import time
import urllib.parse
import urllib.request


def main():
    p = argparse.ArgumentParser()
    p.add_argument("host")
    p.add_argument("--http", type=int, default=80)
    p.add_argument("--https", type=int, default=443)
    p.add_argument("--password", default="emkay-smoke")
    p.add_argument("--lang", default="en-us")
    p.add_argument("--panel", type=int, help="also the control panel, on this port")
    a = p.parse_args()
    http_base = f"http://{a.host}:{a.http}"
    https_base = f"https://{a.host}:{a.https}"

    def step(msg):
        print(f"• {msg}", file=sys.stderr)

    step("welcome page over http")
    page = urllib.request.urlopen(http_base + "/", timeout=10).read().decode()
    assert "welcome.js" in page, "no welcome page on http"

    step("the house's certificate")
    pem = urllib.request.urlopen(http_base + "/ca.crt", timeout=10).read()
    assert pem.startswith(b"-----BEGIN CERTIFICATE-----"), "no certificate at /ca.crt"
    with tempfile.NamedTemporaryFile("wb", suffix=".crt", delete=False) as f:
        f.write(pem)
    ctx = ssl.create_default_context(cafile=f.name)

    jar = http.cookiejar.CookieJar()
    web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                      urllib.request.HTTPCookieProcessor(jar))

    def api(path, body=None):
        req = urllib.request.Request(https_base + path, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with web.open(req, timeout=15) as r:
            return json.loads(r.read() or b"{}")

    step("https with the house's certificate")
    info = api("/api/info")
    assert info["ca"], "the page doesn't know the certificate"
    step(f"  fingerprint {info['ca']['sha256'][:23]}…")

    if not info["setup_done"]:
        step(f"first start ({a.lang})")
        api("/api/setup", {"lang": a.lang, "password": a.password})
    else:
        step("log in")
        api("/api/login", {"password": a.password})

    step("add an Emkay")
    inv = api("/api/invite", {"name": "Smoke test"})
    assert inv["qr"].lstrip().startswith("<svg"), "no QR code"
    code = urllib.parse.urlparse(inv["url"]).fragment.split("=", 1)[1]
    step(f"  QR code says {inv['url'].split('#')[0]}#t=…")

    step("pair (what the phone does)")
    phone = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
    req = urllib.request.Request(https_base + "/api/redeem", data=json.dumps({"code": code}).encode(),
                                 headers={"Content-Type": "application/json"})
    url = json.loads(phone.open(req, timeout=15).read())["url"]
    link = json.loads(base64.b64decode(urllib.parse.unquote(url.split("#hivemind=", 1)[1])))
    assert link["path"] == "/hivemind" and link["ssl"] and link["key"] and link["password"]
    step(f"  Emkay opens {url.split('#')[0]} – host {link['host']}:{link['port']}{link['path']}")

    step("the code is used up")
    try:
        phone.open(req, timeout=15)
        raise AssertionError("a used code worked again")
    except urllib.error.HTTPError as e:
        assert e.code == 410, e.code
    assert api(f"/api/invite?code={code}")["paired"]

    step("the list")
    clients = api("/api/clients")["clients"]
    me = [c for c in clients if c["name"] == "Smoke test"]
    assert me, "the new Emkay is not in the list"

    if a.panel:
        panel_base = f"https://{a.host}:{a.panel}"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kw):
                return None

        step("control panel: a stranger is sent to sign in")
        stranger = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), NoRedirect)
        try:
            stranger.open(panel_base + "/", timeout=15)
            raise AssertionError("the panel opened without signing in")
        except urllib.error.HTTPError as e:
            assert e.code in (302, 303, 307), e.code
            assert "next=panel" in e.headers.get("Location", ""), e.headers.get("Location")

        step("control panel: signed in, it opens")
        # the panel may still be starting (Caddy answers 502 until it is up)
        for _ in range(60):
            try:
                with web.open(panel_base + "/api/status", timeout=30) as r:
                    assert r.status == 200, r.status
                    json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                if e.code != 502:
                    raise
                time.sleep(2)
        else:
            raise AssertionError("the control panel never came up")
        # the stock panel, branded from panel/system.conf (webui.branding)
        step("control panel: in Emkay's colours, with its name")
        with web.open(panel_base + "/static/branding.css", timeout=30) as r:
            assert b"#22a7f0" in r.read(), "the panel is not in Emkay's colours"
        with web.open(panel_base + "/api/pages", timeout=30) as r:
            brand = json.loads(r.read()).get("branding", {})
            assert brand.get("name") == "Emkay Home", f"the panel is called {brand.get('name')!r}"
            assert not brand.get("warnings"), brand["warnings"]

        # the house page is ovos-gui-web's settings shell, drawing the house's pages (emkay-home#92)
        step("the house page: the settings shell, and ovos-gui-web from the house")
        with web.open(https_base + "/", timeout=15) as r:
            assert b"shell.js" in r.read(), "the house page is not the settings shell"
        with web.open(https_base + "/static/gui-web/ovos-gui-web.js", timeout=15) as r:
            assert b"mountPages" in r.read(), "ovos-gui-web is not in the house, or too old"

        step("the panel's API on the house's address: a stranger is sent to sign in")
        try:
            stranger.open(https_base + "/panel/", timeout=15)
            raise AssertionError("/panel/ opened without signing in")
        except urllib.error.HTTPError as e:
            assert e.code in (302, 303, 307), e.code
        with stranger.open(https_base + "/panel/static/branding.json", timeout=15) as r:
            assert json.loads(r.read()).get("name") == "Emkay Home", "the branding is not public at /panel/"

        step("the panel's API on the house's address: signed in, the house's pages")
        # the menu every page of the panel carries (#ovos-nav), as ovos-gui-web reads it
        with web.open(https_base + "/panel/", timeout=30) as r:
            m = re.search(r'<script[^>]*id="ovos-nav"[^>]*>([\s\S]*?)</script>', r.read().decode())
        assert m, "the panel's menu is not at /panel/"
        nav = json.loads(m.group(1))
        ids = {p["id"] for p in nav.get("pages", [])}
        want = {"emkay-home", "emkay-home-house", "emkay-home-skills", "emkay-home-guardian", "emkay-home-speech",
                "emkay-home-assistant", "emkay-home-ha", "emkay-home-lang", "emkay-home-cert", "emkay-home-emkay",
                "emkay-home-about"}
        assert want <= ids, f"the house's pages missing: {sorted(want - ids)}"
        assert "emkay-home" in (nav.get("pinned") or []), "the house's pages are not pinned"

        # a satellite's ⚙ draws the house's pages, signed with its pairing key (emkay-home#93)
        step("a paired Emkay: the house says where its panel's API is")
        keyed = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), NoRedirect)

        def as_emkay(path, key=link["key"], method="GET", headers=None):
            req = urllib.request.Request(https_base + path, method=method,
                                         headers={"Authorization": f"Bearer {key}", **(headers or {})})
            return keyed.open(req, timeout=30)

        with as_emkay("/api/house-info") as r:
            assert json.loads(r.read()).get("panel_api", "").endswith("/panel/"), "no panel_api in /api/house-info"

        step("a paired Emkay: its key opens the house's pages, from app.emkay.ai too")
        with as_emkay("/panel/api/cp/emkay-home-house/page?lang=en", headers={"Origin": "https://app.emkay.ai"}) as r:
            assert json.loads(r.read())["page"]["id"] == "emkay-home-house"
            assert r.headers.get("Access-Control-Allow-Origin") == "https://app.emkay.ai", "no CORS for app.emkay.ai"
        with as_emkay("/panel/static/i18n/en.json") as r:
            assert json.loads(r.read()), "the panel's words don't come with the key"
        pre = urllib.request.Request(https_base + "/panel/api/cp/emkay-home-house/page", method="OPTIONS", headers={
            "Origin": "https://app.emkay.ai", "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization"})
        with keyed.open(pre, timeout=15) as r:
            assert r.status == 204 and "Authorization" in r.headers.get("Access-Control-Allow-Headers", ""), "no preflight"

        step("a key that isn't the house's is refused")
        try:
            as_emkay("/panel/api/cp/emkay-home-house/page", key="not-the-house-s")
            raise AssertionError("a wrong key opened the house's pages")
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code

        step("a paired Emkay: its key installs nothing")
        for path in ("/panel/api/plugins/install", "/panel/api/cp/skills/act", "/panel/api/cp/emkay-home-skills/upload"):
            try:
                as_emkay(path, method="POST")
            except urllib.error.HTTPError as e:
                assert e.code == 403 and b"password" in e.read(), f"{path}: {e.code}"
            else:
                raise AssertionError(f"an Emkay's key got through to {path}")

        step("the store's frame is let in, and asks the house with a sign-in only")
        with web.open(https_base + "/", timeout=15) as r:
            assert "frame-src" in r.headers["Content-Security-Policy"] and "https://store.emkay.ai" in r.headers["Content-Security-Policy"]
        assert "fits" in api("/api/store/house")
        try:
            as_emkay("/api/store/house")
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code
        else:
            raise AssertionError("the store's list came with an Emkay's key")

        step("an Emkay asks for a skill with its key, and can't say yes with it")
        with as_emkay("/api/skill-ask?package=ovos-skill-molbo") as r:
            assert "installed" in json.loads(r.read())
        assert api("/api/skill-asks") == {"asks": []}
        try:
            as_emkay("/api/skill-asks")
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code
        else:
            raise AssertionError("an Emkay's key can answer what is asked for")

        # Emkay Terminal for the house (emkay-home#111): the house's sign-in only, and off until Emkay Dev is on
        step("Emkay Terminal: its page and xterm.js, and off by default")
        with web.open(https_base + "/terminal", timeout=15) as r:
            assert b"terminal.js" in r.read(), "no page for the terminal"
        with web.open(https_base + "/static/xterm/xterm.mjs", timeout=15) as r:
            assert r.status == 200
        assert api("/api/terminal") == {"on": False}, "Emkay Dev is on by itself"

        def refused(path, code, **kw):
            try:
                as_emkay(path, **kw) if kw else web.open(https_base + path, timeout=15)
            except urllib.error.HTTPError as e:
                assert e.code == code, f"{path}: {e.code}, not {code}"
            else:
                raise AssertionError(f"{path} was not refused")
        refused("/api/terminal/ws", 403)                       # signed in, but Emkay Dev is off
        step("Emkay Terminal: not with an Emkay's pairing key")
        refused("/api/terminal", 401, key=link["key"])
        refused("/api/terminal/ws", 401, key=link["key"])

    print(json.dumps({"link": link, "ca": f.name, "client_id": me[-1]["id"]}))


if __name__ == "__main__":
    main()

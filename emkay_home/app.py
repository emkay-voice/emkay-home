"""The page: first start, "Add an Emkay", the paired Emkays, the language.

Only Caddy talks to it (it listens on localhost). Caddy says which way the
request came in (X-Forwarded-Proto): over plain http the house only shows
the welcome page – how to trust the house's certificate – and the
certificate itself; everything else is https.

Pairing: "Add an Emkay" makes a one-time code (10 minutes) and shows it as a
QR code, http://<house>/#t=<code>. The code is in the fragment, which the
browser never sends, so it doesn't cross the network in the clear. The
welcome page checks that the phone trusts the house (or helps it to), then
goes on to https://<house>/pair#t=<code>; that page trades the code for a
new hivemind-core client and opens Emkay with the pairing link
(#hivemind=…). Nobody sees a key or a password, and nothing is mailed.
"""
import asyncio
import base64
import ipaddress
import json
import re
import logging
import secrets
import time
from pathlib import Path

import tornado.iostream
import tornado.httpclient
import tornado.ioloop
import tornado.web
import tornado.websocket

from . import asks, assistant, defaults, deliver, emkays, guardian, ha, hive, home, house, kept, move, panel, panelpage, peers, people, settings, shelf, site, skills, speech, terminal, waking

LOG = logging.getLogger("emkay-home")
WEB = Path(__file__).parent / "web"
LOCALE = Path(__file__).parent / "locale"

SESSIONS = {}   # token -> expiry
INVITES = {}    # code -> {"name", "expires", "paired"}
JOINS = {}      # a device's secret id -> {"ref", "name", "model", "ip", "host", "expires", "state", "url"}
JOIN_SECONDS = 600
SESSION_SECONDS = 7 * 24 * 3600
WRONG = {}      # who guessed wrong (their address) -> {"n", "until"}


def _prune():
    now = time.time()
    for d, key in ((SESSIONS, None), (INVITES, "expires"), (JOINS, "expires"), (WRONG, "forget")):
        for k in [k for k, v in d.items() if (v if key is None else v[key]) < now]:
            del d[k]


def _who(handler):
    """Who asks, as Caddy saw them (it leaves out what they say themselves).
    An IPv6 home has a whole /64 to guess from, so that is one."""
    ip = handler.request.headers.get("X-Forwarded-For", handler.request.remote_ip or "").split(",")[-1].strip()
    try:
        ip = ipaddress.ip_address(ip)
        return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        return ip


def _wait_for_guess(who):
    """Seconds this one must wait before the next guess at the password or the key."""
    _prune()
    return max(0, round(WRONG.get(who, {}).get("until", 0) - time.time()))


def _guessed_wrong(who):
    """Five are free; then half a minute, a minute, two … up to an hour. Forgotten after a day."""
    now, n = time.time(), WRONG.get(who, {}).get("n", 0) + 1
    WRONG[who] = {"n": n, "until": now + (min(3600, 30 * 2 ** min(n - 5, 7)) if n >= 5 else 0), "forget": now + 86400}


class Base(tornado.web.RequestHandler):
    def set_default_headers(self):
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.set_header("Referrer-Policy", "no-referrer")

    @property
    def https(self):
        return self.request.headers.get("X-Forwarded-Proto", "http") == "https" or bool(self.ingress)

    @property
    def ingress(self):
        """In Home Assistant's side menu: "http" or "https", as Home Assistant itself is opened; "" otherwise.
        Only Caddy's site for it, which lets nobody but Home Assistant in, says so. It is as good as
        https here: it is the browser's own connection to Home Assistant."""
        return self.request.headers.get("X-Emkay-Ingress", "")

    @property
    def cookie(self):
        """The sign-in's cookie, and where it is sent: in Home Assistant only to the house's part of it."""
        if not self.ingress:
            return "emkay_home", "/"
        path = self.request.headers.get("X-Ingress-Path", "")
        return "emkay_home_ha", path if re.fullmatch(r"/api/hassio_ingress/[\w-]+", path) else "/"

    @property
    def host(self):
        """The house as the browser named it (without port); a loopback name
        is no use on a phone, so then the LAN address."""
        return house.reached_by(self.request.host_name)

    def body(self):
        try:
            return json.loads(self.request.body or b"{}")
        except ValueError:
            raise tornado.web.HTTPError(400)

    def get_current_user(self):
        _prune()
        tok = self.get_cookie(self.cookie[0])
        return tok if tok and tok in SESSIONS else None

    def login(self):
        tok = secrets.token_urlsafe(32)
        SESSIONS[tok] = time.time() + SESSION_SECONDS
        name, path = self.cookie
        self.set_cookie(name, tok, path=path, httponly=True, secure=self.ingress != "http", samesite="Strict",
                        expires_days=SESSION_SECONDS / 86400)

    def need_https(self):
        if not self.https:
            raise tornado.web.HTTPError(403, reason="https only")

    def need_login(self):
        self.need_https()
        if not self.current_user:
            raise tornado.web.HTTPError(401)

    def page(self, name, style="'self'", pictures="", frames=""):
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Content-Security-Policy",
                        f"default-src 'self'; img-src 'self' data: {pictures}; style-src {style}; "
                        # wss: named for the browsers whose 'self' is https only (the terminal)
                        f"connect-src 'self' https: wss://{self.request.host}; "
                        # the control panel's own pages, in a page of the house page's look
                        # (shell.js frameUrl): on its own port, on this address
                        f"frame-src 'self' https://{self.request.host_name}:{settings.PANEL_PORT} {frames}; "
                        # the house's own Emkay may show this page (signing in on the
                        # way to the control panel, inside Emkay) – nobody else
                        f"frame-ancestors 'self' https://{self.request.host_name}:*")
        self.write((WEB / name).read_bytes())


class Root(Base):
    """The house page: ovos-gui-web's settings shell with the house's pages
    (web/index.html, shell.js; emkay-home#92). Over http, the welcome page."""
    def get(self):
        # the Emkay store in a frame, and a skill's picture on its page (shell.js)
        self.page("index.html" if self.https else "welcome.html", pictures="https:", frames="https://store.emkay.ai")


class Pair(Base):
    def get(self):
        if not self.https:
            return self.redirect("/")   # the fragment (#t=…) stays in the browser
        self.page("pair.html")


class TerminalPage(Base):
    """Emkay Terminal for the house (web/terminal.js, #111). The page is only a
    window; the terminal behind it wants the sign-in and Emkay Dev (below)."""
    def get(self):
        if not self.https:
            return self.redirect("/")
        # xterm.js writes its colours in a <style> of its own
        self.page("terminal.html", style="'self' 'unsafe-inline'")


class TerminalState(Base):
    """For the terminal's page: is Emkay Dev on?"""
    def get(self):
        self.need_login()
        self.write({"on": terminal.on()})


class TerminalSocket(tornado.websocket.WebSocketHandler, Base):
    """A terminal in the house's OpenVoiceOS, for its page (terminal.py). Only
    for someone signed in to the house with its password – not with an Emkay's
    pairing key – while Emkay Dev is on, and only from the house's own page
    (tornado refuses another page's Origin). Signed out, or Emkay Dev off: it closes.

        page  -> {"open": {cols, rows, lang}} | {"data": keys} | {"size": [cols, rows]}
        house -> {"data": screen}; closed with 4001 (Emkay Dev is off), 4002
                 (signed out), 4003 (it could not be opened) or 1000 (exit)
    """
    shell = timer = None

    async def get(self, *args, **kwargs):
        self.need_login()
        if not terminal.on():
            raise tornado.web.HTTPError(403)
        await super().get(*args, **kwargs)

    def _may(self):
        if not self.get_current_user():
            self.close(4002)
        elif not terminal.on():
            self.close(4001)
        else:
            return True
        return False

    def _alive(self):
        if self._may():
            self.shell.alive()

    def _say(self, text):
        try:
            self.write_message({"data": text})
        except tornado.websocket.WebSocketClosedError:
            pass

    async def on_message(self, message):
        try:
            m = json.loads(message)
        except ValueError:
            return
        if not isinstance(m, dict) or not self._may():
            return
        if "open" in m and self.shell is None:
            o = m["open"] if isinstance(m["open"], dict) else {}
            lang = o.get("lang") if o.get("lang") in settings.LANGS else None
            self.shell = terminal.Shell(self._say, lambda: self.close(1000 if terminal.on() else 4001))
            if await self.shell.start(o.get("cols"), o.get("rows"), lang):
                self.close(4003 if terminal.on() else 4001)
                return
            if self.ws_connection is None:      # the page went while it opened
                self.shell.close()
                return
            self.timer = tornado.ioloop.PeriodicCallback(self._alive, 5000)
            self.timer.start()
        elif self.shell is not None and isinstance(m.get("data"), str):
            self.shell.input(m["data"])
        elif self.shell is not None and isinstance(m.get("size"), list) and len(m["size"]) == 2:
            self.shell.resize(*m["size"])

    def on_close(self):
        if self.timer:
            self.timer.stop()
        if self.shell:
            self.shell.close()


def locale_texts():
    """{lang: {key: text}} from locale/<lang>/<key>.dialog – the layout of an
    OVOS skill's dialogs, as in Emkay (tools/build_site.py there), so the
    same translation tooling reads both. The first line is the text."""
    out = {}
    for d in sorted(LOCALE.iterdir()):
        if d.is_dir():
            # the key lower case ("da-dk"), as the page looks a language up;
            # the folder is spelled da-DK (emkay-voice/design#5)
            out[d.name.lower()] = {f.name[:-len(".dialog")]: f.read_text(encoding="utf-8").splitlines()[0].strip()
                           for f in sorted(d.glob("*.dialog"))}
    return out


TEXTS_JSON = json.dumps(locale_texts(), ensure_ascii=False).encode()


class Texts(Base):
    def get(self):
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.write(TEXTS_JSON)


class PanelAuth(Base):
    """Caddy's forward_auth for the control panel (panel.py): signed in to
    Emkay Home – or an Emkay paired with the house, with its pairing key as a
    Bearer token (a satellite's ⚙ draws the house's pages, #93) – → 200 with
    the panel's token for Caddy to pass on; not → to the house page to sign
    in, and back. A key that isn't the house's is refused (401): a page
    asking with one can't sign in there."""
    def get(self):
        if self.https and panel.token() and (self.current_user or _satellite(self)):
            h = self.request.headers
            if not panel.may_ask(h.get("X-Forwarded-Method", ""), h.get("X-Forwarded-Uri", ""), bool(self.current_user)):
                words = locale_texts()
                lang = house.load_state().get("lang") or "en-us"
                self.set_status(403)
                return self.write({"detail": words.get(lang, words["en-us"])["panel.password_only"]})
            self.set_header("Authorization", f"Bearer {panel.token()}")
            if self.ingress:        # the address on the network: the panel knows every such, but not every name
                self.set_header("X-Emkay-Host", house.lan_ip())
            self.set_status(200)
            return
        if _bearer(self) or self.ingress:
            raise tornado.web.HTTPError(401)
        port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
        # where the browser was going on the panel, so it gets there after
        # signing in (a path only)
        uri = self.request.headers.get("X-Forwarded-Uri", "/")
        uri = uri if uri.startswith("/") and not uri.startswith("//") else "/"
        q = tornado.escape.url_escape(uri, plus=False)
        self.redirect(f"https://{self.request.host_name}{port}/?next=panel&uri={q}")


class Store(Base):
    """The Emkay store as this house's control panel shows it: only what can be
    installed here without changing anything the house has (kept.py). For the
    panel, on this machine; Caddy's requests say where they came from."""
    read = {"t": 0.0, "records": None}

    async def get(self):
        if self.request.headers.get("X-Forwarded-Proto"):
            raise tornado.web.HTTPError(404)
        checked = kept.fits(settings.OVOS_CONFIG)
        if not checked:
            raise tornado.web.HTTPError(503, reason="the store is being looked through")
        if self.read["records"] is None or time.time() - self.read["t"] > 6 * 3600:
            try:
                r = await tornado.httpclient.AsyncHTTPClient().fetch(kept.STORE, request_timeout=20, user_agent=kept.AGENT)
                self.read.update(t=time.time(), records=json.loads(r.body))
            except Exception as e:  # noqa: BLE001 - what was read before still does
                LOG.warning("the store could not be read: %s", e)
                if self.read["records"] is None:
                    raise tornado.web.HTTPError(502)
        self.set_header("Content-Type", "application/json; charset=utf-8")
        self.write(json.dumps(kept.shown(self.read["records"], checked), ensure_ascii=False))


class StoreHouse(Base):
    """For the store shown on the house page (shell.js): what is installed here
    and what fits. "fits" is null while the store is being looked through."""
    def get(self):
        self.need_login()
        checked = kept.fits(settings.OVOS_CONFIG)
        packages = checked.get("packages") or {}
        self.write({"installed": sorted({*(checked.get("installed") or []), *asks.just_installed()}),
                    "fits": sorted(n for n, p in packages.items() if p.get("fits")) if checked else None})


class Ping(Base):
    """The welcome page fetches this over https to see whether the phone
    trusts the house's certificate yet."""
    def get(self):
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_status(204)


class TlsAsk(Base):
    """Caddy's on-demand TLS asks here before it makes a certificate."""
    def get(self):
        ok = house.may_have_certificate(self.get_query_argument("domain", ""))
        self.set_status(200 if ok else 403)


class Info(Base):
    def get(self):
        st = house.load_state()
        pem = house.ca_pem()
        self.write({
            "setup_done": bool(st.get("password")),
            # in the cloud: the first start wants the house's key, and a longer password
            **({"needs_key": True} if settings.CLOUD and not st.get("password") else {}),
            "password_min": settings.PASSWORD_MIN,
            "logged_in": bool(self.current_user),
            "lang": st.get("lang"),
            # OpenVoiceOS has started, and knows what is asked (waking.py)
            "understands": waking.awake(),
            "langs": settings.LANGS,
            "http_port": settings.HTTP_PORT,
            "https_port": settings.HTTPS_PORT,
            "panel_port": settings.PANEL_PORT,
            # in Home Assistant's side menu: the house's own address is another one than the page's
            **({"ingress": True, "host": self.host} if self.ingress else {}),
            "ca": {"sha256": house.ca_fingerprint(pem)} if pem else None,
            # the time zone of the house's OVOS, None when it has none of its own
            **({"timezone": house.location_tz()} if self.current_user else {}),
        })


class Location(Base):
    """The house's time zone (and main city), from the browser on the house page."""
    def post(self):
        self.need_login()
        try:
            house.set_location(str(self.body().get("timezone", "")))
        except ValueError:
            raise tornado.web.HTTPError(400)
        self.write({"timezone": house.location_tz()})


class Guess(Base):
    """Where someone can guess: at the password, or at the key of a house in the cloud."""
    def may_guess(self):
        wait = _wait_for_guess(_who(self))
        if wait:
            self.set_header("Retry-After", str(wait))
            raise tornado.web.HTTPError(429)

    def wrong(self):
        _guessed_wrong(_who(self))
        raise tornado.web.HTTPError(403)


class Setup(Guess):
    """First start: the language and a password for the house page. In the
    cloud also the key the house was made with: there, the first to open the
    page may be anyone."""
    def post(self):
        self.need_https()
        st = house.load_state()
        if st.get("password"):
            raise tornado.web.HTTPError(409)
        b = self.body()
        if settings.CLOUD:
            self.may_guess()
            if not house.key_fits(b.get("key") or ""):
                self.wrong()
        pw, lang = str(b.get("password", "")), b.get("lang")
        if len(pw) < settings.PASSWORD_MIN or lang not in settings.LANGS:
            raise tornado.web.HTTPError(400)
        house.set_password(st, pw)
        st["lang"] = lang
        house.save_state(st)
        house.set_ovos_lang(lang)
        speech.lang_changed()
        self.login()
        self.write({"ok": True})


class Login(Guess):
    async def post(self):
        self.need_https()
        self.may_guess()
        await asyncio.sleep(0.5)   # a little friction for guessing
        self.may_guess()           # and not many at once
        if not house.check_password(house.load_state(), str(self.body().get("password", ""))):
            self.wrong()
        WRONG.pop(_who(self), None)
        self.login()
        self.write({"ok": True})


class Logout(Base):
    def post(self):
        name, path = self.cookie
        SESSIONS.pop(self.get_cookie(name) or "", None)
        self.clear_cookie(name, path=path)
        self.write({"ok": True})


class Lang(Base):
    def post(self):
        self.need_login()
        lang = self.body().get("lang")
        if lang not in settings.LANGS:
            raise tornado.web.HTTPError(400)
        st = house.load_state()
        st["lang"] = lang
        house.save_state(st)
        house.set_ovos_lang(lang)
        speech.lang_changed()
        self.write({"ok": True})


class Speech(Base):
    """Speech on the devices or in the house (speech.py)."""
    def get(self):
        self.need_login()
        self.write({**speech.current(), **{"status": speech.status()}})

    def post(self):
        self.need_login()
        b = self.body()
        try:
            for what in ("hears", "speaks"):
                if b.get(what):
                    speech.choose_by(what, b[what])
            if b.get("where"):
                speech.choose(b["where"], b.get("model") or None, b.get("voice") or None)
        except ValueError:
            raise tornado.web.HTTPError(400)
        self.write({"ok": True})


class Assistant(Base):
    """The house's assistant: off, or a model server (assistant.py)."""
    async def get(self):
        self.need_login()
        # both ask the model server: not on the page's own thread
        loop = asyncio.get_running_loop()
        url = self.get_argument("url", "")
        cur, st = await asyncio.gather(loop.run_in_executor(None, assistant.current, url),
                                       loop.run_in_executor(None, assistant.status))
        self.write({**cur, "status": st})

    async def post(self):
        self.need_login()
        b = self.body()
        try:
            await asyncio.get_running_loop().run_in_executor(
                None, assistant.choose, b.get("where") or "off", b.get("url") or "", b.get("model") or "")
        except ValueError as e:
            self.set_status(400)
            return self.write({"error": str(e)})
        self.write({"ok": True})


def _bearer(handler):
    h = handler.request.headers.get("Authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else ""


def _code_key(handler):
    """Whether the request carries the key of an Emkay Code the house gave
    access (Connect to your Emkay Home in VS Code): it may send skills too."""
    key = _bearer(handler)
    return bool(key) and hive.client_id(key) in house.load_state().get("code_clients", []) and hive.has_key(key)


class Open(Base):
    """For what a key opens, from anywhere (Emkay Code in vscode.dev too):
    no cookies, the key in the Authorization header."""
    def set_default_headers(self):
        super().set_default_headers()
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.set_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        # an Emkay from app.emkay.ai joining the house with the pairing link
        # (Redeem) reaches the house on the LAN: Private Network Access
        self.set_header("Access-Control-Allow-Private-Network", "true")

    def options(self, *args):
        self.set_status(204)


class SpeechAuth(Base):
    """Caddy's forward_auth for /speech/: a paired Emkay (its HiveMind key as
    a Bearer token), or someone signed in to the house page."""
    def get(self):
        ok = speech.in_house() and (hive.has_key(_bearer(self)) or bool(self.https and self.current_user))
        self.set_status(200 if ok else 401)


def _satellite(handler):
    """Whether the request carries the key of an Emkay paired with the house
    (not one of Emkay Code's keys: those may send skills, not run the house)."""
    key = _bearer(handler)
    return bool(key) and hive.has_key(key) and hive.client_id(key) not in house.load_state().get("code_clients", [])


def panel_url(host):
    return f"https://{host}:{settings.PANEL_PORT}/"


class HouseInfo(Open):
    """For a paired Emkay (Bearer: its HiveMind key): what the house offers
    it – speech (where, or none) and its control panel – asked when it
    connects, so phones paired earlier learn about it too."""
    def get(self):
        self.need_https()
        if not hive.has_key(_bearer(self)):
            raise tornado.web.HTTPError(401)
        host = self.request.host_name
        port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
        self.write({"speech": speech.for_emkay(host), "speech_state": speech.status()["state"],
                    "panel": panel_url(host),
                    # the panel's API, for the Emkay's ⚙ to draw the house's pages (its key signs in)
                    "panel_api": f"https://{host}{port}/panel/"})


class PeersCode(HouseInfo):
    """For a paired Emkay (Bearer: its HiveMind key) that keeps a few skills
    of its own and thinks with the house too (a Mark II as a hybrid): the
    house's code, so it also borrows from the house like an Emkay that thinks
    for itself – the house's music played by its own player (peers.py)."""
    def get(self):
        self.need_https()
        if not hive.has_key(_bearer(self)):
            raise tornado.web.HTTPError(401)
        port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
        code = peers.join_code(f"https://{self.request.host_name}{port}")
        if not code:
            raise tornado.web.HTTPError(503, reason="the house isn't ready to share yet")
        self.write({"code": code})


class HomeNames(HouseInfo):
    """The house's home by name – rooms, devices, scenes – for a paired Emkay
    (Bearer: its HiveMind key) or the house page's login: Emkay Blocks offers
    them in its home blocks while you make a skill for the house."""
    def get(self):
        self.need_https()
        if not (self.current_user or hive.has_key(_bearer(self))):
            raise tornado.web.HTTPError(401)
        self.write(home.names())


class HomeBus(Open):
    """The home's questions from a dev Emkay served from the house (Emkay
    Blocks at /blocks/): asked on the house's bus, the plugin's answer back.
    For the house page's login or a paired Emkay; only what a skill asks."""
    async def post(self):
        self.need_https()
        if not (self.current_user or hive.has_key(_bearer(self))):
            raise tornado.web.HTTPError(401)
        b = self.body()
        ask = str(b.get("type", ""))
        if ask.removeprefix("ovos.home.") not in home.ASKS or not ask.startswith("ovos.home."):
            raise tornado.web.HTTPError(403)
        data = b.get("data") if isinstance(b.get("data"), dict) else {}
        self.write(await home.ask(ask, data))


class HomeEvents(Open):
    """What happens in the home, as it happens (server-sent events): for the
    dev Emkay of Emkay Blocks served from the house, whose "when the door
    opens" blocks then hear the house's doors – the house page's login – and
    for Emkay Code connected to the house (its key)."""
    async def get(self):
        self.need_https()
        if not (self.current_user or hive.has_key(_bearer(self))):
            raise tornado.web.HTTPError(401)
        self.set_header("Content-Type", "text/event-stream")
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Accel-Buffering", "no")
        q = home.follow()
        try:
            self.write(": the home\n\n")
            await self.flush()
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=25)
                    self.write(f"data: {json.dumps(ev)}\n\n")
                except asyncio.TimeoutError:
                    self.write(": still here\n\n")
                await self.flush()
        except tornado.iostream.StreamClosedError:
            pass
        finally:
            home.unfollow(q)


class HomeSummary(Base):
    """For the house page: the home's brands and how much it has."""
    def get(self):
        self.need_login()
        self.write({"home": home.summary(), "shared": peers.summary()})


class Guardian(Base):
    """For the house page: what the house sent out today, by host."""
    def get(self):
        self.need_login()
        self.write(guardian.today())


class Skills(Open):
    """The house's own skills, from Emkay Blocks (skills.py): the list, and a
    new one (or a new version) sent from Blocks served from the house – or
    from Emkay Code connected to the house (Send the skill to the house)."""
    def _may(self):
        self.need_https()
        if not (self.current_user or _code_key(self)):
            raise tornado.web.HTTPError(401)

    def get(self):
        self._may()
        self.write({"skills": skills.all_skills()})

    def post(self):
        self._may()
        b = self.body()
        try:
            self.write(skills.put(b.get("name"), b.get("files")))
        except skills.SkillError as e:
            raise tornado.web.HTTPError(400, reason=f"not a skill ({e})")


class SkillUpload(Base):
    """A skill as a zip (the body), or a link to it on GitHub ({"github": url})."""
    def post(self):
        self.need_login()
        try:
            if self.request.headers.get("Content-Type", "").startswith("application/json"):
                self.write(skills.from_github(self.body().get("github")))
            else:
                self.write(skills.from_zip(self.request.body, self.get_query_argument("filename", "")))
        except skills.SkillError as e:
            raise tornado.web.HTTPError(400, reason=f"not a skill ({e})")


class Skill(Base):
    """One of them: its files (to edit it in Blocks), or removed."""
    def get(self, name):
        self.need_login()
        found = skills.get(name)
        if found is None:
            raise tornado.web.HTTPError(404)
        self.write(found)

    def post(self, name):
        self.need_login()
        if not skills.remove(name):
            raise tornado.web.HTTPError(404)
        self.write({"removed": name})


class Move(Guess):
    """Move the house (move.py): POST /api/move/out {"password"} is the sealed
    file; POST /api/move/in is one, with its password in X-Password (base64) –
    what the house is now goes. Only for someone signed in with the house's
    password; a wrong one for the file is a guess like any other."""
    def get(self, way):
        self.need_login()
        self.write({"busy": move.busy(), "password_min": move.PASSWORD_MIN})

    async def post(self, way):
        self.need_login()
        loop = asyncio.get_running_loop()
        if way == "out":
            password = str(self.body().get("password") or "")
            if len(password) < move.PASSWORD_MIN:
                raise tornado.web.HTTPError(400)
            sealed = await loop.run_in_executor(None, move.pack, password)
            self.set_header("Content-Type", "application/octet-stream")
            self.set_header("Content-Disposition", f'attachment; filename="{time.strftime("%Y-%m-%d")}.emkayhome"')
            return self.write(sealed)
        self.may_guess()
        try:
            password = base64.b64decode(self.request.headers.get("X-Password", "")).decode()
            await loop.run_in_executor(None, move.lay_out, self.request.body, password)
        except (ValueError, move.Refused) as e:
            why = str(e) if isinstance(e, move.Refused) else "password"
            if why == "password":
                _guessed_wrong(_who(self))
            self.set_status(409)
            return self.write({"why": why})
        self.write({"ok": True})
        loop.create_task(move.move_in())


class Clients(Base):
    def get(self):
        self.need_login()
        self.write({"clients": hive.list_clients()})


class Remove(Base):
    def post(self):
        self.need_login()
        cid = str(self.body().get("id", ""))
        device = hive.devices().get(cid)
        if not hive.delete_client(cid):
            raise tornado.web.HTTPError(404)
        people.forget(device)
        ha.forget(cid)          # its device in Home Assistant goes too
        self.write({"ok": True})


def _house_base(handler):
    port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
    return f"https://{handler.request.host_name}{port}"


class HomeAssistant(Base):
    """The house and its Emkays in Home Assistant (ha.py)."""
    def get(self):
        self.need_login()
        self.write(ha.status())

    def post(self):
        """{"url"} -> where the browser logs in to Home Assistant."""
        self.need_https()
        self.need_login()
        try:
            self.write({"go": ha.login_url(str(self.body().get("url", "")), _house_base(self))})
        except ValueError:
            raise tornado.web.HTTPError(400)


class HomeAssistantAuth(Base):
    """Home Assistant's login sends the browser back here with a code.

    The house's sign-in cookie is SameSite=Strict, so it doesn't come along
    on a navigation from Home Assistant; the state does the job instead: made
    for a signed-in browser by POST /api/ha, unguessable, used once, ten
    minutes. Then a page of the house's own moves on to the house page, so
    the cookie is sent there again."""
    async def get(self):
        self.need_https()
        try:
            await ha.finish_login(self.get_query_argument("code", ""), self.get_query_argument("state", ""),
                                  _house_base(self), f"https://{self.request.host_name}:{settings.PANEL_PORT}/")
            await home.restart()            # Home Assistant joins the home, with this login
            result = "ok"
        except ha.HAError as e:
            LOG.warning("Home Assistant login: %s", e)
            result = "failed"
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Referrer-Policy", "no-referrer")     # the code is in this address
        self.write(f'<!doctype html><meta http-equiv="refresh" content="0;url=/?ha={result}">')


class HomeAssistantDisconnect(Base):
    async def post(self):
        self.need_login()
        await ha.disconnect()
        await home.restart()                # and leaves the home
        self.write({"ok": True})


def new_invite(name: str, host: str, kind: str = "emkay") -> dict:
    """A one-time code for "Add an Emkay", and the link a phone opens with it
    (http on the house's own name, so a phone that doesn't trust the house's
    certificate yet still gets there; pair.js goes on over https). Used by
    the house page and by the house's control panel (panelpage.py)."""
    _prune()
    name = str(name or "").strip()[:40] or "Emkay"
    code = secrets.token_urlsafe(18)
    INVITES[code] = {"name": name, "expires": time.time() + settings.INVITE_SECONDS, "paired": False,
                     "kind": "code" if kind == "code" else "emkay"}
    if settings.CLOUD:      # every device trusts its certificate already: straight to the pairing
        port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
        return {"code": code, "url": f"https://{host}{port}/pair#t={code}", "seconds": settings.INVITE_SECONDS}
    port = "" if settings.HTTP_PORT == 80 else f":{settings.HTTP_PORT}"
    return {"code": code, "url": f"http://{host}{port}/#t={code}", "seconds": settings.INVITE_SECONDS}


class Invite(Base):
    """A one-time code for "Add an Emkay", as a QR code."""
    def post(self):
        self.need_login()
        import segno
        b = self.body()
        inv = new_invite(b.get("name", ""), self.host, b.get("kind", "emkay"))
        svg = segno.make(inv["url"], error="m").svg_inline(scale=8, border=2, dark="#05070a", light="#ffffff")
        self.write({**inv, "qr": svg})

    def get(self):
        """Whether the code has been used – the page closes the QR code then."""
        self.need_login()
        inv = INVITES.get(self.get_query_argument("code", ""))
        self.write({"paired": bool(inv and inv["paired"]), "expired": inv is None})


class Redeem(Open):
    """The phone trades its code for a client of its own and the pairing link.
    Emkay Code trades its code (from Connect to your Emkay Home) for a key."""
    async def post(self):
        self.need_https()
        _prune()
        inv = INVITES.get(str(self.body().get("code", "")))
        if not inv or inv["paired"]:
            raise tornado.web.HTTPError(410)
        inv["paired"] = True
        if inv.get("kind") != "code" and self.body().get("think") == "here":
            # the Emkay thinks for itself and borrows from the house (peers.py):
            # no satellite, only the house's code - the house is where it meets
            port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
            code = peers.join_code(f"https://{self.request.host_name}{port}")
            if not code:
                raise tornado.web.HTTPError(503, reason="the house isn't ready to share yet")
            peers.expect_emkay(inv["name"])
            st = house.load_state()
            frag = {"house": code, "name": inv["name"]}
            if st.get("lang"):
                frag["lang"] = st["lang"]
            self.write({"url": f"{site.emkay_url(self.request.host_name)}#"
                               + "&".join(f"{k}={tornado.escape.url_escape(v, plus=False)}" for k, v in frag.items()),
                        "name": inv["name"]})
            return
        key, password = hive.add_client(inv["name"])
        if inv.get("kind") == "code":
            # Emkay Code: a key for the home and for sending skills, listed with
            # the Emkays (removing it there takes the access back)
            st = house.load_state()
            st["code_clients"] = [*st.get("code_clients", []), hive.client_id(key)][-20:]
            house.save_state(st)
            self.write({"key": key, "name": inv["name"]})
            return
        self.write({"url": await pairing_link(self.request.host_name, inv["name"], key, password),
                    "name": inv["name"]})


async def move_in(host: str, name: str) -> tuple:
    """(the link, the Emkay's id): one that is in the house already, and wants to think in it (peers.py)."""
    key, password = hive.add_client(name)
    return await pairing_link(host, name, key, password), hive.client_id(key)


async def pairing_link(host: str, name: str, key: str = None, password: str = None) -> str:
    """The link an Emkay that thinks in the house pairs with (#hivemind=…),
    for a HiveMind client of its own – a new one unless it is given: a phone
    that brought a code (Redeem), a device that asked to join (Joins)."""
    if not key:
        key, password = hive.add_client(name)
    st = house.load_state()
    link = {
        "host": host,
        "port": settings.HTTPS_PORT,
        "path": settings.HIVEMIND_PATH,
        "ssl": True,
        "key": key,
        "password": password,
        "siteId": "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-") or "emkay",
    }
    # argon2id: a moment and 64 MiB – not on the page's own thread
    noise = await asyncio.get_running_loop().run_in_executor(None, hive.psk, password)
    if noise:
        link["psk"], link["pskNode"] = noise
    if st.get("lang"):
        link["lang"] = st["lang"]
    sp = speech.for_emkay(host)
    if sp:
        link["speech"] = sp
    link["panel"] = panel_url(host)
    b64 = base64.b64encode(json.dumps(link).encode()).decode()
    return f"{site.emkay_url(host)}#hivemind={tornado.escape.url_escape(b64, plus=False)}"


class Join(Open):
    """A device on the network – a Mark II, a Raspberry Pi with Emkay's image
    (emkay-voice/emkay-bootable) – asks to be one of the house's Emkays. It
    shows up on the house page, where someone signed in lets it in or not;
    the device asks for the answer with the secret id it was given, and gets
    its pairing link once. The device itself made sure someone in the room
    asked (it says a code aloud first), the house page that it is the
    house's people who let it in. A house in the cloud has no such network:
    there anyone could ask, so it is a QR code only."""
    def post(self):
        self.need_https()
        if settings.CLOUD:
            raise tornado.web.HTTPError(403)
        _prune()
        if sum(1 for j in JOINS.values() if j["state"] == "waiting") >= 5:
            raise tornado.web.HTTPError(429)
        b = self.body()
        jid = secrets.token_urlsafe(24)
        JOINS[jid] = {"ref": secrets.token_hex(6), "name": str(b.get("name") or "").strip()[:40] or "Emkay",
                      "model": str(b.get("model") or "").strip()[:40],
                      "ip": self.request.headers.get("X-Forwarded-For", self.request.remote_ip).split(",")[0].strip(),
                      "host": self.request.host_name, "expires": time.time() + JOIN_SECONDS,
                      "state": "waiting", "url": None}
        self.write({"id": jid, "seconds": JOIN_SECONDS})

    def get(self):
        self.need_https()
        _prune()
        j = JOINS.get(self.get_query_argument("id", ""))
        if not j:
            raise tornado.web.HTTPError(410)
        out = {"state": j["state"]}
        if j["state"] == "allowed":
            out["url"], j["url"], j["state"] = j["url"], None, "done"   # handed over once
        self.write(out)


class Joins(Base):
    """For the house page: the devices asking to join, and the answer."""
    def get(self):
        self.need_login()
        _prune()
        self.write({"joins": [{k: j[k] for k in ("ref", "name", "model", "ip")}
                              for j in JOINS.values() if j["state"] == "waiting"]})

    async def post(self):
        self.need_login()
        b = self.body()
        j = next((j for j in JOINS.values() if j["ref"] == b.get("ref") and j["state"] == "waiting"), None)
        if not j:
            raise tornado.web.HTTPError(410)
        if b.get("allow"):
            j["url"] = await pairing_link(j["host"], j["name"])
            j["state"] = "allowed"
        else:
            j["state"] = "refused"
        self.write({"ok": True})


class Emkays(Base):
    """The house page's *Emkays* (emkays.py): who is here, their rooms, and what one of them may do. The house's
    password only."""
    async def get(self):
        self.need_login()
        self.write(await asyncio.get_running_loop().run_in_executor(None, emkays.everything))

    async def post(self):
        self.need_login()
        b, loop = self.body(), asyncio.get_running_loop()
        cid = str(b.get("id") or "")
        do = {"rename": lambda: panelpage.rename(cid, b.get("name")).get("ok"),
              "room": lambda: emkays.put(cid, str(b.get("room") or ""), str(b.get("name") or "")),
              "control": lambda: panelpage.permit(cid, bool(b.get("on"))).get("ok"),
              "say": lambda: emkays.say(cid, b.get("text")),
              "reminders": lambda: deliver.hush(cid, bool(b.get("on"))),
              "remove": lambda: panelpage.remove(cid).get("ok")}.get(b.get("do"))
        if do is None:
            raise tornado.web.HTTPError(404)
        self.write({"ok": bool(await loop.run_in_executor(None, do))})


class People(Base):
    """The house page's *People* (people.py): who uses the Emkays, whose each is, and who is at it now. The house's
    password only."""
    async def get(self):
        self.need_login()
        lang = house.load_state().get("lang") or "en-us"
        self.write(await asyncio.get_running_loop().run_in_executor(None, people.everything, lang))

    async def post(self):
        self.need_login()
        b, loop = self.body(), asyncio.get_running_loop()
        person, cid = str(b.get("person") or ""), str(b.get("emkay") or "")
        do = {"put": lambda: people.put(person, b.get("name"), b.get("manages"), b.get("picture"), b.get("born")),
              "approve": lambda: people.approve(person),
              "remove": lambda: people.remove(person, b.get("learned") is True),
              "pictures": lambda: people.three(person, b.get("pictures")),
              "place": lambda: people.place(b.get("kind"), b.get("show"), b.get("new"), b.get("age")),
              "add": lambda: people.known(b.get("sources"), "add"),
              "link": lambda: people.known(b.get("sources"), "link", person),
              "no": lambda: people.known(b.get("sources"), "no"),
              "unlink": lambda: people.unlink(person, str(b.get("source") or "")),
              "give": lambda: people.give(cid, person),
              "now": lambda: people.at(cid, person),
              "settle": lambda: people.settle(str(b.get("teacher") or ""), str(b.get("lesson") or ""), bool(b.get("counts")))}.get(b.get("do"))
        if do is None:
            raise tornado.web.HTTPError(404)
        self.write({"ok": bool(await loop.run_in_executor(None, do))})


class OpenOne(Base):
    """An address the house page opens in a window of its own: Emkay, or Emkay Blocks with a new skill."""
    def post(self):
        self.need_login()
        b = self.body()
        go = {"house.emkay": panelpage.open_emkay, "house.blocks": panelpage.open_blocks,
              "skill": lambda host: panelpage.skill_edit(str(b.get("name") or ""), host)}.get(b.get("what"))
        if go is None:
            raise tornado.web.HTTPError(404)
        self.write(go(str(b.get("host") or "")))


class Hub(Base):
    """A hub's page on the house page: find and pair it, connect it with what it needs, or forget it. The same
    messages as the home's own page of the control panel (ovos-PHAL-plugin-home), with the house's sign-in."""
    DO = {"pair": ("ovos.home.panel.pair", ("id",)), "forget": ("ovos.home.panel.unpair", ("id",)),
          "connect": ("ovos.home.panel.brand.connect", ("brand", "address", "user", "key"))}

    async def post(self):
        self.need_login()
        b = self.body()
        if b.get("do") not in self.DO:
            raise tornado.web.HTTPError(400)
        msg, fields = self.DO[b["do"]]
        out = await home.ask(msg, {f: str(b.get(f) or "")[:300] for f in fields}, timeout=40)
        err = out.get("error")
        self.write({"ok": not err, "error": (err.get("code") if isinstance(err, dict) else err) or ""})


class Front(Base):
    """The house page's front: a line for each of its tiles (panelpage.front)."""
    async def get(self):
        self.need_login()
        self.write(await asyncio.get_running_loop().run_in_executor(None, panelpage.front))


class Shelf(Base):
    """The house page's Skills (shelf.py): every skill in the house, where it came from and how it is – and
    turning one on or off, and removing it. The house's password only."""
    async def get(self):
        self.need_login()
        self.write({"skills": await asyncio.get_running_loop().run_in_executor(None, shelf.everything)})

    async def post(self):
        self.need_login()
        b, loop = self.body(), asyncio.get_running_loop()
        package, do = str(b.get("package") or ""), b.get("do")
        if do in ("on", "off"):
            ok = await loop.run_in_executor(None, shelf.turn, package, do == "on")
        elif do == "seen":
            defaults.seen()
            ok = True
        elif do == "remove":
            try:
                ok = await shelf.remove(package, loop)
            except Exception as e:  # noqa: BLE001 - the control panel is away or busy: said on the page
                LOG.warning("%s could not be removed: %s", package, e)
                ok = False
        else:
            raise tornado.web.HTTPError(404)
        self.write({"ok": ok})


class SkillAsk(Open):
    """A paired Emkay (Bearer: its key) asks for a skill in the house (asks.py):
    ?package= says whether it can, POST {"package"} asks, ?id= is the answer."""
    def _asker(self):
        self.need_https()
        if not _satellite(self):
            raise tornado.web.HTTPError(401)
        return hive.client_id(_bearer(self))

    def post(self):
        by = self._asker()
        who = next((c["name"] for c in hive.list_clients() if c["id"] == by), None) or "Emkay"
        try:
            aid = asks.ask(str(self.body().get("package") or ""), by, who)
        except asks.Refused as e:
            self.set_status(409)
            return self.write({"why": str(e)})
        self.write(asks.answer_of(aid, by))

    def get(self):
        by = self._asker()
        package = self.get_query_argument("package", "")
        if package:
            return self.write(asks.state_of(package))
        since = self.get_query_argument("since", "0")
        found = asks.answer_of(self.get_query_argument("id", ""), by, int(since) if since.isdigit() else 0)
        if found is None:
            raise tornado.web.HTTPError(410)
        self.write(found)


class SkillAsks(Base):
    """For the house page: the skills Emkays ask for, and yes or no. The house's
    password only – not a key, or whoever asks could say yes too."""
    def get(self):
        self.need_login()
        self.write({"asks": asks.waiting()})

    async def post(self):
        self.need_login()
        b = self.body()
        if not asks.decide(str(b.get("ref") or ""), b.get("allow") is True):
            raise tornado.web.HTTPError(410)
        self.write({"asks": asks.waiting()})


class PeersEmkays(Base):
    """For the house page: the Emkays that think for themselves and borrow
    from the house (peers.py), and whether each may control the home."""
    def get(self):
        self.need_login()
        self.write({"emkays": peers.emkays()})

    def post(self):
        """{"id", "control": bool} or {"id", "remove": true}"""
        self.need_login()
        b = self.body()
        did = str(b.get("id", ""))
        done = peers.remove(did) if b.get("remove") else peers.permit(did, bool(b.get("control")))
        if not done:
            raise tornado.web.HTTPError(404)
        self.write({"emkays": peers.emkays()})


class PeersStore(tornado.web.RequestHandler):
    """The house as its group's meeting place (peers.py): the small part of
    WebDAV that peers' storage asks for – list a folder (PROPFIND), read a
    file (GET), write one (PUT), make the folder (MKCOL). Only the house
    group's own folder, only sealed files, only with the password made from
    the house's secret. Any page may ask (CORS), also one on app.emkay.ai
    reaching the house on the LAN (Private Network Access) - what it can get
    is sealed files, and only with the code."""
    SUPPORTED_METHODS = ("OPTIONS", "PROPFIND", "GET", "PUT", "MKCOL")
    MAX = 256 * 1024

    def set_default_headers(self):
        self.set_header("Cache-Control", "no-store")
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Headers", "Authorization, Content-Type, Depth")
        self.set_header("Access-Control-Allow-Methods", ", ".join(self.SUPPORTED_METHODS))
        self.set_header("Access-Control-Allow-Private-Network", "true")
        self.set_header("Access-Control-Max-Age", "600")

    def options(self, *_):
        self.set_status(204)

    def _check(self, folder, name=None):
        if self.request.headers.get("X-Forwarded-Proto", "http") != "https":
            raise tornado.web.HTTPError(403, reason="https only")
        want = peers.store_password()
        auth = self.request.headers.get("Authorization", "")
        try:
            user, _, password = base64.b64decode(auth.split(" ", 1)[1]).decode().partition(":") \
                if auth.startswith("Basic ") else ("", "", "")
        except (ValueError, IndexError):
            user, password = "", ""
        if not want or user != peers.STORE_USER or not secrets.compare_digest(password, want):
            self.set_header("WWW-Authenticate", 'Basic realm="Emkay Home"')
            raise tornado.web.HTTPError(401)
        if folder != peers.store_folder():
            raise tornado.web.HTTPError(404)
        if name is not None and (not name.endswith(".sealed") or "/" in name or name.startswith(".")
                                 or len(name) > 80):
            raise tornado.web.HTTPError(404)
        return peers.STORE / folder

    def mkcol(self, folder="", name=None):
        if not folder:                       # the parent: there already
            self.set_status(405)
            return
        self._check(folder).mkdir(parents=True, exist_ok=True)
        self.set_status(201)

    def propfind(self, folder="", name=None):
        if not folder:
            self.set_status(405)
            return
        root = self._check(folder)
        if not root.is_dir():
            raise tornado.web.HTTPError(404)
        rows = []
        for p in sorted(root.glob("*.sealed")):
            st = p.stat()
            rows.append(f"<d:response><d:href>{self.request.path.rstrip('/')}/{p.name}</d:href>"
                        f"<d:propstat><d:prop><d:getetag>{st.st_mtime_ns}-{st.st_size}</d:getetag></d:prop>"
                        "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>")
        self.set_status(207)
        self.set_header("Content-Type", "application/xml; charset=utf-8")
        self.write('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">' + "".join(rows) + "</d:multistatus>")

    def get(self, folder="", name=None):
        if not name:
            raise tornado.web.HTTPError(404)
        f = self._check(folder, name) / name
        if not f.is_file():
            raise tornado.web.HTTPError(404)
        self.set_header("Content-Type", "application/octet-stream")
        self.write(f.read_bytes())

    def put(self, folder="", name=None):
        if not name:
            raise tornado.web.HTTPError(405)
        root = self._check(folder, name)
        body = self.request.body or b""
        if len(body) > self.MAX:
            raise tornado.web.HTTPError(413)
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / f".{name}.tmp"
        tmp.write_bytes(body)
        tmp.replace(root / name)
        self.set_status(204)


class Emkay(Base):
    """Emkay served from the house: which build, and fetching a newer one."""
    def get(self):
        self.need_login()
        port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
        self.write({**site.status(), "url": site.emkay_url(self.request.host_name),
                    "house_url": f"https://{self.request.host_name}{port}/emkay/"})

    def post(self):
        self.need_login()
        asyncio.get_running_loop().create_task(site.update(force=bool(self.body().get("force"))))
        self.write({"ok": True})


def make_app():
    return tornado.web.Application([
        (r"/", Root),
        (r"/pair", Pair),
        (r"/api/store\.json", Store),
        (r"/api/store/house", StoreHouse),
        (r"/api/front", Front),
        (r"/api/hub", Hub),
        (r"/api/open", OpenOne),
        (r"/api/shelf", Shelf),
        (r"/api/skill-ask", SkillAsk),
        (r"/api/skill-asks", SkillAsks),
        (r"/terminal", TerminalPage),
        (r"/api/terminal", TerminalState),
        (r"/api/terminal/ws", TerminalSocket),
        (r"/ping", Ping),
        (r"/tls-ask", TlsAsk),
        (r"/api/info", Info),
        (r"/api/setup", Setup),
        (r"/api/login", Login),
        (r"/api/logout", Logout),
        (r"/api/lang", Lang),
        (r"/api/location", Location),
        (r"/api/move/(out|in)", Move),
        (r"/api/clients", Clients),
        (r"/api/clients/remove", Remove),
        (r"/api/invite", Invite),
        (r"/api/redeem", Redeem),
        (r"/api/join", Join),
        (r"/api/joins", Joins),
        (r"/api/emkays", Emkays),
        (r"/api/people", People),
        (r"/api/emkay", Emkay),
        (r"/api/panel-auth", PanelAuth),
        (r"/api/speech", Speech),
        (r"/api/speech-auth", SpeechAuth),
        (r"/api/assistant", Assistant),
        (r"/api/house-info", HouseInfo),
        (r"/api/peers-code", PeersCode),
        (r"/api/home", HomeNames),
        (r"/api/home/summary", HomeSummary),
        (r"/api/peers", PeersEmkays),
        (r"/peers-store/?", PeersStore),
        (r"/peers-store/([0-9a-f]{16})/?", PeersStore),
        (r"/peers-store/([0-9a-f]{16})/([\w.-]+)", PeersStore),
        (r"/api/home/bus", HomeBus),
        (r"/api/home/events", HomeEvents),
        (r"/api/guardian", Guardian),
        (r"/api/skills", Skills),
        (r"/api/skills/add", SkillUpload),
        (r"/api/skills/([a-z0-9_-]+)", Skill),
        (r"/api/ha", HomeAssistant),
        (r"/api/ha/disconnect", HomeAssistantDisconnect),
        (r"/ha-auth", HomeAssistantAuth),
        (r"/static/texts\.json", Texts),
        (r"/static/(.*)", tornado.web.StaticFileHandler, {"path": str(WEB)}),
    ], xheaders=False, websocket_ping_interval=20)

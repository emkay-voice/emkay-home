"""The OpenVoiceOS control panel of the house, behind Emkay Home's sign-in.

The emkay_home_panel container runs the stock ovos-control-panel on
localhost; Caddy serves it at https://<house>:PANEL_PORT/ and asks this page
first (forward_auth, /api/panel-auth) whether the browser is signed in to
Emkay Home. If it is, the answer carries the panel's own token as an
Authorization header, which Caddy passes on to the panel – so there is one
password for the whole house, and the panel's token is never shown to
anyone. If it isn't, the browser goes to the house page to sign in and comes
back.

The token lives where the panel reads it, in the user layer of mycroft.conf
(webui.access_token): made here once, read here every time, so a token
changed in the panel itself keeps working.
"""
import json
import logging
import re
import secrets
import socket
from urllib.parse import unquote

from . import kept, settings

LOG = logging.getLogger("emkay-home")


def _conf_path():
    return settings.OVOS_CONFIG / "mycroft.conf"


def _load():
    try:
        return json.loads(_conf_path().read_text())
    except (OSError, ValueError):
        return {}


def prepare():
    """A token for the panel, and the names the house may be opened by (the
    panel refuses other Host names; numeric addresses always pass)."""
    conf = _load()
    webui = conf.setdefault("webui", {})
    changed = False
    if not webui.get("access_token"):
        webui["access_token"] = secrets.token_urlsafe(32)
        changed = True
    names = set(webui.get("hostnames") or [])
    want = {f"{socket.gethostname()}.local", *settings.EXTRA_NAMES}
    if not want <= names:
        webui["hostnames"] = sorted(names | want)
        changed = True
    if allow_installs(conf):
        changed = True
    silenced = no_store_by_voice(conf)
    changed = changed or silenced
    if changed:
        try:
            _conf_path().parent.mkdir(parents=True, exist_ok=True)
            _conf_path().write_text(json.dumps(conf, indent=2))
            LOG.info("the control panel's token and names are in mycroft.conf")
        except OSError as e:
            LOG.warning("could not prepare the control panel: %s", e)
        else:
            if silenced:
                from . import house
                house.restart_ovos()        # it reads which skills to leave out when it starts


#: installs what it is asked for by voice, on a yes from whoever is there
STORE_BY_VOICE = "ovos-skill-store.emkay-voice"


def no_store_by_voice(conf) -> bool:
    """Only someone signed in may install in the house, and a voice isn't. So the store's skill isn't loaded here,
    until it can ask the house (asks.py) instead of installing. Leaving out its intent alone wouldn't do: an Emkay
    that sends a list of its own (blacklisted_intents) takes the place of the house's."""
    off = conf.setdefault("skills", {}).setdefault("blacklisted_skills", [])
    if STORE_BY_VOICE in off:
        return False
    off.append(STORE_BY_VOICE)
    return True


def allow_installs(conf) -> bool:
    """The store in the house: ovos-core installs what the control panel asks
    for, which it doesn't by itself (skills.installer.allow_pip). Who may ask is
    settled at the door (may_ask below), and what it installs is held to what
    the house has (kept.py, HOLD). Turned off by hand it stays off."""
    inst = conf.setdefault("skills", {}).setdefault("installer", {})
    want = {"constraints": f"{settings.OVOS_CONFIG_IN_OVOS}/{kept.HOLD}", "allow_alphas": True}
    if "allow_pip" not in inst:
        want["allow_pip"] = True
    if all(inst.get(k) == v for k, v in want.items()):
        return False
    inst.update(want)
    return True


#: what changes which code runs in the house: installing, updating and removing
#: packages, a skill of your own, a backup put back
INSTALLS = re.compile(r"^/api/(?:(?:plugins|updates|restore|backups)(?:/|$)"
                      r"|cp/(?:(?:skills|plugins|backup)[^/]*|emkay-home-skills)/(?!query$|options$))")


def may_ask(method: str, uri: str, signed_in: bool) -> bool:
    """May this request go on to the panel? Everything for someone signed in with
    the house's password. An Emkay's pairing key opens the house's pages, but
    doesn't install anything: every phone in the house has one."""
    if signed_in or (method or "GET").upper() in ("GET", "HEAD", "OPTIONS"):
        return True
    # as the panel's own router reads it: no %-escapes or dots to go around with
    path = unquote(re.split(r"[?#]", uri or "", maxsplit=1)[0])
    path = re.sub(r"/+", "/", path)
    return ".." not in path and "%" not in path and not INSTALLS.match(path)


def token():
    return (_load().get("webui") or {}).get("access_token") or ""

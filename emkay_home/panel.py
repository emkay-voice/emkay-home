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
    want = {f"{socket.gethostname()}.local", *settings.EXTRA_NAMES, *([settings.ADDRESS] if settings.ADDRESS else [])}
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


#: finds skills by voice. From 0.2.0 it asks the house for one (asks.py) where skills.installer.ask is set; before
#: that it installed on a yes from whoever was there
STORE_BY_VOICE, STORE_ASKS = "ovos-skill-store.emkay-voice", (0, 2)


def no_store_by_voice(conf) -> bool:
    """Only someone signed in may install in the house, and a voice isn't. So the store's skill isn't loaded here
    before it can ask the house (store_asks). Leaving out its intent alone wouldn't do: an Emkay that sends a list
    of its own (blacklisted_intents) takes the place of the house's."""
    skills = conf.setdefault("skills", {})
    off = skills.setdefault("blacklisted_skills", [])
    if (skills.get("installer") or {}).get("ask") or STORE_BY_VOICE in off:
        return False
    off.append(STORE_BY_VOICE)
    return True


def asking() -> bool:
    return bool(((_load().get("skills") or {}).get("installer") or {}).get("ask"))


def store_asks() -> bool:
    """Let the store's skill in, once the one that is there asks: a house from before gets it with an update, and
    only when ovos_core has said which version it has (kept.py). True when it is settled."""
    if asking():
        return True
    conf = _load()
    skills = conf.setdefault("skills", {})
    from . import house, kept
    there = kept.here(settings.OVOS_CONFIG).get("ovos-skill-store") or {}
    version = tuple(int(n) for n in re.findall(r"\d+", str(there.get("version") or ""))[:2])
    if version < STORE_ASKS:
        return False
    skills.setdefault("installer", {})["ask"] = True
    skills["blacklisted_skills"] = [i for i in skills.get("blacklisted_skills") or [] if i != STORE_BY_VOICE]
    try:
        kept.write(_conf_path(), json.dumps(conf, indent=2))
    except OSError as e:
        LOG.warning("the store's skill stays off: %s", e)
        return False
    house.restart_ovos()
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
#: packages (also one that another page offers: act-install), a skill of your own,
#: a backup put back, the machine's whole image
INSTALLS = re.compile(r"^/api/(?:(?:plugins|updates|restore|backups)(?:/|$)"
                      r"|cp/(?:(?:skills|plugins|backup)[^/]*|emkay-home-(?:skills|update))/(?!query$|options$)"
                      r"|cp/[^/]+/act-install(?:/|$))")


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

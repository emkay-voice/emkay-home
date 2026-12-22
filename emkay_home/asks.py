"""An Emkay asks the house for a skill, and someone signed in says yes.

Get in the store on a paired Emkay, "In the house": every phone in the house
has a pairing key, so a key alone installs nothing (panel.may_ask). It asks
here instead. The house page shows who asks for what; yes, with the house's
password, and the house installs it with its own control panel – the same way
as from the store on the house page, held to what the house has (kept.py).

By voice it is the same: "install the chess skill" said to an Emkay that thinks
with the house. ovos-skill-store asks for it on the bus (`ovos.skills.ask`,
where skills.installer.ask is set) instead of installing it, as anyone in the
room can say yes, and hears how it went (`.done`) to say it where it was asked.

Who asks is the name the house has for that key, not what the Emkay says of
itself. Only what fits the house can be asked for. Kept in memory: after a
restart an Emkay asks again.
"""
import asyncio
import json
import logging
import re
import secrets
import time

import tornado.httpclient

from . import hive, kept, panel, settings

LOG = logging.getLogger("emkay-home")
PANEL = "http://127.0.0.1:8599"
PACKAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
#: how long it can be answered, and how long the answer can be read after
WAIT, AFTER = 24 * 3600, 3600
MOST, MOST_EACH = 20, 3
ASK, DONE = "ovos.skills.ask", "ovos.skills.ask.done"
_bus = {"bus": None}
ASKS = {}       # secret id -> {"ref", "package", "by", "who", "state", "expires", "lines"}


class Refused(Exception):
    """It can't be asked for: "unfit", "looking" (the store is being looked through), "installed", "many"."""


def _prune() -> None:
    now = time.time()
    for k in [k for k, a in ASKS.items() if a["expires"] < now and a["state"] != "running"]:
        del ASKS[k]


def state_of(package: str) -> dict:
    """{"installed", "fits"} for one package; "fits" is None while the store is being looked through."""
    checked = kept.fits(settings.OVOS_CONFIG)
    name = kept.canon(package)
    here = name in (checked.get("installed") or []) or name in just_installed()
    return {"installed": here,
            "fits": bool(((checked.get("packages") or {}).get(name) or {}).get("fits")) if checked else None}


def just_installed() -> set:
    """What was asked for and is in: ovos_core's own look at it (kept.py) comes a little later."""
    return {kept.canon(a["package"]) for a in ASKS.values() if a["state"] == "done" and time.time() - a["at"] < 180}


def ask(package: str, by: str, who: str) -> str:
    """Ask for a package; its secret id, for the answer. Asked again by the same Emkay, it is the same question."""
    _prune()
    if not PACKAGE.match(package or ""):
        raise Refused("unfit")
    st = state_of(package)
    if st["installed"]:
        raise Refused("installed")
    if st["fits"] is None:
        raise Refused("looking")
    if not st["fits"]:
        raise Refused("unfit")
    open_ = [(k, a) for k, a in ASKS.items() if a["state"] in ("waiting", "running")]
    mine = [(k, a) for k, a in open_ if a["by"] == by]
    for k, a in mine:
        if kept.canon(a["package"]) == kept.canon(package):
            return k
    if len(open_) >= MOST or len(mine) >= MOST_EACH:
        raise Refused("many")
    aid = secrets.token_urlsafe(24)
    ASKS[aid] = {"ref": secrets.token_hex(6), "package": package, "by": by, "who": who[:40], "state": "waiting",
                 "expires": time.time() + WAIT, "lines": []}
    LOG.info("%s asks for %s", who, package)
    return aid


def answer_of(aid: str, by: str, since: int = 0) -> dict | None:
    """For the Emkay that asked: how it goes, and what the installer printed after line `since`."""
    _prune()
    a = ASKS.get(aid)
    if a is None or a["by"] != by:
        return None
    return {"id": aid, "state": a["state"], "lines": a["lines"][max(0, since):], "next": len(a["lines"])}


def waiting() -> list:
    """For the house page: what is asked for, and how it went."""
    _prune()
    return [{k: a[k] for k in ("ref", "package", "who", "state")} for a in ASKS.values()
            if a["state"] in ("waiting", "running", "failed")]


def decide(ref: str, allow: bool) -> bool:
    """Yes or no, from someone signed in. A no puts away one that failed, too; a yes tries it again."""
    a = next((a for a in ASKS.values() if a["ref"] == ref and a["state"] in ("waiting", "failed")), None)
    if a is None:
        return False
    if allow:
        a.update(state="running", lines=[])
        a["task"] = asyncio.get_running_loop().create_task(_install(a))
    else:
        a.update(state="refused", expires=time.time() + AFTER)
        _tell(a)
    return True


# --- by voice -------------------------------------------------------------------

def said(message) -> None:
    """A skill in the house's OpenVoiceOS asks for a package, for whoever spoke."""
    from . import emkays
    data = message.data or {}
    package = str(data.get("package") or "")
    cid = emkays.whose(message)
    who = next((c["name"] for c in hive.list_clients() if c["id"] == cid), "") or "Emkay Home"
    try:
        a = ASKS[ask(package, cid or "voice", who)]
        a.update(message=message, name=str(data.get("name") or package)[:80])
        status = "waiting"
    except Refused as e:
        status = str(e)
    _bus["bus"].emit(message.response({"status": status, "package": package}))


def _tell(a: dict) -> None:
    """Asked for by voice: how it ended, to where it was asked."""
    message = a.pop("message", None)
    if message is not None and _bus["bus"] is not None:
        _bus["bus"].emit(message.forward(DONE, {"package": a["package"], "name": a["name"], "status": a["state"]}))


async def listen() -> None:
    """Hear what is asked for by voice, and let the store's skill in once it asks (panel.py)."""
    from ovos_bus_client import MessageBusClient
    loop = asyncio.get_running_loop()
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.on(ASK, lambda m: loop.call_soon_threadsafe(said, m))
    bus.run_in_thread()
    _bus["bus"] = bus
    while not panel.store_asks():
        await asyncio.sleep(30)


async def _panel(path: str, body=None) -> dict:
    r = await tornado.httpclient.AsyncHTTPClient().fetch(
        PANEL + path, method="GET" if body is None else "POST", body=None if body is None else json.dumps(body),
        headers={"Authorization": f"Bearer {panel.token()}", "Content-Type": "application/json"}, request_timeout=60)
    return json.loads(r.body)


async def job(path: str, package: str, lines: list, every: float = 1.5) -> bool:
    """The control panel's installer (install or uninstall) on one package, to its end: did it work out?
    What it prints is added to `lines`."""
    for _ in range(200):
        try:
            now = await _panel(path, {"package": package})
            break
        except tornado.httpclient.HTTPClientError as e:
            if e.code != 409:       # something else is being installed: after it
                raise
            await asyncio.sleep(every * 2)
    else:
        raise TimeoutError("the control panel was busy")
    lines.extend(now.get("lines") or [])
    while now["state"] == "running":
        await asyncio.sleep(every)
        now = await _panel(f"/api/plugins/jobs/{now['id']}?since={now.get('next', len(lines))}")
        lines.extend(now.get("lines") or [])
    return now["state"] == "done" and not now.get("returncode")


async def _install(a: dict, every: float = 1.5) -> None:
    state = "failed"
    try:
        if await job("/api/plugins/install", a["package"], a["lines"], every):
            state = "done"
    except Exception as e:  # noqa: BLE001 - whoever asked is told it didn't work
        LOG.warning("%s could not be installed: %s", a["package"], e)
        a["lines"].append(str(e))
    a.update(state=state, at=time.time(), expires=time.time() + AFTER)
    if state == "done":
        _tell(a)        # one that failed can be tried again on the house page
    LOG.info("%s, asked for by %s: %s", a["package"], a["who"], state)

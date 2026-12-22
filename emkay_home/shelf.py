"""The skills in the house, as the house page's Skills shows them (shell.js).

OpenVoiceOS runs in a container of its own, so the control panel's list can't
say which package a skill comes from, and couldn't remove it. The house knows:
what ovos_core has (kept.py's note of it), what of it was installed by hand,
what was made here (skills.py), and – on the bus – what runs.

    GET  /api/shelf  {"skills": [{"package", "version", "summary", "ids", "from", "state", ...}]}
        from   "hand" from the store or Emkay Terminal, "own" sent from Blocks or as a zip, "github", "house"
        state  "on", "off", "idle" (there, but not running), "coming" (OpenVoiceOS hasn't got it yet),
               "failed" (left out by an update), "" (OpenVoiceOS doesn't answer)
        new    it came with the last update, and hasn't been seen yet (defaults.py)
    POST /api/shelf  {"do": "on" | "off" | "remove", "package"} or {"do": "seen"}

Off is OVOS' own blacklist, and nothing is restarted for it. Only what was installed by hand or made here can be removed – the
house's own come back with the next update, so they are turned off instead.
"""
import logging
import time

from . import asks, defaults, house, kept, panel, settings, skills, terminal

LOG = logging.getLogger("emkay-home")
#: removed from here: ovos_core's own look at it (kept.py) comes a little later
_gone = {}
#: turned on, and OpenVoiceOS is starting again to take it in
_starting = {}


def _off() -> list:
    return (skills._json(settings.OVOS_CONFIG / "mycroft.conf").get("skills") or {}).get("blacklisted_skills") or []


def _state(name: str, ids: list, off: set, running) -> str:
    if ids and all(i in off for i in ids):
        return "off"
    if any(((running or {}).get(i) or {}).get("active") for i in ids):
        _starting.pop(name, None)
        return "on"
    if time.time() - _starting.get(name, 0) < 240:
        return "coming"
    return "" if running is None else "idle"


def everything() -> list:
    """Every skill in the house. It waits for the bus: asked in a thread."""
    for name in [n for n, at in _gone.items() if time.time() - at > 60]:
        del _gone[name]
    off = set(_off())
    running = terminal.ask("skillmanager.list", answer="mycroft.skills.list")
    by_hand = {kept.canon(i["name"]): i for i in kept.load(settings.OVOS_CONFIG)["items"]}
    left_out = {kept.canon(n) for n in kept.missing(settings.OVOS_CONFIG)}
    own = {kept.canon(s["name"]): s for s in skills.all_skills()}
    out, new = [], set(defaults.new())
    here = kept.here(settings.OVOS_CONFIG)
    for name, p in here.items():
        if name in _gone and name not in own:
            continue
        if panel.STORE_BY_VOICE in p["ids"]:        # not to be turned on in a house (panel.py)
            continue
        s = own.pop(name, None)
        # taken away here, but in OpenVoiceOS' container until that is made anew (skills.remove)
        if s is None and p.get("folder"):
            continue
        out.append({"package": p["name"], "version": p["version"], "summary": p["summary"], "ids": p["ids"],
                    "from": ("github" if s.get("github") else "own") if s else "hand" if name in by_hand else "house",
                    "state": _state(name, p["ids"], off, running), **({"new": True} if name in new else {}), **_made(s)})
    for name, s in own.items():
        out.append({"package": s["name"], "version": "", "summary": "", "ids": [s["skill_id"]] if s["skill_id"] else [],
                    "from": "github" if s.get("github") else "own",
                    "state": "failed" if name in left_out else "coming", **_made(s)})
    for name, i in by_hand.items():
        if i.get("state") == "failed" and name not in here:
            out.append({"package": i["name"], "version": i.get("version") or "", "summary": "", "ids": [],
                        "from": "hand", "state": "failed"})
    return sorted(out, key=lambda s: s["package"].lower())


def _made(s) -> dict:
    """What is known of a skill made here: the name and words it was given, and that it can be opened in Blocks."""
    if not s:
        return {}
    return {"title": s["title"], "summary": s["description"], "edit": bool(s.get("blocks") or s.get("github"))}


def _one(package: str) -> dict | None:
    return next((s for s in everything() if kept.canon(s["package"]) == kept.canon(package)), None)


def turn(package: str, on: bool) -> bool:
    """On or off: the blacklist, for the next start, and OpenVoiceOS told on the bus, for now. One that was off
    when OpenVoiceOS started isn't loaded, and it reads the blacklist only then: it is started again."""
    s = _one(package)
    if s is None or not s["ids"] or (on and panel.STORE_BY_VOICE in s["ids"]):
        return False
    for i in s["ids"]:
        skills._blacklist(i, not on)
    running = terminal.ask("skillmanager.list", answer="mycroft.skills.list")
    for i in s["ids"]:
        if i in (running or {}):
            terminal.ask("skillmanager.activate" if on else "skillmanager.deactivate", {"skill": i}, timeout=8)
        elif on and running is not None:
            _starting[kept.canon(s["package"])] = time.time()
            house.restart_ovos()
            break
    LOG.info("%s turned %s", s["package"], "on" if on else "off")
    return True


async def remove(package: str, loop) -> bool:
    s = await loop.run_in_executor(None, _one, package)
    if s is None or s["from"] == "house":
        return False
    if s["from"] in ("own", "github"):
        return await loop.run_in_executor(None, skills.remove, s["package"])
    if s["state"] == "failed":
        return kept.forget(settings.OVOS_CONFIG, s["package"])
    lines = []
    if not await asks.job("/api/plugins/uninstall", s["package"], lines):
        LOG.warning("%s could not be removed: %s", s["package"], " / ".join(map(str, lines[-3:])))
        return False
    _gone[kept.canon(s["package"])] = time.time()
    for i in s["ids"]:
        skills._blacklist(i, False)     # fetched again, it is on
    return True

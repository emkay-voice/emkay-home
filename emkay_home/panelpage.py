"""The house's own pages of its control panel.

The panel draws them from emkay_home's controlpanel.json and the pages it
names in "pages" (controlpanel-house.json, -skills, -guardian, …), and asks
over OpenVoiceOS' message bus; this answers, with the same code the house
page uses. So each part of the house exists once, and the panel, the house
page and an Emkay's ⚙ all show the same. Every message starts with BUS:

    The house (controlpanel-house.json)
    house.status                     -> how the house is: the first problem, or none; Emkays, speech, Guardian
    house.emkay / house.blocks {"host"} -> {"url"}: Emkay, and Emkay Blocks for a new skill (opened)

    The Emkays in the house (controlpanel.json)
    devices                          -> {"items": [{"id", "name", "status", "last_seen", "how", ...}]}
    pair   {"host"}                  -> {"url", "seconds", "minutes"}   (drawn as a QR code)
    device.rename {"id", "name"}
    device.remove {"id"}
    device.control / .ask {"id"}     an Emkay that thinks for itself: may it control
                                     the home and change the calendar and lists, or only ask
    joins                            -> {"items": [{"ref", "name", "from"}]}: devices asking to join
    join.allow / join.refuse {"ref"}

    The house's skills (controlpanel-skills.json)
    skills.list                      -> {"items": [{"name", "title", "description", "saved"}]}
    skills.new {"host"}              -> {"url"}: Emkay Blocks, for a new skill
    skills.edit {"name", "host"}     -> {"url"}: the skill in Blocks
    skills.remove {"name"}
    skills.upload {upload, name, part, parts, data}   a zip, in parts
    skills.github {"url"}
    skills.kept                      -> {"items": [{"name", "version", "state": "ok" | "failed", "failed"}]}: installed
                                     from the store or in Emkay Terminal, and what an update left out (kept.py)
    skills.forget {"name"}           one that was left out: not tried again

    Guardian (controlpanel-guardian.json)
    guardian.status                  -> today in numbers
    guardian.hosts {"search"}        -> {"items": [{"host", "source", "count", "size", "last", "new"}]}

    Speech (controlpanel-speech.json)
    speech.status / speech.get / speech.set {"where", "voice"} / speech.voices
    speech.hears.get / .set {"who"}, speech.speaks.get / .set: the house's own, or Home Assistant's

    The house's assistant (controlpanel-assistant.json)
    assistant.status / assistant.get / assistant.set {"where", "url", "model"}

    Home Assistant (controlpanel-ha.json)
    ha.status / ha.get / ha.set {"url"}
    ha.login {"host"}                -> {"url"}: Home Assistant's own login (opened)
    ha.disconnect

    Language and place (controlpanel-lang.json)
    lang.get / lang.set {"lang", "timezone"} / lang.options / lang.zones

    The house's certificate (controlpanel-cert.json)
    cert.status                      -> {"sha256"}
    cert.link {"host"}               -> {"url"}: where a phone gets it (drawn as a QR code)

    Emkay and Blocks from the house (controlpanel-emkay.json)
    emkay.status / emkay.job / emkay.update

    Updates (controlpanel-update.json): only for someone signed in to the house (panel.may_ask)
    update.status                    -> which version, whether there is a newer one, and on an image how the update goes
    update.check, update.apply       -> on an image (image.py): the machine looks for a newer one, or puts it in

    Move the house (controlpanel-move.json)
    move.status                      -> {}
    move.open {"host"}               -> {"url"}: the house page's own page for it (shell.js, move.py), which asks for
                                     the sign-in; the file and its password never cross the bus

    About Emkay Home (controlpanel-about.json)
    about.status                     -> the house's version, what it runs
    about.panel {"host"}             -> {"url"}: the stock control panel, on its own port, behind the house's sign-in
    dev.status / dev.on / dev.off    Emkay Dev, for an hour (terminal.py)
    dev.terminal {"host"}            -> {"url"}: Emkay Terminal for the house (opened; it asks for the
                                     house's own sign-in)
    restart                          `reboot` in that terminal: OpenVoiceOS starts again

The panel asks for a change only with its access token (Caddy adds it for
whoever is signed in to the house). A failure answers {"error": <a label of
the page>}, which the panel shows in the reader's language.
"""
import asyncio
import base64
import logging
import threading
import time

from . import defaults, assistant, guardian, ha, hive, home, house, kept, people, settings, site, skills, speech, terminal

LOG = logging.getLogger("emkay-home")

BUS = "ovos.emkay_home."

#: an Emkay that thinks for itself and borrows from the house (peers.py),
#: told apart from the house's own satellites in the page's one list
PEER = "peer:"

#: the house's own event loop (tornado's): what is async in the house runs there
_LOOP = {"loop": None}


def _on_loop(coro, timeout=20):
    """Run a coroutine of the house's on its own loop, from the bus's thread."""
    loop = _LOOP["loop"]
    if loop is None:
        coro.close()
        raise RuntimeError("the house isn't running yet")
    return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)


# --- addresses the reader's browser opens -------------------------------------

def _host(host: str) -> str:
    """The name the panel was opened by, for an address the reader's browser
    reaches the house by; the house's own address on the LAN without one."""
    host = (host or "").strip()
    return house.reached_by(host) if host else house.address()


def _base(host: str) -> str:
    port = "" if settings.HTTPS_PORT == 443 else f":{settings.HTTPS_PORT}"
    return f"https://{_host(host)}{port}"


# --- the house ------------------------------------------------------------------

def house_status() -> dict:
    """How the house is, as the house page's status card says it: the first
    thing that isn't running (a label of the page), or none; and the rest
    in numbers."""
    sp = speech.current()
    sp_state = speech.status()
    a_state = assistant.status()
    h = ha.status()
    summary = home.summary()
    em = site.status()
    problem, brand = "", ""
    if sp_state.get("state") == "error":
        problem = "speech_error"
    elif a_state.get("state") in ("unreachable", "missing", "error"):
        problem = "assistant_error"
    elif h.get("connected") and h.get("state") != "ready":
        problem = "ha_waiting"
    else:
        broken = [b for b in (summary or {}).get("brands", []) if b.get("status") == "error"]
        if broken:
            problem, brand = "brand_error", broken[0].get("display_name") or ""
        elif em.get("state") == "error" or (em.get("blocks") or {}).get("state") == "error":
            problem = "emkay_error"
    # one part that can't be read (the Emkays' list while hivemind-core starts) costs its own line, not the card
    try:
        n = len(devices()["items"])
    except Exception as e:  # noqa: BLE001
        LOG.warning("the house's status: the Emkays could not be counted: %s", e)
        n = None
    g = guardian.today()
    if g["new"]:
        line, hosts = "new", ", ".join(g["new"][:3])
    elif g["requests"]:
        line, hosts = "line", len(g["hosts"])
    else:
        line, hosts = "quiet", 0
    return {"problem": problem, "brand": brand, "ok": not problem, "left_out": ", ".join(kept.missing(settings.OVOS_CONFIG)),
            "emkays": "" if n is None else "none" if n == 0 else "one" if n == 1 else "many", "n": n,
            "speech": "speech_house" if sp["where"] == "house" else "speech_devices",
            "ha": bool(h.get("connected")),
            "guardian": line, "requests": g["requests"], "hosts": hosts}


def front() -> dict:
    """What the tiles of the house page's front say (shell.js): each part of the house in a line. It waits
    for OpenVoiceOS on the bus, so it is asked in a thread."""
    g = guardian.today()
    checked = kept.fits(settings.OVOS_CONFIG)
    the_home = home.summary() or {}
    a = assistant.current()
    there = terminal.ask("skillmanager.list", answer="mycroft.skills.list")
    return {"house": house_status(), "places": len(g["hosts"]),
            "skills": len(there) if there else None, "new": len(set(defaults.new()) & set(kept.here(settings.OVOS_CONFIG))),
            "fits": sum(1 for p in (checked.get("packages") or {}).values() if p.get("fits")) if checked else None,
            "devices": the_home.get("devices", 0), "rooms": the_home.get("rooms", 0),
            # the hubs and brands the home can use, Home Assistant among them (ovos-PHAL-plugin-home)
            "hubs": sorted(({"id": b["name"], "name": b["display_name"], "status": b["status"],
                             "on": b["paired"] or b["status"] in ("ok", "error"), "pairs": b.get("pairs", False),
                             "needs": b.get("settings", []), "hosts": b.get("hosts", [])} for b in the_home.get("brands", [])),
                           key=lambda b: b["name"].lower()),
            "assistant": (assistant.status().get("model") or a["model"] or "") if a["where"] == "server" else ""}


def open_emkay(host: str) -> dict:
    return {"url": site.emkay_url(_host(host))}


def open_blocks(host: str) -> dict:
    if not (site.status().get("blocks") or {}).get("installed"):
        return {"error": "emkay-home.err.no_blocks"}
    return {"url": f"{_base(host)}/blocks/?new"}


# --- the Emkays in the house ---------------------------------------------------

def devices() -> dict:
    """Every Emkay of the house in one list: those that think in the house
    (hive.py) and those that think for themselves and borrow from it
    (peers.py), as on the house page."""
    from . import peers
    items = []
    for c in hive.list_clients():
        items.append({"id": c["id"], "name": c["name"], "peer": False, "how": "house",
                      "status": "seen" if c.get("last_seen") else "never",
                      "last_seen": c.get("last_seen")})
    for e in peers.emkays():
        items.append({"id": PEER + e["id"], "name": e["name"], "peer": True,
                      "how": "control" if e["control"] else "ask",
                      "status": "online" if e["online"] else "offline", "last_seen": None,
                      "may_control": not e["control"], "may_ask": e["control"]})
    return {"items": sorted(items, key=lambda c: c["name"].lower())}


def permit(cid: str, control: bool) -> dict:
    """May an Emkay that thinks for itself control the home and change the calendar and lists, or only ask?"""
    from . import peers
    cid = str(cid or "")
    if not cid.startswith(PEER) or not peers.permit(cid[len(PEER):], control):
        return {"error": "emkay-home.err.gone"}
    return {"ok": True}


def pair(host: str) -> dict:
    from .app import new_invite
    inv = new_invite("", _host(host))
    return {"url": inv["url"], "seconds": inv["seconds"], "minutes": max(1, inv["seconds"] // 60)}


def rename(cid: str, name: str) -> dict:
    name = str(name or "").strip()[:40]
    if not name:
        return {"error": "emkay-home.err.name"}
    if not hive.rename_client(cid, name):
        return {"error": "emkay-home.err.gone"}
    return {"ok": True}


def remove(cid: str) -> dict:
    """An Emkay out of the house – both ways, when it is known as one that thinks for itself and in the house."""
    cid = str(cid or "")
    from . import emkays
    other = emkays.twin(cid)
    done = _remove(cid)
    if done and other:
        _remove(other)
    return {"ok": True} if done else {"error": "emkay-home.err.gone"}


def _remove(cid: str) -> bool:
    if cid.startswith(PEER):
        from . import peers
        done = peers.remove(cid[len(PEER):])
        if done:
            people.forget(cid)
    else:
        device = hive.devices().get(cid)
        done = hive.delete_client(cid)
        if done:
            people.forget(device)
            ha.forget(cid)          # its device in Home Assistant goes too, as on the house page
    if done:
        from . import emkays
        emkays.forget(cid)
    return bool(done)


def joins() -> dict:
    """Devices on the network asking to be one of the house's Emkays (a Mark II,
    a Raspberry Pi with Emkay's image); someone signed in lets them in, or not."""
    from .app import JOINS, _prune
    _prune()
    return {"items": [{"ref": j["ref"], "name": j["name"], "from": " · ".join(x for x in (j["model"], j["ip"]) if x)}
                      for j in JOINS.values() if j["state"] == "waiting"]}


def join(ref: str, allow: bool) -> dict:
    from .app import JOINS, pairing_link
    j = next((j for j in JOINS.values() if j["ref"] == ref and j["state"] == "waiting"), None)
    if j is None:
        return {"error": "emkay-home.err.join_gone"}
    if allow:
        j["url"] = _on_loop(pairing_link(j["host"], j["name"]))
        j["state"] = "allowed"
    else:
        j["state"] = "refused"
    return {"ok": True}


# --- the house's own skills -------------------------------------------------------

def skills_list() -> dict:
    return {"items": [{k: s.get(k) for k in ("name", "title", "description", "saved")} for s in skills.all_skills()]}


def skill_edit(name: str, host: str) -> dict:
    found = next((s for s in skills.all_skills() if s["name"] == name), None)
    if found is None:
        return {"error": "emkay-home.err.skill_gone"}
    if not (site.status().get("blocks") or {}).get("installed"):
        return {"error": "emkay-home.err.no_blocks"}
    from urllib.parse import quote
    # from GitHub: Blocks opens it from there, as the store's "Open in Emkay Blocks"
    q = f"open={quote(found['github'], safe='')}" if found.get("github") else f"house={quote(name, safe='')}"
    return {"url": f"{_base(host)}/blocks/?{q}"}


def skill_remove(name: str) -> dict:
    return {"ok": True} if skills.remove(str(name or "")) else {"error": "emkay-home.err.skill_gone"}


def _added(work) -> dict:
    try:
        sk = work()
    except skills.SkillError as e:
        return {"error": f"emkay-home.err.skill.{e}" if str(e) in ("zip", "size", "github") else "emkay-home.err.skill"}
    return {"ok": True, "title": sk.get("title")}


def skill_github(url: str) -> dict:
    return _added(lambda: skills.from_github(url))


#: an upload in parts: its id -> {"parts": [...], "name", "t"}
_UPLOADS: dict = {}


def skill_upload(data: dict) -> dict:
    """A skill as a zip, in parts of 512 KB (the panel's upload block); the
    answer to the last part is the answer."""
    now = time.time()
    for k, u in list(_UPLOADS.items()):
        if now - u["t"] > 600:
            _UPLOADS.pop(k, None)
    uid, part, parts = str(data.get("upload", "")), int(data.get("part", 0)), int(data.get("parts", 1))
    if not uid or not 0 <= part < parts <= 64:
        return {"error": "emkay-home.err.skill.zip"}
    u = _UPLOADS.setdefault(uid, {"parts": [None] * parts, "name": str(data.get("name", "")), "t": now})
    try:
        u["parts"][part] = base64.b64decode(data.get("data") or "")
    except (ValueError, IndexError):
        _UPLOADS.pop(uid, None)
        return {"error": "emkay-home.err.skill.zip"}
    if any(p is None for p in u["parts"]):
        return {"ok": True, "part": part}
    _UPLOADS.pop(uid, None)
    return _added(lambda: skills.from_zip(b"".join(u["parts"]), u["name"]))


def skills_kept() -> dict:
    data = kept.load(settings.OVOS_CONFIG)
    items = [{"name": i["name"], "version": i.get("version") or "", "state": i.get("state"), "failed": i.get("state") == "failed"}
             for i in data["items"]]
    # a line of skills.list that didn't fit: the house's or one of its own skills; removed above, not forgotten here
    items += [{"name": i["name"], "version": "", "state": "failed", "failed": False} for i in data["house"]]
    return {"items": sorted(items, key=lambda i: (i["state"] != "failed", i["name"].lower()))}


def skill_forget(name: str) -> dict:
    return {"ok": True} if kept.forget(settings.OVOS_CONFIG, str(name or "")) else {"error": "emkay-home.err.skill_gone"}


# --- Guardian: what the house sent out today -----------------------------------------

def _size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{round(n / 1024)} kB"
    return f"{n / 1024 / 1024:.1f} MB"


def guardian_status() -> dict:
    g = guardian.today()
    return {"logging": g["logging"], "requests": g["requests"], "hosts": len(g["hosts"]),
            "new": len(g["new"]), "new_hosts": ", ".join(g["new"][:5])}


def guardian_hosts(search: str = "") -> dict:
    search = str(search or "").strip().lower()
    rows = []
    for h in guardian.today()["hosts"]:
        source = h.get("service") or ", ".join(h.get("who") or [])
        if search and search not in h["host"].lower() and search not in source.lower():
            continue
        rows.append({"host": h["host"], "source": source, "count": h["count"], "size": _size(h["bytes"]),
                     "failed": h["failed"], "last": h["last"] / 1000, "new": h["new"]})
    return {"items": rows}


# --- speech: on the devices, or in the house ----------------------------------------

def speech_status() -> dict:
    s = speech.current()
    hw = s["hardware"]
    wrong = speech.measured(house.load_state().get("lang")) if s["ha"]["hears"] else None
    return {"state": speech.status()["state"], "hears": s["hears"], "cores": hw["cores"],
            "own": not s["by_ha"]["hears"], "ha": s["by_ha"]["hears"],
            "measured": wrong is not None and s["where"] == "house",
            "own_wrong": wrong and wrong[0], "ha_wrong": wrong and wrong[1],
            "mem": hw.get("mem_gb") or "?", "gpu": "yes" if hw.get("gpu") else "",
            "suggested": "house" if s["suggested"]["where"] == "house" else "phones"}


def speech_get() -> dict:
    s = speech.current()
    return {"where": s["where"], "voice": s["voice"] or ""}


def speech_by(what: str) -> dict:
    """Who hears, or speaks: a card that is there only when Home Assistant's can."""
    s = speech.current()
    return {"who": "ha" if s["by_ha"][what] else "own",
            "there": s["where"] == "house" and (s["ha"][what] or s["by_ha"][what])}


def speech_set_by(what: str, who: str) -> dict:
    try:
        speech.choose_by(what, who)
    except ValueError:
        return {"error": "emkay-home.err.speech_ha"}
    return {"ok": True}


def speech_voices() -> dict:
    return {"items": [{"value": v["id"], "label": v["name"]} for v in speech.current()["voices"]]}


def speech_set(where: str, voice: str) -> dict:
    try:
        speech.choose(where, None, voice or None)
    except ValueError:
        return {"error": "emkay-home.err.speech"}
    return {"ok": True}


# --- the house's assistant: off, or a model server --------------------------------

def assistant_status() -> dict:
    a = assistant.current()
    st = assistant.status()
    hw = a["hardware"]
    return {"state": st["state"], "model": st.get("model") or a["model"], "on": a["where"] == "server",
            "found": "yes" if a["ollama_here"] else "no", "models": ", ".join(a["models"]), "suggested": a["suggested"],
            "cores": hw["cores"], "mem": hw.get("mem_gb") or "?", "gpu": "yes" if hw.get("gpu") else ""}


def assistant_get() -> dict:
    a = assistant.current()
    return {"where": a["where"] if a["where"] == "server" else "off", "url": a["url"],
            "model": a["model"] or a["suggested"]}


def assistant_set(where: str, url: str, model: str) -> dict:
    try:
        assistant.choose(where or "off", url or "", model or "")
    except ValueError:
        return {"error": "emkay-home.err.assistant"}
    return {"ok": True}


# --- Home Assistant -------------------------------------------------------------

def ha_status() -> dict:
    s = ha.status()
    state = "not_connected" if not s["connected"] else {"ready": "connected", "pending": "pending"}.get(
        s["state"], "connecting")
    return {"state": state, "url": s.get("url") or "", "connected": s["connected"],
            "can_login": bool(s.get("url")) and not s["connected"]}


def ha_get() -> dict:
    return {"url": ha.status().get("url") or ""}


def ha_set(url: str) -> dict:
    try:
        ha.set_url(url)
    except ValueError:
        return {"error": "emkay-home.err.ha_url"}
    return {"ok": True}


def ha_login(host: str) -> dict:
    url = ha.status().get("url")
    if not url:
        return {"error": "emkay-home.err.ha_url"}
    return {"url": ha.login_url(url, _base(host))}


def ha_disconnect() -> dict:
    async def go():
        await ha.disconnect()
        await home.restart()            # and leaves the home
    _on_loop(go())
    return {"ok": True}


# --- language and place ----------------------------------------------------------

def lang_get() -> dict:
    return {"lang": house.load_state().get("lang") or "en-us", "timezone": house.location_tz() or ""}


def lang_options() -> dict:
    return {"items": [{"value": k, "label": v} for k, v in settings.LANGS.items()]}


def lang_zones() -> dict:
    from zoneinfo import available_timezones
    zones = sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/")))
    return {"items": [{"value": z, "label": z.replace("_", " ")} for z in zones]}


def lang_set(lang: str, timezone: str) -> dict:
    st = house.load_state()
    if lang and lang != st.get("lang"):
        if lang not in settings.LANGS:
            return {"error": "emkay-home.err.lang"}
        st["lang"] = lang
        house.save_state(st)
        house.set_ovos_lang(lang)
        speech.lang_changed()
    if timezone and timezone != house.location_tz():
        try:
            house.set_location(timezone)
        except ValueError:
            return {"error": "emkay-home.err.timezone"}
    return {"ok": True}


# --- the house's certificate ---------------------------------------------------------

def cert_status() -> dict:
    pem = house.ca_pem()
    return {"sha256": house.ca_fingerprint(pem) if pem else ""}


def cert_link(host: str) -> dict:
    # over http: a phone that doesn't trust the house yet gets it too
    port = "" if settings.HTTP_PORT == 80 else f":{settings.HTTP_PORT}"
    return {"url": f"http://{_host(host)}{port}/ca.crt"}


# --- Emkay and Blocks, served from the house ---------------------------------------------

BUSY = ("checking", "downloading", "unpacking")


def emkay_status() -> dict:
    s = site.status()
    b, bl = s.get("installed") or {}, s.get("blocks") or {}
    blb = bl.get("installed") or {}
    return {"mode": s["mode"], "state": "url" if s["mode"] == "url" else ("serving" if b else "none"),
            "version": b.get("version") or "", "build": b.get("build") or "",
            "commit": str(b.get("commit") or "")[:12], "url": site.emkay_url(_host("")),
            "blocks": "serving" if blb else "", "blocks_build": blb.get("build") or "",
            "blocks_commit": str(blb.get("commit") or "")[:7],
            "error": s.get("error") or bl.get("error") or "",
            "can_update": s["mode"] == "house" and s.get("state") not in BUSY and bl.get("state") not in BUSY}


def emkay_job() -> dict:
    """Fetching a newer Emkay or Blocks, as the panel's job block shows a task."""
    s = site.status()
    bl = s.get("blocks") or {}
    for what, st in (("emkay", s), ("blocks", bl)):
        if st.get("state") in BUSY:
            pct = st.get("progress")
            return {"state": "running", "text": f"emkay-home.job.{what}.{st['state']}",
                    "progress": None if pct is None else round(pct * 100)}
    if s.get("state") == "error" or bl.get("state") == "error":
        return {"state": "failed", "text": "emkay-home.job.failed",
                "lines": [x for x in (s.get("error"), bl.get("error")) if x]}
    return {"state": "idle"}


def emkay_update() -> dict:
    if site.status()["mode"] != "house":
        return {"error": "emkay-home.err.emkay_url"}
    loop = _LOOP["loop"]
    if loop is None:
        return {"error": "emkay-home.err.failed"}
    asyncio.run_coroutine_threadsafe(site.update(force=True), loop)
    return {"ok": True}


# --- About Emkay Home, and Emkay Dev ------------------------------------------------

def about_status() -> dict:
    from importlib import metadata

    from . import about, image, waking
    there = image.status()
    try:
        the_home = metadata.version("ovos-PHAL-plugin-home")
    except metadata.PackageNotFoundError:
        the_home = ""
    skills_there = terminal.ask("skillmanager.list", answer="mycroft.skills.list")
    return {"version": about.version(), "newer": not there["image"] and about.newer(), "newer_app": about.app()["newer"],
            "newer_image": bool(there.get("can_update")), "home": the_home,
            "ovos": "ready" if skills_there and waking.awake() else "waiting", "skills": len(skills_there or {}),
            "speech": "speech_house" if speech.current()["where"] == "house" else "speech_devices"}


def update_status() -> dict:
    from . import about, image
    there = image.status()
    if there["image"]:
        return there
    newer, newer_app = about.newer(), about.app()["newer"]
    return {**there, "name": about.version(), "newer": newer and not newer_app, "newer_app": newer_app,
            "newest": not newer and not newer_app}


def update_ask(what: str) -> dict:
    from . import image
    return image.ask(what)


def about_panel(host: str) -> dict:
    return {"url": f"https://{_host(host)}:{settings.PANEL_PORT}/"}


def dev_status() -> dict:
    until = terminal.until()
    return {"on": bool(until), "until": until}


def dev_turn(on: bool) -> dict:
    terminal.turn(on)
    LOG.info("Emkay Dev turned %s", "on" if on else "off")
    return {"ok": True}


def dev_terminal(host: str) -> dict:
    if not terminal.on():
        return {"error": "emkay-home.err.dev_off"}
    return {"url": f"{_base(host)}/terminal"}


def restart() -> dict:
    if not terminal.on():       # only the terminal asks for it
        return {"error": "emkay-home.err.dev_off"}
    house.restart_ovos()
    return {"ok": True}


# --- the bus --------------------------------------------------------------------

def _answer(bus, message, work):
    try:
        out = work()
    except Exception as e:  # noqa: BLE001 - the page says it went wrong
        LOG.warning("control panel page: %s failed: %s", message.msg_type, e)
        out = {"error": "emkay-home.err.failed"}
    bus.emit(message.response(out))


def handlers() -> dict:
    """Each of the pages' messages (without BUS) -> what answers it, given the message's data."""
    def g(d, k):
        return d.get(k) or ""
    return {
        "house.status": lambda d: house_status(),
        "house.emkay": lambda d: open_emkay(g(d, "host")),
        "house.blocks": lambda d: open_blocks(g(d, "host")),
        "devices": lambda d: devices(),
        "pair": lambda d: pair(g(d, "host")),
        "device.rename": lambda d: rename(d.get("id"), d.get("name")),
        "device.remove": lambda d: remove(d.get("id")),
        "device.control": lambda d: permit(d.get("id"), True),
        "device.ask": lambda d: permit(d.get("id"), False),
        "joins": lambda d: joins(),
        "join.allow": lambda d: join(g(d, "ref"), True),
        "join.refuse": lambda d: join(g(d, "ref"), False),
        "skills.list": lambda d: skills_list(),
        "skills.new": lambda d: open_blocks(g(d, "host")),
        "skills.edit": lambda d: skill_edit(g(d, "name"), g(d, "host")),
        "skills.remove": lambda d: skill_remove(g(d, "name")),
        "skills.upload": skill_upload,
        "skills.github": lambda d: skill_github(g(d, "url")),
        "skills.kept": lambda d: skills_kept(),
        "skills.forget": lambda d: skill_forget(g(d, "name")),
        "guardian.status": lambda d: guardian_status(),
        "guardian.hosts": lambda d: guardian_hosts(g(d, "search")),
        "speech.status": lambda d: speech_status(),
        "speech.get": lambda d: speech_get(),
        "speech.hears.get": lambda d: speech_by("hears"),
        "speech.hears.set": lambda d: speech_set_by("hears", g(d, "who")),
        "speech.speaks.get": lambda d: speech_by("speaks"),
        "speech.speaks.set": lambda d: speech_set_by("speaks", g(d, "who")),
        "speech.voices": lambda d: speech_voices(),
        "speech.set": lambda d: speech_set(g(d, "where"), g(d, "voice")),
        "assistant.status": lambda d: assistant_status(),
        "assistant.get": lambda d: assistant_get(),
        "assistant.set": lambda d: assistant_set(g(d, "where"), g(d, "url"), g(d, "model")),
        "ha.status": lambda d: ha_status(),
        "ha.get": lambda d: ha_get(),
        "ha.set": lambda d: ha_set(g(d, "url")),
        "ha.login": lambda d: ha_login(g(d, "host")),
        "ha.disconnect": lambda d: ha_disconnect(),
        "lang.get": lambda d: lang_get(),
        "lang.options": lambda d: lang_options(),
        "lang.zones": lambda d: lang_zones(),
        "lang.set": lambda d: lang_set(g(d, "lang"), g(d, "timezone")),
        "cert.status": lambda d: cert_status(),
        "cert.link": lambda d: cert_link(g(d, "host")),
        "emkay.status": lambda d: emkay_status(),
        "emkay.job": lambda d: emkay_job(),
        "emkay.update": lambda d: emkay_update(),
        "update.status": lambda d: update_status(),
        "update.check": lambda d: update_ask("check"),
        "update.apply": lambda d: update_ask("apply"),
        "about.status": lambda d: about_status(),
        "move.status": lambda d: {},
        "move.open": lambda d: {"url": f"{_base(g(d, 'host'))}/#/move"},
        "about.panel": lambda d: about_panel(g(d, "host")),
        "dev.status": lambda d: dev_status(),
        "dev.on": lambda d: dev_turn(True),
        "dev.off": lambda d: dev_turn(False),
        "dev.terminal": lambda d: dev_terminal(g(d, "host")),
        "restart": lambda d: restart(),
    }


def attach(bus) -> None:
    """Answer the pages' messages on ``bus``."""
    for name, fn in handlers().items():
        bus.on(BUS + name, lambda m, fn=fn: _answer(bus, m, lambda: fn(m.data or {})))
    terminal.attach(bus)


def start() -> None:
    """Connect to the house's OpenVoiceOS bus and answer the pages, in a
    thread of its own; the house runs on without it (the pages then say
    nobody answered). Called from the house's own loop, which async work
    runs on."""
    try:
        _LOOP["loop"] = asyncio.get_running_loop()
    except RuntimeError:
        _LOOP["loop"] = None

    def run():
        try:
            from ovos_bus_client import MessageBusClient
            bus = MessageBusClient(host=settings.BUS_HOST, port=settings.BUS_PORT)
            attach(bus)
            bus.run_in_thread()
            if bus.connected_event.wait(60):
                LOG.info("the control panel's house pages answer on the bus")
        except Exception as e:  # noqa: BLE001
            LOG.warning("the control panel's house pages are not answered: %s", e)
    threading.Thread(target=run, name="panel-page", daemon=True).start()

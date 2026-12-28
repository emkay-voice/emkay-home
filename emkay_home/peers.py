"""The house lends its home to Emkays that think for themselves (#55).

Every Emkay can be a satellite of the house, with the house as its brain
(hive.py). With ovos-PHAL-plugin-peers there is another way: an Emkay keeps
its own brain – it hears, understands and answers by itself – and only
*borrows* from the house what a browser can't do: the home, with every brand
in it (home.py). "Turn off the light in the living room" said to the tablet
in the bedroom: the tablet understands it, and only the command and its
answer cross to the house, over WebRTC on the LAN, with no STUN server.

**The house is its own meeting place.** Peers' devices find each other
through sealed files in a storage; for the house that storage is the house
itself: the files are in DATA/peers-store, the house's peers reads them as a
folder, and the Emkays reach the same files over https at
``/peers-store/`` (a small part of WebDAV, app.PeersStore) – the address and
certificate they already trust from being added to the house. No GitHub, no
Nextcloud, no account, nothing outside the house. An Emkay on the work PC
can't reach it, and doesn't need to: peers lends on the LAN only, and My
Emkay (sync) is for the work PC.

The house's group is made the first time the house starts; an Emkay joins it
through "Add an Emkay" (pair.js asks "where should I think?" – here: it
borrows from the house; in the house: it is a satellite). The house decides
per Emkay whether it may control the home or only ask (the house page).

Peers runs here, on the house's bus, like the home. What it keeps – the
house's secret, what each Emkay may do – is in DATA/peers, only readable here.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import time

from . import kept, settings

LOG = logging.getLogger("emkay-home")
_peers = {"plugin": None, "bus": None}
#: where the house's group meets: the house's peers reads it as a folder,
#: the Emkays as https://<house>/peers-store/ (app.PeersStore)
STORE = settings.DATA / "peers-store"
STORE_USER = "emkay"
CODE_PREFIX = "OVOS-PEERS-HOUSE-1:"
#: in ovos_core, not here: kept.py says whether it is
BUILD_BUDDY = "ovos-skill-build-buddy"
RADIO = "ovos-skill-radio"
TELEVISION = "ovos-skill-tv"
#: an Emkay that is in the house already, and wants to think in it: it gets its key here (think_in_house)
THINK = "ovos.emkay_home.think"


def config() -> dict:
    """What the house lends: the home, the family's calendar and lists
    (calendars.py; alongside each Emkay's own), its music (media.py) and its
    speakers (speakers.py), who is home and the internet (netscan.py: asking
    only, and the events of someone coming home or leaving and of the internet
    going – a browser can't look at the network), and its assistant once it is
    turned on (assistant.py) – off until then, so nothing is offered that
    isn't there."""
    from . import assistant, people
    offer, groups = ["ovos.home"], {"ovos.home": ["read", "control"]}
    if _has_calendar():
        offer += ["ovos.calendar", "ovos.lists"]
        groups.update({"ovos.calendar": ["read", "control"], "ovos.lists": ["read", "control"]})
    if _has("ovos_phal_plugin_media_lender"):
        offer.append("ovos.media")
        groups["ovos.media"] = ["read"]
    if _has("ovos_phal_plugin_media_output") and not settings.CLOUD:      # speakers.py
        offer.append("ovos.media.output")
        groups["ovos.media.output"] = ["read", "control"]
    if _has("ovos_phal_plugin_network_scanner") and not settings.CLOUD:   # netscan.py
        offer += ["ovos.netscan", "ovos.presence", "ovos.internet"]
        groups.update({"ovos.netscan": ["read"], "ovos.presence": ["read"], "ovos.internet": ["read"]})
    if BUILD_BUDDY in kept.here(settings.OVOS_CONFIG):
        # LEGO's and IKEA's instructions, which a web page may not read
        offer.append("ovos.build_buddy")
        groups["ovos.build_buddy"] = ["read"]
    if RADIO in kept.here(settings.OVOS_CONFIG):
        # the broadcasters' programmes, which a web page may not read either
        offer.append("ovos.radio.guide")
        groups["ovos.radio.guide"] = ["read"]
    if TELEVISION in kept.here(settings.OVOS_CONFIG):
        # the channels turned on in the house, and what is on them; terms accepted here cover what is lent
        offer.append("ovos.tv.guide")
        groups["ovos.tv.guide"] = ["read"]
    if people.there():
        # who uses the house (people.py), so an Emkay that thinks for itself understands "it's Emma now" too
        offer.append("ovos.people.house")
        groups["ovos.people.house"] = ["read", "control"]
    if assistant.on():
        offer.append("ovos.persona")
        groups["ovos.persona"] = ["read"]
    offer.append(THINK)
    # a satellite can turn on the lights: only for those that may already
    groups[THINK] = ["control"]
    return {"offer": offer, "offer_groups": groups,
            "custom_offers": [{"ns": THINK, "title": "Think in the house", "requests": {"control": [f"{THINK}.house"]}, "timeout": 30}]}


def _has(module: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(module) is not None


def _has_calendar() -> bool:
    return _has("ovos_phal_plugin_calendar")


async def follow_skills(seconds=30) -> None:
    """A skill that others may borrow from came or went in ovos_core: lend it, or stop."""
    while True:
        await asyncio.sleep(seconds)
        plugin = _peers["plugin"]
        if plugin is not None and plugin.config.get("offer") != config()["offer"]:
            lend_again()


def lend_again() -> None:
    """What the house lends changed (the assistant on or off, a skill came or went): tell the Emkays."""
    plugin = _peers["plugin"]
    if plugin is None:
        return
    plugin.config.update(config())
    plugin.exchange.set_offers(plugin._offers())


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_phal_plugin_peers import PeersPlugin
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    state = settings.DATA / "peers"
    # no My Emkay in the house: a sync state that is never there
    plugin = PeersPlugin(bus=bus, config=config(), state=state, sync_file=state / "no-my-emkay.json")
    _peers.update(plugin=plugin, bus=bus)
    if settings.CLOUD:
        answer_strangers(plugin.connector)
    ensure_house(plugin)
    tidy_store(plugin)
    use_house_pairing(plugin, bus)
    bus.on(f"{THINK}.house", lambda m: think_in_house(bus, m))
    use_rooms(plugin.exchange)


def answer_strangers(connector) -> None:
    """In the cloud an Emkay is behind its own router, and what it says of where it is leads nowhere from here. That
    is all right: the house has a public address, so the Emkay finds the house, and the house answers where the
    knock came from. But a browser that may not use the microphone gives only a made-up name ("….local") that can't
    be looked up here, and with no address at all aiortc gives up before anyone has knocked. So such a name becomes
    an address that is nobody's (192.0.2.1, RFC 5737)."""
    if connector is None:
        return

    def somewhere(sdp):
        return re.sub(r"(a=candidate:(?:\S+ ){4})[\w-]+\.local\b", r"\g<1>192.0.2.1", sdp)
    answer, accept = connector.answer, connector.accept
    connector.answer = lambda device, sdp: answer(device, somewhere(sdp))
    connector.accept = lambda device, sdp: accept(device, somewhere(sdp))


def use_rooms(exchange) -> None:
    """What an Emkay that thinks for itself asks of the home comes from where it stands (emkays.py). It doesn't know
    the room itself, and says "unknown"; one that was given a site of its own keeps it."""
    from . import emkays
    ask = exchange._lender_request

    def asked(link, frame):
        message = frame.get("message")
        if isinstance(message, dict) and str(message.get("type") or "").startswith("ovos.home."):
            site = emkays.site_of(emkays.PEER + link.device)
            data, context = dict(message.get("data") or {}), dict(message.get("context") or {})
            session = dict(context.get("session") or {})
            if str(session.get("site_id") or "") in emkays.NOWHERE:
                session["site_id"] = site
            if "site_id" in data and str(data["site_id"] or "") in emkays.NOWHERE:
                data["site_id"] = session["site_id"]
            frame = {**frame, "message": {**message, "data": data, "context": {**context, "session": session}}}
        return ask(link, frame)
    exchange._lender_request = asked


def use_house_pairing(plugin, bus) -> None:
    """The control panel's page "Shared between devices" shows the house's
    code as a QR code. In the house that is the house's own way in – the
    pairing link of "Add an Emkay", which asks where Emkay should think and
    carries the code that works from a phone (the house as the meeting place,
    over https) – not the house's own folder code. As a link it can also be
    opened or copied on a PC with no camera."""
    bus.remove("ovos.peers.house.pair", plugin.handle_house_pair)

    def pair(message):
        from . import app, house
        host = str((message.data or {}).get("host") or "")
        if not host or house.is_loopback(host):
            host = house.address()
        inv = app.new_invite("", host)
        bus.emit(message.response({"code": inv["url"], "seconds": inv["seconds"]}))
    bus.on("ovos.peers.house.pair", pair)


def think_in_house(bus, message) -> None:
    """An Emkay that thinks for itself gets what it needs to think in the house: the link it would have had from
    "Add an Emkay" (app.pairing_link), over the connection it has here already. So where it thinks is one tap."""
    device = ((message.context or {}).get("peers") or {}).get("from")
    e = next((e for e in emkays() if e["id"] == device), None)
    if e is None or _peers.get("loop") is None:
        return                      # not over peers, or one that was taken out of the house

    async def link():
        from . import app, emkays as here, house, people
        host = str((message.data or {}).get("host") or "")
        host = host if house.is_ours(host) else house.address()
        url, cid = await app.move_in(host, e["name"])
        # the same Emkay as before: its place, and whose it is, go with it
        await asyncio.get_running_loop().run_in_executor(None, lambda: (here.pair_up(device, cid), people.follow(here.PEER + device, cid)))
        return url

    def done(future):
        try:
            answer = {"ok": True, "url": future.result()}
        except Exception as error:  # noqa: BLE001 - it stays where it is
            LOG.warning("%s could not start thinking in the house: %s", e["name"], error)
            answer = {"ok": False, "error": {"code": "failed"}}
        bus.emit(message.response(answer))
    asyncio.run_coroutine_threadsafe(link(), _peers["loop"]).add_done_callback(done)


def ensure_house(plugin) -> None:
    """The house's group, meeting in the house itself – made once."""
    house = plugin.state.get("house") or {}
    if house.get("secret") and (house.get("storage") or {}).get("type") == "folder":
        return
    from ovos_phal_plugin_sync import crypto
    STORE.mkdir(parents=True, exist_ok=True)
    plugin._use_house(crypto.new_secret(), {"type": "folder", "path": str(STORE)})
    plugin._plan(0.1)
    LOG.info("the house's group is made: the house is its own meeting place")


async def start() -> None:
    """Lend the home to the house's Emkays."""
    if _peers["plugin"] is not None:
        return
    _peers["loop"] = asyncio.get_running_loop()
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        plugin = _peers["plugin"]
        LOG.info("lending the home to the house's Emkays (peers; %s)",
                 "WebRTC on the LAN" if plugin.connector is not None else "no WebRTC: aiortc is missing")
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not start peers: %s", e)


def _secret():
    plugin = _peers["plugin"]
    return ((plugin.state.get("house") or {}).get("secret")) if plugin else None


def store_password(secret: str = None) -> str:
    """The password the Emkays use for the house's meeting place: made from
    the house's secret, so it is in the join code and nowhere else."""
    secret = secret or _secret()
    if not secret:
        return ""
    raw = base64.urlsafe_b64decode(secret + "=" * (-len(secret) % 4))
    return base64.urlsafe_b64encode(hmac.new(raw, b"emkay-home peers store\x01", hashlib.sha256).digest()
                                    ).decode().rstrip("=")


def store_folder():
    """The one folder of the meeting place in use: the house group's."""
    secret = _secret()
    if not secret:
        return None
    from ovos_phal_plugin_peers.rendezvous import peers_secret
    from ovos_phal_plugin_sync import crypto
    return crypto.group_id(peers_secret(secret))


def join_code(base_url: str):
    """The code an Emkay joins the house with: the secret, and the house as
    the place to meet (base_url: https://<the house as the phone named it>)."""
    secret = _secret()
    if not secret:
        return None
    storage = {"type": "webdav", "url": f"{base_url}/peers-store", "user": STORE_USER,
               "password": store_password(secret)}
    raw = json.dumps({"s": secret, "st": storage}, separators=(",", ":"))
    return CODE_PREFIX + base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _removed(plugin) -> set:
    return set(plugin.state.get("removed") or [])


#: after "Add an Emkay" is used to think for itself: how long an Emkay that was
#: removed and connects again counts as added again (it kept the house's code)
READMIT_SECONDS = 600


def expect_emkay(name: str = "") -> None:
    """An Emkay was just added to think for itself (app.Redeem): one that was
    removed before and connects within READMIT_SECONDS is in the house again
    – the one with that name, if it was given one."""
    _peers["readmit"] = (time.time() + READMIT_SECONDS, (name or "").strip())


def _readmit(plugin, devices) -> None:
    until, name = _peers.get("readmit") or (0, "")
    gone = _removed(plugin)
    if time.time() > until or not gone:
        return
    back = [d for d in devices if d["id"] in gone and d["online"]]
    if name and any(d["name"] == name for d in back):
        back = [d for d in back if d["name"] == name]
    if not back:
        return
    with plugin.lock:
        plugin.state["removed"] = sorted(gone - {d["id"] for d in back})
        for d in back:   # as a new one: it may control the home and ask the assistant
            for ns in LENT:
                plugin.state.setdefault("permits", {}).setdefault(d["id"], {}).pop(ns, None)
        plugin._save("state.json", plugin.state)
    _peers["readmit"] = None
    LOG.info("added to the house again: %s", ", ".join(d["name"] for d in back))


def emkays() -> list:
    """The Emkays that think for themselves and borrow from the house, for the
    house page: name, connected now, and whether they may change things
    (the home, the calendar, the lists) or only ask."""
    plugin = _peers["plugin"]
    if plugin is None:
        return []
    out = []
    offer = plugin.exchange.offers.get("ovos.home")
    _readmit(plugin, plugin.exchange.status()["devices"])
    gone = _removed(plugin)
    for d in plugin.exchange.status()["devices"]:
        if d["group"] != "house" or d["id"] in gone:
            continue
        may = plugin._allowed(d["id"], offer) if offer else set()
        out.append({"id": d["id"], "name": d["name"], "online": d["online"],
                    "control": "control" in may})
    return out


#: everything the house may lend: a removed Emkay may use none of it
LENT = ("ovos.home", "ovos.persona", "ovos.calendar", "ovos.lists", "ovos.media", "ovos.media.output", "ovos.build_buddy",
        "ovos.radio.guide", "ovos.tv.guide", "ovos.people.house", THINK)


def _set_permit(plugin, device, groups, offers=("ovos.home",)):
    with plugin.lock:
        for ns in offers:
            plugin.state.setdefault("permits", {}).setdefault(device, {})[ns] = groups
        plugin._save("state.json", plugin.state)


#: what an Emkay may change, or only ask: the home, the family's calendar and
#: lists – one switch on the house page for all of them (music and the
#: assistant are only asked)
CHANGEABLE = ("ovos.home", "ovos.calendar", "ovos.lists", THINK)


def permit(device: str, control: bool) -> bool:
    """May this Emkay control the home and change the calendar and lists, or only ask?"""
    plugin = _peers["plugin"]
    if plugin is None or device not in plugin.exchange.known:
        return False
    _set_permit(plugin, device, ["read", "control"] if control else ["read"], CHANGEABLE)
    return True


def remove(device: str) -> bool:
    """Take an Emkay out of the house: it may borrow nothing any more and
    isn't listed. (It still knows the house's code; to shut it out of the
    meeting place too, the house would need a new code for everyone.)"""
    plugin = _peers["plugin"]
    if plugin is None or device not in plugin.exchange.known:
        return False
    _set_permit(plugin, device, [], LENT)
    with plugin.lock:
        plugin.state["removed"] = sorted(_removed(plugin) | {device})
        plugin._save("state.json", plugin.state)
    link = plugin.exchange.links.get(device)
    if link is not None:
        link.close()
    _forget_file(device)
    return True


#: a removed Emkay's file in the meeting place is taken away once it is this
#: old (s): it is gone, not just asleep
GONE_AFTER = 24 * 3600


def _forget_file(device: str) -> bool:
    """Take a removed Emkay's file out of the meeting place, so the other
    Emkays stop seeing it as one of the house's devices - and stop borrowing
    from it what it says it lends. If it is still running, it writes it again
    and is seen as a removed one connecting (expect_emkay)."""
    folder = store_folder()
    if not folder:
        return False
    try:
        (STORE / folder / f"{device}.sealed").unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError as e:
        LOG.warning("the meeting place: %s", e)
        return False


def tidy_store(plugin) -> None:
    """At start: the files of Emkays removed from the house that haven't
    written for a day go."""
    folder = store_folder()
    if not folder:
        return
    now = time.time()
    for device in _removed(plugin):
        f = STORE / folder / f"{device}.sealed"
        try:
            if now - f.stat().st_mtime > GONE_AFTER and _forget_file(device):
                LOG.info("the meeting place: forgot the removed Emkay %s", device)
        except OSError:
            pass


def summary():
    """For the house page: how many Emkays borrow the home, and how many are here now."""
    plugin = _peers["plugin"]
    if plugin is None:
        return None
    rows = emkays()
    return {"emkays": len(rows), "online": sum(1 for r in rows if r["online"])}

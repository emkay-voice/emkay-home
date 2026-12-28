"""The Emkays in the house, for the house page's *Emkays*: who is here now, the room each stands in, and what it may do.

An Emkay that thinks with the house is a HiveMind satellite. hivemind-core says on the bus when one connects and
leaves (`hive.client.connect` / `.disconnect`, with its key), but its way back – the peer – is only right from its
first message on: the session comes with the HELLO, after connect. Emkay sends its volume right after connecting.

Its room is the home's (ovos-PHAL-plugin-home, SPEC.md 2.1): a *site* stands in a room, and "turn off the light" is
that room's. Every Emkay has a site of its own, `emkay-<id>`, worked out from its key here and there alike, so there
is nothing to set up. One that thinks for itself is `emkay-<device>`, put on what it asks of the home (peers.py).
"""
import asyncio
import logging

from . import hive, home, house, peers

LOG = logging.getLogger("emkay-home")
PEER = "peer:"
#: what every Emkay called its site before it had one of its own, and what an OVOS says that was never told
NOWHERE = ("", "emkay", "unknown", "default")
_bus = {"bus": None}
_here = {}      # client id -> how many connections it has
_ways = {}      # a peer without its session -> client id
_early = {}     # a peer without its session -> the peer, for one heard before it was said to have come
_peer = {}      # client id -> its peer, as it last sent something
_site = {}      # client id -> the site it says it is, when that is one of its own choosing


def site_of(cid: str) -> str:
    """The site of an Emkay, by its id here (peer:<device>, or the hash of its key)."""
    cid = str(cid)
    return _site.get(cid) or f"emkay-{cid[len(PEER):] if cid.startswith(PEER) else cid}"


def _way(peer: str) -> str:
    return peer.rsplit("::", 1)[0]


def came(message) -> None:
    key, peer = (message.data or {}).get("key"), (message.data or {}).get("peer") or (message.context or {}).get("source")
    if not key:
        return
    cid = hive.client_id(key)
    _here[cid] = _here.get(cid, 0) + 1
    if isinstance(peer, str) and "::" in peer:
        _ways[_way(peer)] = cid
        if _way(peer) in _early:
            _peer[cid] = _early.pop(_way(peer))


def left(message) -> None:
    """One connection less. The bus' handlers run side by side, so one that comes again at once may be heard before
    it has left: its way back goes only with the connection it was for."""
    key, peer = (message.data or {}).get("key"), (message.data or {}).get("peer")
    if not key:
        return
    cid = hive.client_id(key)
    _here[cid] = max(0, _here.get(cid, 0) - 1)
    if not _here[cid]:
        _here.pop(cid)
    if _peer.get(cid) == peer:
        _peer.pop(cid, None)


def heard(message) -> None:
    """Something an Emkay sent: its way back, and the site it says it is."""
    context = message.context or {}
    source = context.get("source")
    cid = _ways.get(_way(source)) if isinstance(source, str) and "::" in source else None
    if cid is None:
        if isinstance(source, str) and "::" in source and len(_early) < 100:
            _early[_way(source)] = source
        return
    _peer[cid] = source
    session = context.get("session")
    site = str((session.get("site_id") if isinstance(session, dict) else "") or "")
    if site not in NOWHERE and site != site_of(cid):
        # one with a site of its own (a Mark II): its room follows it
        room = _room(site_of(cid))
        _site[cid] = site
        if room and not _room(site):
            _stand(site, room)


def whose(message) -> str:
    """The Emkay a message is about: who sent it, or – once OpenVoiceOS has turned it round – who it goes to."""
    context = message.context or {}
    for peers_ in (context.get("source"), context.get("destination")):
        for peer in peers_ if isinstance(peers_, list) else [peers_]:
            if isinstance(peer, str) and _way(peer) in _ways:
                return _ways[_way(peer)]
    return ""


def nobody() -> None:
    """hivemind-core stopped: everyone comes again."""
    for d in (_here, _ways, _early, _peer):
        d.clear()


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.on("hive.client.connect", came)
    bus.on("hive.client.disconnect", left)
    for msg_type in hive.ALLOWED:
        bus.on(msg_type, heard)
    bus.run_in_thread()
    _bus["bus"] = bus


async def start() -> None:
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("can't see which Emkays are here: %s", e)


# --- the rooms ------------------------------------------------------------------

def _room(site: str) -> str:
    plugin = home._home["plugin"]
    if plugin is None:
        return ""
    with plugin.lock:
        return plugin.home.site_room(site) or ""


def _stand(site: str, room) -> None:
    plugin = home._home["plugin"]
    with plugin.lock:
        plugin.home.update_site(site, room or None)


def rooms() -> list:
    plugin = home._home["plugin"]
    if plugin is None:
        return []
    with plugin.lock:
        return sorted(({"id": r["id"], "name": r["name"]} for r in plugin.home.rooms.values()), key=lambda r: r["name"].lower())


def put(cid: str, room: str = "", name: str = "") -> bool:
    """Stand an Emkay in a room – one the home has, a new one by its name, or none."""
    plugin = home._home["plugin"]
    if plugin is None or not known(cid):
        return False
    name = " ".join(str(name or "").split())[:40]
    if name:
        same = next((r["id"] for r in rooms() if r["name"].lower() == name.lower()), None)
        with plugin.lock:
            room = same or plugin.home.update_room(None, name=name)
    elif room and room not in {r["id"] for r in rooms()}:
        return False
    for c in filter(None, (cid, twin(cid))):
        _stand(site_of(c), room)
    return True


# --- one Emkay, two ways ----------------------------------------------------------
# An Emkay in the house can change where it thinks (peers.think_in_house), and back again. It is known here by one id
# each way, and is one Emkay on the page: the way it is here now.

def _twins() -> dict:
    """{device that thinks for itself: its id when it thinks in the house}"""
    return dict(house.load_state().get("twins") or {})


def twin(cid: str) -> str:
    """The same Emkay, the other way; "" when it only has one."""
    cid, twins = str(cid), _twins()
    if cid.startswith(PEER):
        return twins.get(cid[len(PEER):], "")
    return next((PEER + d for d, c in twins.items() if c == cid), "")


def pair_up(device: str, cid: str) -> None:
    """This Emkay thinks in the house too now, as `cid`. The key it had for that before is no use any more."""
    st, old = house.load_state(), _twins().get(device)
    house.save_state({**st, "twins": {**_twins(), device: cid}})
    room = _room(site_of(PEER + device)) if home._home["plugin"] is not None else ""
    if old and old != cid:
        hive.delete_client(old)
        forget(old)
    if room:
        _stand(site_of(cid), room)


def _once(all_: list) -> list:
    there = {e["id"]: e for e in all_}
    hidden = set()
    for device, cid in _twins().items():
        itself, inside = there.get(PEER + device), there.get(cid)
        if itself and inside:
            hidden.add(cid if itself["here"] or not (inside["here"] or inside["seen"]) else PEER + device)
    return [e for e in all_ if e["id"] not in hidden]


# --- the page -------------------------------------------------------------------

def everything() -> dict:
    """Every Emkay of the house, those that think in it and those that think for themselves, and the rooms there are."""
    code = set(house.load_state().get("code_clients", []))
    out = []
    for c in hive.list_clients():
        out.append({"id": c["id"], "name": c["name"], "how": "code" if c["id"] in code else "house",
                    "here": c["id"] in _here or c["id"] in _peer, "seen": c.get("last_seen"), "control": None,
                    "say": c["id"] in _peer and c["id"] not in code})
    talks = _talks()
    for e in peers.emkays():
        out.append({"id": PEER + e["id"], "name": e["name"], "how": "self", "here": e["online"], "seen": None,
                    "control": e["control"], "say": e["online"] and e["id"] in talks})
    from . import deliver
    off = deliver.quiet()
    for e in out:
        e["room"] = _room(site_of(e["id"]))
        e["reminders"] = e["id"] not in off
    return {"emkays": sorted(_once(out), key=lambda e: e["name"].lower()), "rooms": rooms(), "home": home._home["plugin"] is not None}


def known(cid: str) -> bool:
    cid = str(cid or "")
    if cid.startswith(PEER):
        return any(e["id"] == cid[len(PEER):] for e in peers.emkays())
    return any(c["id"] == cid for c in hive.list_clients())


def _talks() -> set:
    """Those that think for themselves and take a message (ovos-skill-intercom)."""
    plugin = peers._peers["plugin"]
    return {d for d, i in plugin.exchange.known.items() if "ovos.intercom" in (i.get("offers") or {})} if plugin else set()


def say(cid: str, text: str) -> bool:
    """Say something on one Emkay, to find out which it is."""
    from ovos_bus_client.message import Message
    bus, text = _bus["bus"], " ".join(str(text or "").split())[:200]
    if bus is None or not text:
        return False
    cid = str(cid)
    if cid.startswith(PEER):
        device = cid[len(PEER):]
        if device not in _talks():
            return False
        bus.emit(Message("ovos.intercom.message", {"text": text}, {"peers_to": device, "peers_send": "emkay-home"}))
        return True
    return _down(cid, {"utterance": text, "expect_response": False})


def _down(cid: str, data: dict, msg_type: str = "speak") -> bool:
    """A message for one Emkay that thinks in the house, and not on the house's own bus: then the house's speaker
    would say it too."""
    bus, peer = _bus["bus"], _peer.get(cid)
    if bus is None or not peer:
        return False
    from ovos_bus_client.message import Message
    bus.emit(Message("hive.send.downstream", {"msg_type": "bus", "peer": peer, "payload": {
        "type": msg_type, "data": data,
        "context": {"source": "emkay-home", "destination": [peer], "session": {"session_id": peer.rsplit("::", 1)[-1]}}}}))
    return True


def hand(cid: str, message) -> bool:
    """What comes from the house by itself, on this Emkay (deliver.py): a sentence, with a chime before it, as nobody
    is waiting for it – or a skill that needs someone now. Emkays that think for themselves only take a sentence."""
    spoken = message.msg_type == "speak"
    if str(cid).startswith(PEER):
        return spoken and say(cid, message.data.get("utterance"))
    return _down(cid, {**message.data, **({"chime": True} if spoken else {})}, message.msg_type)


def forget(cid: str) -> None:
    """An Emkay was removed: it stands nowhere any more."""
    if home._home["plugin"] is not None and _room(site_of(cid)):
        _stand(site_of(cid), None)
    _site.pop(cid, None)

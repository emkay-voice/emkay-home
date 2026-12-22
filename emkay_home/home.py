"""The home: every brand in the house in one home, in the house's OVOS.

ovos-PHAL-plugin-home (the manager) runs here, in emkay_home, on the house's
bus – like ovos-phal-plugin-ha-link (ha.py). The brands installed with the
house (image/requirements.txt) come along by themselves: IKEA DIRIGERA,
Philips Hue, Shelly and openHAB are found on the network and paired on the
control panel's page *Home*; Homey Pro, Hubitat, Zigbee2MQTT and LK IHC are
connected there with their address and key; Home Assistant uses the house's
own Home Assistant login (DATA/ha.json), so there is nothing to set up twice. The voice is
ovos-skill-home, in the house's OVOS (skills.list), so every Emkay can say
"turn off the light" – and the light in the room that Emkay stands in goes
off. Its buttons are ovos-skill-home-panel, there too: the rooms to swipe on a
screen, and the same buttons on the control panel's page *Home buttons*.

What the manager keeps – the user's names and rooms, where each Emkay
stands, the brands' keys – is in DATA/home, only readable here.
"""
import asyncio
import logging

from . import house, settings

LOG = logging.getLogger("emkay-home")
#: the home's voice and its buttons, in the house's OVOS
SKILLS = ("ovos-skill-home", "ovos-skill-home-panel")
_home = {"plugin": None, "bus": None}
#: what happens in the home (ovos.home.event, ovos.home.changed), for whoever
#: follows it from outside the house's bus: /api/home/events (Emkay Blocks' dev Emkay)
EVENTS = ("ovos.home.event", "ovos.home.changed")
_followers = set()      # (loop, asyncio.Queue)


def config() -> dict:
    return {
        "data_dir": str(settings.DATA / "home"),
        "brands": {
            # the house's own Home Assistant login (ha.py): one login for the house
            "homeassistant": {"credentials_file": str(settings.DATA / "ha.json")},
        },
    }


def ensure_skill() -> None:
    """ovos-skill-home and ovos-skill-home-panel in the house's OVOS – also in a
    house set up before they existed (skills.list is seeded only once).
    ovos_core is restarted if one was added."""
    lst = settings.OVOS_CONFIG / "skills.list"
    try:
        lines = lst.read_text().splitlines() if lst.exists() else []
        have = {line.strip() for line in lines}
        missing = [s for s in SKILLS if s not in have]
        if missing:
            lst.write_text("\n".join([*lines, *missing]) + "\n")
            house.restart_ovos()
    except OSError as e:
        LOG.warning("could not add the home's skill to the house's OVOS: %s", e)


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_phal_plugin_home import HomePlugin
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    plugin = HomePlugin(bus=bus, config=config())
    for kind in EVENTS:
        bus.on(kind, lambda m, kind=kind: _tell(kind, m.data))
    _home.update(plugin=plugin, bus=bus)


def _tell(kind, data):
    for loop, q in list(_followers):
        loop.call_soon_threadsafe(q.put_nowait, {"type": kind, "data": data})


def follow():
    """A queue that gets what happens in the home, until unfollow()."""
    q = asyncio.Queue(maxsize=200)
    _followers.add((asyncio.get_running_loop(), q))
    return q


def unfollow(q):
    for f in list(_followers):
        if f[1] is q:
            _followers.discard(f)


async def start() -> None:
    """The home, with every brand installed in the house."""
    if _home["plugin"] is not None:
        return
    ensure_skill()
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        LOG.info("the home is running: %s", ", ".join(_home["plugin"].brands) or "no brands")
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not start the home: %s", e)


def names() -> dict:
    """The home by name, for making things with it (Emkay Blocks): its rooms,
    devices (with their kind, room and what they can do) and scenes. Names
    only – no states, nothing a paired Emkay couldn't ask for by voice."""
    plugin = _home["plugin"]
    if plugin is None:
        return {"rooms": [], "devices": [], "scenes": []}
    h = plugin.home.as_dict()
    rooms = {r["id"]: r["name"] for r in h["rooms"]}
    return {
        "rooms": sorted(rooms.values(), key=str.lower),
        "devices": sorted(({"name": d["name"], "kind": d["kind"], "room": rooms.get(d.get("room") or "", ""),
                            "capabilities": sorted(d.get("capabilities") or [])} for d in h["devices"]),
                          key=lambda d: (d["room"].lower(), d["name"].lower())),
        "scenes": sorted((s["name"] for s in h["scenes"]), key=str.lower),
    }


#: what a skill asks the home (ovos-PHAL-plugin-home, SPEC.md) – for /api/home/bus
ASKS = ("get", "find", "set", "scene.activate", "device.get", "room.get")


async def ask(msg_type: str, data: dict, timeout: float = 8) -> dict:
    """Ask the home on the house's bus, as a skill there would: its answer."""
    bus = _home["bus"]
    if bus is None:
        return {"ok": False, "error": "home_not_running"}
    from ovos_bus_client.message import Message

    def wait():
        answer = bus.wait_for_response(Message(msg_type, data), f"{msg_type}.response", timeout=timeout)
        return answer.data if answer else {"ok": False, "error": "no_answer"}
    return await asyncio.get_running_loop().run_in_executor(None, wait)


def summary() -> dict | None:
    """For the house page: the brands and how far each is, and how many
    rooms, devices and scenes the home has. None while it isn't running."""
    plugin = _home["plugin"]
    if plugin is None:
        return None
    h = plugin.home.as_dict()
    return {"brands": plugin._brands_list(), "rooms": len(h["rooms"]),
            "devices": len(h["devices"]), "scenes": len(h["scenes"])}


async def restart() -> None:
    """After Home Assistant is connected or disconnected: the brands start
    again with the new login."""
    plugin, bus = _home["plugin"], _home["bus"]
    if plugin is not None:
        await asyncio.get_running_loop().run_in_executor(None, plugin.shutdown)
    if bus is not None:
        bus.close()
    _home.update(plugin=None, bus=None)
    await start()

"""The house lends its home to Emkays that think for themselves (#55).

Every Emkay can be a satellite of the house, with the house as its brain
(hive.py). With ovos-PHAL-plugin-peers there is another way: an Emkay keeps
its own brain – it hears, understands and answers by itself – and only
*borrows* from the house what a browser can't do: the home, with every brand
in it (home.py). "Turn off the light in the living room" said to the tablet
in the bedroom: the tablet understands it, and only the command and its
answer cross to the house, over WebRTC on the LAN, with no STUN server.

Peers runs here, on the house's bus, like the home (home.py); it lends
``ovos.home`` – asking and controlling, never setting the home up. The
devices that may borrow are the house's: they join *the house* with a code
from the control panel's page *Shared between devices*, where the house also
decides per device what it may do. What peers keeps – the house's secret,
what each device may do – is in DATA/peers, only readable here.

The house has no My Emkay of its own, so only the house group is used.
"""
import asyncio
import logging

from . import settings

LOG = logging.getLogger("emkay-home")
_peers = {"plugin": None, "bus": None}


def config() -> dict:
    return {"offer": ["ovos.home"], "offer_groups": {"ovos.home": ["read", "control"]}}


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


async def start() -> None:
    """Lend the home to the house's Emkays."""
    if _peers["plugin"] is not None:
        return
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        plugin = _peers["plugin"]
        LOG.info("lending the home to the house's Emkays (peers; %s)",
                 "WebRTC on the LAN" if plugin.connector is not None else "no WebRTC: aiortc is missing")
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not start peers: %s", e)


def summary() -> dict | None:
    """For the house page: is the house started, and how many devices borrow."""
    plugin = _peers["plugin"]
    if plugin is None:
        return None
    s = plugin.exchange.status()
    return {"house": bool((plugin.state.get("house") or {}).get("secret")),
            "devices": len(s["devices"]), "online": sum(1 for d in s["devices"] if d["online"])}

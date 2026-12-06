"""The house's network: what is on it, who is home, is the internet there.

ovos-PHAL-plugin-network-scanner runs here, in emkay_home, on the house's
bus – like the home (home.py) and the calendars (calendars.py). The house
is the one place that can look at the network: an Emkay in a browser can't.
emkay_home has the host's network, so it sees the house's network as the
house sees it.

Its page *On the network* on the house's control panel scans the network and
follows the devices that go with a person (Mum's phone, Sonia's tablet) under
the names the family uses. From then on the bus hears when someone comes home
or leaves (``ovos.presence.*``) and when the internet goes and comes back
(``ovos.internet.*``) – what Emkay Blocks' skills start from. The voice is
ovos-skill-network-scanner in the house's OVOS (skills.list): "who is home?",
"is the internet down?", "is the printer on the network?".

What the plugin keeps – the followed devices and the names given to them, the
devices seen before – is in DATA/netscan, only readable here.
"""
import asyncio
import logging

from . import house, settings

LOG = logging.getLogger("emkay-home")
SKILL = "ovos-skill-network-scanner"
_netscan = {"plugin": None, "bus": None}


def config() -> dict:
    return {"data_dir": str(settings.DATA / "netscan")}


def ensure_voice() -> None:
    """The skill in the house's OVOS – also in a house set up before it was
    there (skills.list is seeded only once). ovos_core is restarted if it was
    added."""
    lst = settings.OVOS_CONFIG / "skills.list"
    try:
        lines = lst.read_text().splitlines() if lst.exists() else []
        if SKILL not in (line.strip() for line in lines):
            lst.write_text("\n".join([*lines, SKILL]) + "\n")
            house.restart_ovos()
    except OSError as e:
        LOG.warning("could not add the network scanner's skill to the house's OVOS: %s", e)


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_phal_plugin_network_scanner import NetworkScannerPlugin
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    _netscan.update(plugin=NetworkScannerPlugin(bus=bus, config=config()), bus=bus)


def running() -> bool:
    return _netscan["plugin"] is not None


async def start() -> None:
    """The house's network, and its voice."""
    if _netscan["plugin"] is not None:
        return
    ensure_voice()
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        LOG.info("the network scanner is running")
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not start the network scanner: %s", e)

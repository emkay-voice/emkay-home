"""The house's speakers: "spil Kim Larsen i stuen" said to an Emkay.

ovos-PHAL-plugin-media-output runs here, in emkay_home, on the house's bus –
like the music (media.py) and the calendar. It finds the house's speakers
with the output plugins installed with the house – Chromecasts and DLNA
renderers on the network, a Snapcast server's groups, Home Assistant's media
players through the house's link to HA (ha.py) – and plays an address on the
one in the room asked for. Its page *Speakers* on the house's control panel
gives each speaker its room and sets up Snapcast. Peers lends it
(``ovos.media.output``, peers.py): an Emkay's ovos-media-provider-peer makes
"... i stuen" play the house's music on the house's speaker in the living
room, and "pause" and "stop" said to the Emkay go there too.

The speakers fetch the music from the house themselves, at the music's own
address – but plain http on the LAN, straight to the lender's server: a
Chromecast won't take the house's https with its own certificate (the
manager's ``rewrite``).

What the manager keeps – the rooms, Snapcast's address – is in DATA/speakers.
"""
import asyncio
import logging

from . import house, media, settings

LOG = logging.getLogger("emkay-home")
_speakers = {"plugin": None, "bus": None}


def lan_url() -> str:
    """Where the speakers fetch the music: the lender's server, on the LAN."""
    return f"http://{house.lan_ip()}:{media.PORT}/"


def config() -> dict:
    return {"data_dir": str(settings.DATA / "speakers"),
            "rewrite": {media.public_url() + "/": lan_url()}}


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_phal_plugin_media_output import MediaOutputPlugin
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    plugin = MediaOutputPlugin(bus=bus, config=config())
    _speakers.update(plugin=plugin, bus=bus)


def running() -> bool:
    return _speakers["plugin"] is not None


async def start() -> None:
    """The house's speakers, lent to its Emkays."""
    if _speakers["plugin"] is not None or settings.CLOUD:      # no living room there
        return
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        LOG.info("the house's speakers: %s", ", ".join(_speakers["plugin"].plugins) or "no kinds")
    except Exception as e:  # noqa: BLE001 - the house runs without them
        LOG.warning("could not start the house's speakers: %s", e)

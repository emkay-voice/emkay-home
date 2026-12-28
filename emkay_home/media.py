"""The house's music, searched for the Emkays and played on them.

ovos-PHAL-plugin-media-lender runs here, in emkay_home, on the house's bus –
like the home and the calendar. It answers ``ovos.media.search`` from the
house's MediaProviders: the music folder (``/music``, the house's NAS share
or a disk, set with EMKAY_HOME_MUSIC), radio, the news, YouTube, SoundCloud
and Bandcamp – and peers lends it (the ``ovos.media`` offer, peers.py). An
Emkay's ovos-media-provider-peer makes the results its own, and the Emkay
plays the one it picks itself, from the house's address: Caddy sends
``https://<house>/media/<token>`` to the lender's small server, which plays a
file from the folder with seeking, or fetches the stream and passes it on –
YouTube and the others resolved only when played (yt-dlp, here in the house,
whose address YouTube's streams are made for). Nothing is played in the house.

The lender's server listens on the LAN as well: the house's speakers fetch
from it directly, over plain http (speakers.py) – the Emkays use Caddy's https.
"""
import asyncio
import logging
import os
from pathlib import Path

from . import house, settings

LOG = logging.getLogger("emkay-home")
MUSIC = Path(os.environ.get("EMKAY_HOME_MUSIC_DIR", "/music"))
PORT = int(os.environ.get("MEDIA_PORT", "8395") or 8395)
_media = {"plugin": None, "bus": None}


def public_url() -> str:
    """Where the Emkays reach the streams: the house's own address and certificate."""
    port = settings.HTTPS_PORT
    return f"https://{house.address()}{'' if port == 443 else f':{port}'}/media"


def config() -> dict:
    return {
        "public_url": public_url(),
        # Caddy for the Emkays, and the house's speakers on the LAN (speakers.py)
        "host": "127.0.0.1" if settings.CLOUD else "0.0.0.0",
        "port": PORT,
        "media_providers": {
            "local": {"paths": [str(MUSIC)]},
            # never lend what the house would borrow (it borrows none)
            "peer": {"enabled": False},
        },
    }


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_phal_plugin_media_lender import MediaLenderPlugin
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    plugin = MediaLenderPlugin(bus=bus, config=config())
    _media.update(plugin=plugin, bus=bus)


async def start() -> None:
    """The house's music, lent to its Emkays."""
    if _media["plugin"] is not None:
        return
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        LOG.info("the house's music: %s", ", ".join(_media["plugin"].providers) or "no providers")
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not lend the house's music: %s", e)

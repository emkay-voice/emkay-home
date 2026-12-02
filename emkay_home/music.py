"""Music Assistant through Home Assistant, in the house (#53).

"Play some jazz in the kitchen", from any Emkay in the house: the house's OVOS
(ovos_core) has ovos-media-provider-ha-music, which searches Music Assistant
through the house's link to Home Assistant (ha.py, ovos-phal-plugin-ha-link:
ovos.ha.music.*). The house's OVOS plays nothing itself – there is no
ovos-audio in the house – so the provider's player runs here, in emkay_home,
and takes OCP's play, pause and stop for these results: they play on a Music
Assistant speaker, the one in the room of the Emkay that was asked when no
room is said.

Without a link to Home Assistant the player answers "no Home Assistant" at
once, so asking the house to play something else never waits for it. Its page
in the control panel is under Music.
"""
import asyncio
import logging

from . import ha, house, settings

LOG = logging.getLogger("emkay-home")
PACKAGE = "ovos-media-provider-ha-music"
_player = {"player": None, "bus": None}


def ensure_package() -> None:
    """The provider in the house's OVOS – also in a house set up before it
    existed (skills.list is seeded only once). ovos_core is restarted if it
    was added."""
    lst = settings.OVOS_CONFIG / "skills.list"
    try:
        lines = lst.read_text().splitlines() if lst.exists() else []
        if lines and PACKAGE not in (line.strip() for line in lines):
            lst.write_text("\n".join([*lines, PACKAGE]) + "\n")
            house.restart_ovos()
    except OSError as e:
        LOG.warning("could not add Music Assistant to the house's OVOS: %s", e)


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_media_provider_ha_music.player import HAMusicPlayer
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    player = HAMusicPlayer(bus, link_running=lambda: ha._link["plugin"] is not None)
    player.listen_audio_service()
    _player.update(player=player, bus=bus)


async def start() -> None:
    ensure_package()
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("Music Assistant's player did not start: %s", e)

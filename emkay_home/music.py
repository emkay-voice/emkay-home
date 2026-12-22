"""Music for the Emkays that think in the house (#89).

The house's OpenVoiceOS finds it: its OCP asks the lender (media.py) like an Emkay that borrows does, with
ovos-media-provider-peer and ``media_providers.peer.here`` in mycroft.conf, as the lender is on the same bus. The
Emkay that asked plays it, from the house's address.

Four things go wrong on the way, and are put right here:

- **"What can you play?"** (``ovos.common_play.SEI.get``) is asked while the sentence still comes *from* the Emkay, and
  HiveMind takes that for the Emkay's own. OCP then waits a second, three times, and takes it for one without a
  player. It is answered here at once: every Emkay plays plain addresses, and the lender gives only those.
- **"Is there a screen?"** (``gui.status.request``) is asked twice before the search, and nobody in the house answers:
  three seconds of waiting each time. The answer is what OCP made of the silence: no.
- **"I'm done searching"** (``ovos.common_play.skill.search_end``) from a skill that answers at once is lost: OCP's
  handlers run side by side, and the skill's answer puts it back among those that search. Two times of three OCP then
  waited its whole time, up to 18 seconds. It is said once more, a moment later.
- **"Stop"** from the stop pipeline has a session and nobody it is for. It goes to the Emkay of that session.
"""
import asyncio
import json
import logging
import threading

from . import emkays, house, kept, settings

LOG = logging.getLogger("emkay-home")
PACKAGE = "ovos-media-provider-peer>=0.3.0"
#: the longest OCP searches (3 s more when it isn't said what kind of thing to play); 15 by itself. The lender has
#: answered within 4
SEARCH_SECONDS = 5
OCP = "ovos-ocp-pipeline-plugin"
CONTROLS = ("stop", "pause", "resume", "next", "previous")
_bus = {"bus": None}


def asks_the_lender() -> bool:
    """The setting and the package, also in a house from before. True if something was missing."""
    path = settings.OVOS_CONFIG / "mycroft.conf"
    try:
        conf = json.loads(path.read_text())
    except (OSError, ValueError):
        conf = {}
    peer = conf.setdefault("media_providers", {}).setdefault("peer", {})
    changed = "here" not in peer        # turned off by hand it stays off
    if changed:
        peer["here"] = True
    ocp = conf.setdefault("intents", {}).setdefault(OCP, {})
    if "max_timeout" not in ocp:
        ocp["max_timeout"] = SEARCH_SECONDS
        changed = True
    if changed:
        kept.write(path, json.dumps(conf, indent=2))
    return house.need(PACKAGE, why="the house's music, for the Emkays that think here (music.py)") or changed


def _session(message) -> dict:
    session = (message.context or {}).get("session")
    return session if isinstance(session, dict) else {}


def _emkay(message) -> str:
    """The Emkay a message is about, also when only its session says so."""
    site = str(_session(message).get("site_id") or "")
    return emkays.whose(message) or next((c for c in list(emkays._peer) if emkays.site_of(c) == site), "")


def can_play(message) -> None:
    from ovos_bus_client.message import Message
    if _emkay(message):
        _bus["bus"].emit(Message("ovos.common_play.SEI.get.response", {"SEI": []}, {"session": _session(message)}))


def no_screen(message) -> None:
    _bus["bus"].emit(message.response({"connected": False}))


def done(message) -> None:
    """A skill is done searching: said again, for when OCP missed it (ovos-bus-client's OCPQuery)."""
    from ovos_bus_client.message import Message
    skill = (message.data or {}).get("skill_id")
    if not skill or message.data.get("again"):
        return
    again = Message(message.msg_type, {"skill_id": skill, "again": True}, {"session": _session(message)})
    timer = threading.Timer(0.3, _bus["bus"].emit, (again,))
    timer.daemon = True
    timer.start()


def control(message) -> None:
    if not emkays.whose(message):
        cid = _emkay(message)
        if cid:
            emkays._down(cid, message.data or {}, message.msg_type)


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    _bus["bus"] = bus
    bus.on("ovos.common_play.SEI.get", can_play)
    bus.on("gui.status.request", no_screen)
    bus.on("ovos.common_play.skill.search_end", done)
    for c in CONTROLS:
        bus.on(f"ovos.common_play.{c}", control)
    bus.run_in_thread()


async def start() -> None:
    try:
        if asks_the_lender():
            house.restart_ovos()
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("no music for the Emkays that think here: %s", e)

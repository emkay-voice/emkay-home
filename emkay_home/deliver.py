"""What the house says by itself, on an Emkay where someone hears it (#50, #88).

A reminder, a timer, a plan for seven o'clock: it starts in the house, long after the sentence that asked for it. The
Emkay it was asked on may have a new connection since, or be asleep, and HiveMind then sends what is said to nobody.
Here every `speak` in the house's OpenVoiceOS that reaches no Emkay is looked at once more, and said on

1. the Emkay it was set on, when it is here,
2. else the others in the same room,
3. else all of them. `context.deliver: "all"` goes there at once ("dinner is ready").

Where it was set is the session's `site_id`, which skills that keep a message keep too (alarms and reminders do): it
is the Emkay's own and stays the same (emkays.py), where the peer and the session change. So no skill has to know.
What has no such place and isn't for all is left alone: most of it is an answer to someone at the control panel.

An Emkay can be left out of what others were told (*Reminders from the house* on its page); its own it always says.
"""
import asyncio
import json
import logging

from . import emkays, kept, settings

LOG = logging.getLogger("emkay-home")
FILE = settings.DATA / "emkays.json"
_bus = {"bus": None}


def _saved() -> dict:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return {}


def quiet() -> set:
    """The Emkays that say only their own reminders."""
    return set(_saved().get("quiet") or [])


def hush(cid: str, on: bool) -> bool:
    """Reminders from the rest of the house, on or off for one Emkay."""
    if not emkays.known(cid):
        return False
    now = quiet() - {cid} if on else quiet() | {cid}
    FILE.parent.mkdir(parents=True, exist_ok=True)
    kept.write(FILE, json.dumps({**_saved(), "quiet": sorted(now)}))
    return True


def _peers(context: dict, key: str) -> list:
    value = context.get(key)
    return [p for p in (value if isinstance(value, list) else [value]) if isinstance(p, str)]


def is_heard(message) -> bool:
    """Does HiveMind get it to an Emkay by itself, or is it not the house speaking?"""
    context = message.context or {}
    here = set(emkays._peer.values())
    if context.get("peers") or any(p in here for p in _peers(context, "source")):
        return True         # borrowed by an Emkay that says it itself; or sent by one
    session = context.get("session") if isinstance(context.get("session"), dict) else {}
    return any(p in here for p in _peers(context, "destination")) or \
        str(session.get("session_id") or "") in {p.rsplit("::", 1)[-1] for p in here}


def who(message, all_: list) -> list:
    """The Emkays it is said on, of those there are (emkays.everything)."""
    context = message.context or {}
    session = context.get("session") if isinstance(context.get("session"), dict) else {}
    able, off = [e for e in all_ if e["say"]], quiet()
    others = [e for e in able if e["id"] not in off]
    if context.get("deliver") == "all":
        return others
    site = str(session.get("site_id") or "")
    cid = emkays.whose(message) or next((e["id"] for e in all_ if emkays.site_of(e["id"]) == site), "")
    if not cid:
        return []
    own = next((e for e in all_ if e["id"] == cid), None)
    if own in able:
        return [own]
    room = own["room"] if own else ""
    return [e for e in others if room and e["room"] == room] or others


def said(message) -> None:
    """A sentence, or a skill that needs someone now (`ovos.attention`: a notification where Emkay is behind other
    windows), by the same rule."""
    data = message.data or {}
    if not (data.get("utterance") if message.msg_type == "speak" else data.get("id") or data.get("text")) or is_heard(message):
        return
    to = who(message, emkays.everything()["emkays"])
    if to:
        LOG.info("said by the house itself, on %s", ", ".join(e["name"] for e in to))
    for e in to:
        emkays.hand(e["id"], message)


def answered(message) -> None:
    """The skill got its answer another way: the notification goes everywhere, as nobody kept where it was."""
    if not is_heard(message):
        for e in emkays.everything()["emkays"]:
            if e["say"]:
                emkays.hand(e["id"], message)


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.on("speak", said)
    bus.on("ovos.attention", said)
    bus.on("ovos.attention.clear", answered)
    bus.run_in_thread()
    _bus["bus"] = bus


async def start() -> None:
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("what the house says by itself isn't heard: %s", e)

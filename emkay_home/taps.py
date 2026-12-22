"""A tap on an Emkay's screen, handed to the house skill that showed it (#106).

An Emkay that thinks with the house shows the house skills' screens, and a tap
on one of their buttons comes up as GUI-1's `gui.interaction` (§7) – {namespace,
event, data}, with the Emkay's session (emkay-voice/emkay-bootable#16). The
skills listen for the legacy `<skill_id>.<event>` today (ovos-gui says it so on
a device of its own), so it is said that way here, as a forward of the tap: the
Emkay's session goes with it, and the skill's answer reaches that Emkay only.
"""
import asyncio
import logging
import re

LOG = logging.getLogger("emkay-home")

TAP = "gui.interaction"
NAMESPACE = re.compile(r"^[\w-]+\.[\w-]+$")     # a skill's id: ovos-skill-weather.openvoiceos
EVENT = re.compile(r"^[\w.-]{1,80}$")


def legacy(message):
    """The legacy message for a tap – or None when it isn't one a skill can have."""
    data = message.data or {}
    ns, event = str(data.get("namespace") or ""), str(data.get("event") or "")
    if not NAMESPACE.match(ns) or not EVENT.match(event) or event.startswith("system."):
        return None
    params = data.get("data")
    return message.forward(f"{ns}.{event}", params if isinstance(params, dict) else {})


def _start_now():
    from ovos_bus_client import MessageBusClient
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)

    def tapped(message):
        m = legacy(message)
        if m is not None:
            bus.emit(m)
    bus.on(TAP, tapped)


async def start() -> None:
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not hand the Emkays' taps on: %s", e)

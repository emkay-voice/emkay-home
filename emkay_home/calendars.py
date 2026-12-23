"""The family's calendars, lists and schedules, in the house's OVOS.

ovos-PHAL-plugin-calendar (the manager) runs here, in emkay_home, on the
house's bus – like the home (home.py). Its page *Calendar* on the house's
control panel makes the family's calendars and schedules and adds calendar
addresses (ovos-calendar-plugin-ics) and calendars on a server (CalDAV,
ovos-calendar-plugin-caldav), both installed with the house. So are Home
Assistant's to-do lists and calendars (ovos-calendar-plugin-homeassistant),
by the house's own Home Assistant login (ha.py): they come by themselves when
it is connected, and a new list can be made there or here. The voice is
the three skills in the house's OVOS (skills.list) – the calendar, the lists
and the schedules – with ovos-skill-alerts' own calendar and list intents
left out, so a sentence has one answer (the calendar's SPEC.md part 6).
Peers lends ``ovos.calendar`` and ``ovos.lists`` to the house's Emkays
alongside their own (peers.py): one answer from yours and the family's, and
the shopping list is the house's, shared by everyone.

What the manager keeps – the family's calendars and lists, the addresses'
copies – is in DATA/calendar, only readable here.
"""
import asyncio
import json
import logging

from . import house, settings

LOG = logging.getLogger("emkay-home")
SKILLS = ("ovos-skill-calendar", "ovos-skill-lists", "ovos-skill-schedule")
ALERTS = "ovos-skill-alerts.openvoiceos"
#: ovos-skill-alerts' intents that our skills answer instead (one sentence, one skill)
ALERTS_LEFT_OUT = tuple(f"{ALERTS}:{name}.intent" for name in (
    "create_event", "create_list", "add_list_subitems", "query_list_names",
    "query_list_entries", "delete_list_entries", "delete_list", "calendar_list"))
_calendar = {"plugin": None, "bus": None}


def config() -> dict:
    return {
        "data_dir": str(settings.DATA / "calendar"),
        "is_house": True,                                   # what is kept here is the house's
        "sources": {
            "house": {"enabled": False},                    # it lends its calendar, it borrows none
            # the house's own Home Assistant login (ha.py): one login for the house
            "homeassistant": {"credentials_file": str(settings.DATA / "ha.json")},
        },
    }


def ensure_voice() -> None:
    """The three skills in the house's OVOS, and alerts' calendar and list
    intents left out – also in a house set up before they existed.
    ovos_core is restarted if anything was added."""
    changed = False
    try:
        changed = house.need(*SKILLS)
    except OSError as e:
        LOG.warning("could not add the calendar's skills to the house's OVOS: %s", e)
    path = settings.OVOS_CONFIG / "mycroft.conf"
    try:
        conf = json.loads(path.read_text()) if path.exists() else {}
        intents = conf.setdefault("intents", {})
        left_out = list(intents.get("blacklisted_intents") or [])
        add = [i for i in ALERTS_LEFT_OUT if i not in left_out]
        if add:
            intents["blacklisted_intents"] = left_out + add
            path.write_text(json.dumps(conf, indent=2))
            changed = True
    except (OSError, ValueError) as e:
        LOG.warning("could not leave out alerts' calendar intents: %s", e)
    if changed:
        house.restart_ovos()


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_phal_plugin_calendar import CalendarPlugin
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.run_in_thread()
    bus.connected_event.wait(30)
    plugin = CalendarPlugin(bus=bus, config=config())
    _calendar.update(plugin=plugin, bus=bus)


def running() -> bool:
    return _calendar["plugin"] is not None


async def start() -> None:
    """The family's calendars and lists, and their voice."""
    if _calendar["plugin"] is not None:
        return
    ensure_voice()
    try:
        await asyncio.get_running_loop().run_in_executor(None, _start_now)
        LOG.info("the calendar is running: %s", ", ".join(_calendar["plugin"].manager.sources))
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not start the calendar: %s", e)

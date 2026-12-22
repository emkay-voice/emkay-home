"""A tap on an Emkay's screen is handed to the house skill as its legacy event (emkay_home/taps.py).

    python -m pytest tools/test_taps.py
"""
import importlib.util
from pathlib import Path

from ovos_bus_client.message import Message

spec = importlib.util.spec_from_file_location("taps", Path(__file__).parent.parent / "emkay_home/taps.py")
taps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(taps)

SESSION = {"session_id": "abc:emkay-7942", "site_id": "emkay-7942"}


def tap(ns, event, data=None):
    return Message("gui.interaction", {"namespace": ns, "event": event, "data": data or {}},
                   {"session": SESSION, "source": "emkay-7942"})


def test_a_tap_becomes_the_skills_own_event_in_the_emkays_session():
    m = taps.legacy(tap("ovos-skill-math-teacher.emkay-voice", "answer", {"value": 3}))
    assert m.msg_type == "ovos-skill-math-teacher.emkay-voice.answer"
    assert m.data == {"value": 3}
    assert m.context["session"] == SESSION


def test_only_a_skill_and_an_event():
    assert taps.legacy(tap("not a skill", "answer")) is None
    assert taps.legacy(tap("ovos-skill-x.y", "")) is None
    assert taps.legacy(tap("ovos-skill-x.y", "a b")) is None
    # the screen's own events stay on the Emkay
    assert taps.legacy(tap("ovos-skill-x.y", "system.gui.user.interaction")) is None
    m = taps.legacy(Message("gui.interaction", {"namespace": "ovos-skill-x.y", "event": "go", "data": "x"}))
    assert m.data == {}

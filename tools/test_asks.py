"""An Emkay asks for a skill, the house says yes (emkay_home/asks.py): python -m pytest tools/test_asks.py"""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("EMKAY_HOME_OVOS_CONFIG", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import asks, kept, settings  # noqa: E402


@pytest.fixture(autouse=True)
def house(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    (tmp_path / kept.FITS).write_text(json.dumps({"installed": ["ovos-skill-lists"], "packages": {
        "ovos-skill-molbo": {"fits": True}, "ovos-skill-ludo": {"fits": True}, "ovos-skill-chess": {"fits": True},
        "ovos-skill-kalaha": {"fits": True}, "ovos-skill-old": {"fits": False}}}))
    asks.ASKS.clear()


def why(package, by="kitchen"):
    with pytest.raises(asks.Refused) as e:
        asks.ask(package, by, "Kitchen")
    return str(e.value)


def test_only_what_fits_can_be_asked_for():
    assert why("ovos-skill-old") == why("not-in-the-store") == why("git+https://x/y") == why("") == "unfit"
    assert why("ovos_skill_lists") == "installed"
    (settings.OVOS_CONFIG / kept.FITS).unlink()
    assert why("ovos-skill-molbo") == "looking"


def test_asked_twice_is_one_question_and_there_is_an_end_to_them():
    a = asks.ask("ovos-skill-molbo", "kitchen", "Kitchen")
    assert asks.ask("ovos_skill_molbo", "kitchen", "Kitchen") == a and len(asks.waiting()) == 1
    asks.ask("ovos-skill-ludo", "kitchen", "Kitchen")
    asks.ask("ovos-skill-chess", "kitchen", "Kitchen")
    assert why("ovos-skill-kalaha") == "many"
    asks.ask("ovos-skill-kalaha", "bedroom", "Bedroom")


def test_the_answer_is_for_who_asked_and_the_house_s_page_never_sees_the_id():
    a = asks.ask("ovos-skill-molbo", "kitchen", "Kitchen")
    assert asks.answer_of(a, "kitchen")["state"] == "waiting" and asks.answer_of(a, "bedroom") is None
    assert a not in json.dumps(asks.waiting())
    assert not asks.decide(a, True)          # nor is the id an answer


def panel(monkeypatch, end):
    asked = []

    async def answer(path, body=None):
        asked.append((path, body))
        if body:
            return {"id": "j", "state": "running", "lines": ["Collecting"], "next": 1}
        return {"id": "j", "state": end, "returncode": 0 if end == "done" else 1, "lines": ["The end"], "next": 2}
    monkeypatch.setattr(asks, "_panel", answer)
    return asked


@pytest.mark.parametrize("end", ["done", "failed"])
def test_nothing_is_installed_before_the_yes(monkeypatch, end):
    asked = panel(monkeypatch, end)
    monkeypatch.setattr(asks._install, "__defaults__", (0,))

    async def go():
        a = asks.ask("ovos-skill-molbo", "kitchen", "Kitchen")
        await asyncio.sleep(0.01)
        assert not asked
        ref = asks.waiting()[0]["ref"]
        assert asks.decide(ref, True) and not asks.decide(ref, True)      # one yes, one install
        await asks.ASKS[a]["task"]
        assert [b for _, b in asked if b] == [{"package": "ovos-skill-molbo"}]
        assert asks.answer_of(a, "kitchen", 1) == {"id": a, "state": end, "lines": ["The end"], "next": 2}
        assert asks.state_of("ovos-skill-molbo")["installed"] is (end == "done")
        assert len(asks.waiting()) == (0 if end == "done" else 1)         # one that failed can be tried again
    asyncio.run(go())


def test_no_is_no(monkeypatch):
    asked = panel(monkeypatch, "done")
    a = asks.ask("ovos-skill-molbo", "kitchen", "Kitchen")
    ref = asks.waiting()[0]["ref"]
    assert asks.decide(ref, False) and not asks.decide(ref, True)
    assert asks.answer_of(a, "kitchen")["state"] == "refused" and not asks.waiting() and not asked


def test_by_voice(monkeypatch):
    """Said to an Emkay that thinks with the house: asked, answered on the house page, and told where it was said."""
    import types
    from emkay_home import emkays, hive
    sent = []

    class Said:
        def __init__(self, data, **context):
            self.data, self.context = data, context

        def response(self, data):
            return ("answer", data)

        def forward(self, msg_type, data):
            return (msg_type, data)
    monkeypatch.setitem(asks._bus, "bus", types.SimpleNamespace(emit=sent.append))
    monkeypatch.setattr(hive, "list_clients", lambda: [{"id": "k1", "name": "Kitchen"}])
    monkeypatch.setitem(emkays._ways, "E::1::Kitchen", "k1")
    here = Said({"package": "ovos-skill-chess", "name": "Chess"}, source="skills", destination=["E::1::Kitchen::abc"])
    asks.said(here)
    assert sent.pop() == ("answer", {"status": "waiting", "package": "ovos-skill-chess"})
    w = asks.waiting()[0]
    assert w["who"] == "Kitchen" and w["package"] == "ovos-skill-chess"
    asks.decide(w["ref"], False)
    assert sent == [(asks.DONE, {"package": "ovos-skill-chess", "name": "Chess", "status": "refused"})]
    asks.said(Said({"package": "ovos-skill-old", "name": "Old"}))
    assert sent[-1][1]["status"] == "unfit"
    asks.said(Said({"package": "ovos-skill-chess"}))       # to the house itself
    assert asks.waiting()[-1]["who"] == "Emkay Home"

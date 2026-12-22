"""What the house says by itself, and on which Emkay (deliver.py)."""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import deliver, emkays  # noqa: E402


def emkay(cid, room="", here=True):
    return {"id": cid, "name": cid, "room": room, "here": here, "say": here}


def speak(site="", dest="skills", session="old", **context):
    return types.SimpleNamespace(msg_type="speak", data={"utterance": "Remember the bins"},
                                 context={"destination": dest, "session": {"session_id": session, "site_id": site}, **context})


@pytest.fixture
def the_house(tmp_path, monkeypatch):
    monkeypatch.setattr(deliver, "FILE", tmp_path / "emkays.json")
    monkeypatch.setattr(emkays, "known", lambda cid: True)
    emkays.nobody()
    emkays._site.clear()
    for cid in ("tablet", "phone", "bed"):
        emkays._ways[f"E::{cid}"] = cid
        emkays._peer[cid] = f"E::{cid}::now-{cid}"
    handed = []
    everyone = [emkay("tablet", "kitchen"), emkay("phone", "kitchen"), emkay("bed", "bedroom")]
    monkeypatch.setattr(emkays, "everything", lambda: {"emkays": everyone})
    monkeypatch.setattr(emkays, "hand", lambda cid, m: handed.append(cid))
    yield everyone, handed
    emkays.nobody()


def test_an_ordinary_answer_is_left_alone(the_house):
    _, handed = the_house
    deliver.said(speak(dest=["E::tablet::now-tablet"]))
    deliver.said(speak(session="now-tablet"))
    deliver.said(speak("emkay-tablet", source="E::phone::now-phone"))       # sent by an Emkay
    deliver.said(speak("emkay-tablet", peers={"from": "x"}))                # borrowed: said by the one who asked
    deliver.said(speak("unknown"))                                         # asked at the control panel
    assert not handed


def test_first_the_one_it_was_set_on(the_house):
    everyone, handed = the_house
    deliver.said(speak("emkay-tablet"))
    deliver.said(speak(dest=["E::bed::before-a-new-connection"]))
    assert handed == ["tablet", "bed"]
    everyone[0].update(here=False, say=False)
    handed.clear()
    deliver.said(speak("emkay-tablet"))
    assert handed == ["phone"]                  # the other in the kitchen
    everyone[1].update(here=False, say=False)
    handed.clear()
    deliver.said(speak("emkay-tablet"))
    assert handed == ["bed"]                    # nobody there: all the rest
    handed.clear()
    deliver.said(speak(deliver="all"))
    assert handed == ["bed"]


def test_one_that_says_only_its_own(the_house):
    everyone, handed = the_house
    assert deliver.hush("phone", False) and deliver.quiet() == {"phone"}
    deliver.said(speak(deliver="all"))
    assert handed == ["tablet", "bed"]
    handed.clear()
    everyone[0].update(here=False, say=False)
    deliver.said(speak("emkay-tablet"))
    deliver.said(speak("emkay-phone"))
    assert handed == ["bed", "phone"]
    assert deliver.hush("phone", True) and not deliver.quiet()


def test_a_skill_that_needs_someone(the_house, monkeypatch):
    """ovos.attention goes the same way, and is taken away everywhere."""
    _, handed = the_house
    need = speak("emkay-bed")
    need.msg_type, need.data = "ovos.attention", {"id": "break", "text": "Time for a break"}
    deliver.said(need)
    assert handed == ["bed"]
    handed.clear()
    need.msg_type, need.data = "ovos.attention.clear", {"id": "break"}
    deliver.answered(need)
    assert handed == ["tablet", "phone", "bed"]


def test_what_an_emkay_gets(monkeypatch):
    sent = []
    monkeypatch.setitem(emkays._bus, "bus", types.SimpleNamespace(emit=sent.append))
    monkeypatch.setitem(emkays._peer, "tablet", "E::tablet::now")
    emkays.hand("tablet", speak("emkay-tablet"))
    got = sent[0].data["payload"]
    assert got["type"] == "speak" and got["data"] == {"utterance": "Remember the bins", "chime": True}
    assert got["context"]["session"]["session_id"] == "now"

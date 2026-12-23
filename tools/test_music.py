"""Music for the Emkays that think in the house (music.py)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import emkays, music, settings  # noqa: E402

Message = pytest.importorskip("ovos_bus_client.message").Message


@pytest.fixture
def the_house(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    emkays.nobody()
    emkays._site.clear()
    emkays._ways["E::tablet"] = "tablet"
    emkays._peer["tablet"] = "E::tablet::s1"
    sent, down = [], []
    monkeypatch.setitem(music._bus, "bus", type("Bus", (), {"emit": staticmethod(sent.append)}))
    monkeypatch.setattr(emkays, "_down", lambda cid, data, msg_type: down.append((cid, msg_type)))
    yield tmp_path, sent, down
    emkays.nobody()


def test_an_emkay_can_play_at_once(the_house):
    _, sent, _ = the_house
    session = {"session_id": "s1", "site_id": "emkay-tablet"}
    music.can_play(Message("ovos.common_play.SEI.get", {}, {"source": "E::tablet::s1", "destination": "HiveMind", "session": session}))
    assert [m.data for m in sent] == [{"SEI": []}] and sent[0].context == {"session": session}
    # the house itself, or the control panel: whoever has a player there answers
    music.can_play(Message("ovos.common_play.SEI.get", {}, {"session": {"session_id": "default"}}))
    assert len(sent) == 1


def test_stop_gets_to_the_emkay_of_the_session(the_house):
    _, _, down = the_house
    music.control(Message("ovos.common_play.stop", {}, {"session": {"session_id": "s1", "site_id": "emkay-tablet"}}))
    assert down == [("tablet", "ovos.common_play.stop")]
    # HiveMind sends this one itself
    music.control(Message("ovos.common_play.stop", {}, {"destination": ["E::tablet::s1"], "session": {"site_id": "emkay-tablet"}}))
    music.control(Message("ovos.common_play.stop", {}, {"session": {"session_id": "default"}}))
    assert len(down) == 1


def test_a_house_from_before_asks_the_lender_too(the_house):
    path, _, _ = the_house
    (path / "mycroft.conf").write_text('{"lang": "da-dk"}')
    (path / "skills.list").write_text("ovos-skill-later\n")
    assert music.asks_the_lender()
    conf = json.loads((path / "mycroft.conf").read_text())
    assert conf == {"lang": "da-dk", "media_providers": {"peer": {"here": True}},
                    "intents": {"ovos-ocp-pipeline-plugin": {"max_timeout": 5}}}
    assert "ovos-media-provider-peer>=0.3.1" in (path / "skills.list").read_text()
    assert not music.asks_the_lender()
    # turned off by hand it stays off
    (path / "mycroft.conf").write_text('{"media_providers": {"peer": {"here": false}},'
                                       ' "intents": {"ovos-ocp-pipeline-plugin": {"max_timeout": 9}}}')
    assert not music.asks_the_lender()


def test_no_screen_is_said_at_once(the_house):
    _, sent, _ = the_house
    music.no_screen(Message("gui.status.request"))
    assert (sent[0].msg_type, sent[0].data) == ("gui.status.request.response", {"connected": False})


def test_done_searching_is_said_once_more(the_house):
    import time
    _, sent, _ = the_house
    music.done(Message("ovos.common_play.skill.search_end", {"skill_id": "a"}, {"destination": ["E::tablet::s1"]}))
    assert not sent
    time.sleep(0.5)
    assert [m.data for m in sent] == [{"skill_id": "a", "again": True}] and "destination" not in sent[0].context
    music.done(sent[0])
    time.sleep(0.4)
    assert len(sent) == 1

"""Home Assistant's Whisper and Piper instead of the house's own (speech.py)."""
import json
import sys
import threading
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import house, settings, speech  # noqa: E402

WHISPER = {"asr": [{"models": [{"name": "small-int8", "languages": ["da"]}]}]}


@pytest.fixture
def a_house(tmp_path, monkeypatch):
    """A Danish house in Home Assistant, with speech in it."""
    st = {"lang": "da-dk", "speech": {"where": "house"}}
    asked = []
    monkeypatch.setattr(settings, "SPEECH_CONFIG", tmp_path)
    monkeypatch.setattr(settings, "HA_WHISPER", "core-whisper:10300")
    monkeypatch.setattr(settings, "HA_PIPER", "core-piper:10200")
    monkeypatch.setattr(house, "load_state", lambda: json.loads(json.dumps(st)))
    monkeypatch.setattr(house, "save_state", st.update)
    monkeypatch.setattr(house, "request_restart", asked.append)
    monkeypatch.setattr(speech, "warm_up", lambda: None)
    monkeypatch.setattr(speech, "_ha", {"hears": WHISPER, "speaks": {"tts": []}})
    speech.apply()
    return lambda: json.loads((tmp_path / "mycroft.conf").read_text())


def test_the_houses_own_until_someone_says_otherwise(a_house):
    assert a_house()["stt"]["module"] == speech.STT_PLUGIN and a_house()["tts"]["module"] == "ovos-tts-plugin-piper"
    assert speech.current()["ha"] == {"hears": True, "speaks": True}


def test_each_by_itself(a_house):
    speech.choose_by("speaks", "ha")
    assert a_house()["stt"]["module"] == speech.STT_PLUGIN
    assert a_house()["tts"] == {"module": "ovos-tts-plugin-wyoming", "ovos-tts-plugin-wyoming": {
        "host": "core-piper", "port": 10200, "voice": "da_DK-talesyntese-medium"}}
    speech.choose_by("hears", "ha")
    assert a_house()["stt"]["ovos-stt-plugin-wyoming"] == {"host": "core-whisper", "port": 10300}
    assert speech.current()["hears"] == "Whisper small-int8"
    speech.choose_by("speaks", "own")
    assert a_house()["tts"]["module"] == "ovos-tts-plugin-piper"


def test_what_is_measured_is_said_and_nothing_else(a_house, monkeypatch):
    assert speech.measured("da-dk") == (11, 34)
    assert speech.measured("de-de") is None
    monkeypatch.setitem(speech._ha, "hears", {"asr": [{"models": [{"name": "some-other"}]}]})
    assert speech.measured("da-dk") is None


def test_gone_the_emkays_do_it_themselves(a_house, monkeypatch):
    speech.choose_by("speaks", "ha")
    assert speech.for_emkay("home.local")
    monkeypatch.setitem(speech._ha, "speaks", None)
    assert speech.for_emkay("home.local") is None and speech.status() == {"state": "ha_gone"}


def test_not_there_it_cant_be_chosen(a_house, monkeypatch):
    monkeypatch.setitem(speech._ha, "hears", None)
    with pytest.raises(ValueError):
        speech.choose_by("hears", "ha")


def test_moved_out_of_home_assistant_it_is_the_houses_own_again(a_house, monkeypatch):
    speech.choose_by("speaks", "ha")
    monkeypatch.setattr(settings, "HA_PIPER", "")
    speech.apply()
    assert a_house()["tts"]["module"] == "ovos-tts-plugin-piper" and speech.for_emkay("home.local")


def test_one_that_is_starting_is_looked_for_again(monkeypatch):
    """The first time it drops the connection, as Whisper does while it starts; the next time it is there."""
    from ovos_stt_plugin_wyoming import client
    seen, found = [], threading.Event()

    def describe(host, port):
        seen.append(host)
        if len(seen) == 1:
            raise ConnectionResetError(104, "Connection reset by peer")
        return WHISPER

    def pause(_):
        if speech._ha["hears"]:
            found.set()
            sys.exit()  # ends the thread

    monkeypatch.setattr(client, "describe", describe)
    monkeypatch.setattr(speech, "time", types.SimpleNamespace(sleep=pause))
    monkeypatch.setattr(speech, "_ha", {"hears": None, "speaks": None})
    monkeypatch.setattr(settings, "HA_WHISPER", "core-whisper:10300")
    monkeypatch.setattr(settings, "HA_PIPER", "")
    speech.look_for_ha()
    assert found.wait(5), "it was never looked for again"

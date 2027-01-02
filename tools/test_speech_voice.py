"""The house's voice is phoonnx, with Emkay's voices: Emkay, Emkayla or a free one (speech.py)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import house, settings, speech  # noqa: E402


@pytest.fixture
def a_house(tmp_path, monkeypatch):
    """A Danish house, with speech in it."""
    st = {"lang": "da-dk", "speech": {"where": "house"}}
    monkeypatch.setattr(settings, "SPEECH_CONFIG", tmp_path)
    monkeypatch.setattr(settings, "HA_WHISPER", "")
    monkeypatch.setattr(settings, "HA_PIPER", "")
    monkeypatch.setattr(house, "load_state", lambda: json.loads(json.dumps(st)))
    monkeypatch.setattr(house, "save_state", st.update)
    monkeypatch.setattr(house, "request_restart", lambda name: None)
    monkeypatch.setattr(speech, "warm_up", lambda: None)
    speech.apply()
    return st, lambda: json.loads((tmp_path / "mycroft.conf").read_text())


def test_emkay_is_miro_and_slower_in_danish(a_house):
    _, conf = a_house
    tts = conf()["tts"]
    assert tts["module"] == "ovos-tts-plugin-phoonnx"
    own = tts["ovos-tts-plugin-phoonnx"]
    assert "voice" not in own          # it would speak every language with the Danish voice
    assert own["lang2voice"]["da"] == "OpenVoiceOS/phoonnx_da-DK_miro_espeak" and own["length_scale"] == 1.3
    # an Emkay may ask in another language: phoonnx knows the voice for each
    assert own["lang2voice"]["en-us"] == "OpenVoiceOS/pipertts_en-US_miro"
    assert own["lang2voice"]["nb"] == "piper/no_NO-talesyntese-medium-v2"
    assert speech.for_emkay("home.local") is not None


def test_the_house_page_offers_who_speaks_with_the_licence(a_house):
    st, conf = a_house
    offered = speech.voices("da-dk")
    assert [v["id"] for v in offered] == ["emkay", "free"]          # no Danish Dii
    assert offered[0]["name"] == "Emkay: Miro (CC BY-NC-ND 4.0)"
    assert offered[1]["name"] == "da_DK-talesyntese-medium (CC0)"
    speech.choose("house", None, "free")
    assert conf()["tts"]["ovos-tts-plugin-phoonnx"]["lang2voice"]["da"] == "piper/da_DK-talesyntese-medium"
    assert "length_scale" not in conf()["tts"]["ovos-tts-plugin-phoonnx"]
    assert speech.current()["voice"] == "free"


def test_emkayla_where_she_has_the_language(a_house):
    st, conf = a_house
    st["lang"] = "de-de"
    assert [v["id"] for v in speech.voices("de-de")] == ["emkay", "emkayla", "free"]
    speech.choose("house", None, "emkayla")
    assert conf()["tts"]["ovos-tts-plugin-phoonnx"]["lang2voice"]["de"] == "OpenVoiceOS/pipertts_de-DE_dii"
    with pytest.raises(ValueError):
        speech.choose("house", None, "alan")

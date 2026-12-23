"""The house's lists: its own and Home Assistant's, by the house's one login."""
import json
import os

import pytest

pytest.importorskip("ovos_phal_plugin_calendar")
pytest.importorskip("ovos_calendar_plugin_homeassistant")


def test_home_assistant_comes_with_the_houses_login(tmp_path, monkeypatch):
    monkeypatch.setitem(os.environ, "EMKAY_HOME_DATA", str(tmp_path))
    from emkay_home import calendars, settings
    from ovos_calendar_plugin_homeassistant import HomeAssistantSource
    from ovos_phal_plugin_calendar.source import SourceError
    monkeypatch.setattr(settings, "DATA", tmp_path)
    conf = calendars.config()
    assert conf["is_house"] and conf["sources"]["house"] == {"enabled": False}
    source = HomeAssistantSource(conf["sources"]["homeassistant"])
    with pytest.raises(SourceError) as e:                   # no Home Assistant: nothing to say about it
        source.lists()
    assert e.value.code == "not_connected"
    # connected on the house page, as ha.py keeps it: found without a restart
    (tmp_path / "ha.json").write_text(json.dumps({"url": "http://127.0.0.1:9", "token": "x"}))
    with pytest.raises(SourceError) as e:
        source.lists()
    assert e.value.code == "source_unavailable" and source.url == "http://127.0.0.1:9"

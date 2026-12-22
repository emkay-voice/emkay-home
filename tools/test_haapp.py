"""The house's settings in Home Assistant (haapp.py), and its address when Home Assistant is opened from outside."""
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from emkay_home import haapp, house, settings  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    st, sent = {}, []
    house.set_password(st, "forgotten")
    monkeypatch.setattr(settings, "SUPERVISOR_TOKEN", "x")
    monkeypatch.setattr(haapp, "OPTIONS", tmp_path / "options.json")
    monkeypatch.setattr(house, "load_state", lambda: dict(st))
    monkeypatch.setattr(house, "save_state", st.update)

    class Answer:
        def close(self): pass
    monkeypatch.setattr(haapp.urllib.request, "urlopen", lambda r, timeout: sent.append(json.loads(r.data)) or Answer())

    def start(**options):
        haapp.OPTIONS.write_text(json.dumps({"https_port": 8443, **options}))
        haapp.new_password()
        return st, sent
    return start


def test_a_new_password_is_taken_once(app):
    st, sent = app(new_password="remembered")
    assert house.check_password(st, "remembered") and not house.check_password(st, "forgotten")
    assert sent == [{"options": {"https_port": 8443}}]


def test_none_and_too_short_change_nothing(app):
    st, sent = app()
    assert house.check_password(st, "forgotten") and sent == []
    st, sent = app(new_password="abc")
    assert house.check_password(st, "forgotten") and sent


def test_the_houses_address_when_home_assistant_is_opened_from_outside(monkeypatch):
    monkeypatch.setattr(house, "lan_ip", lambda: "192.168.1.5")
    monkeypatch.setattr(settings, "SUPERVISOR_TOKEN", "x")
    assert house.reached_by("homeassistant.local") == "homeassistant.local"
    assert house.reached_by("abc.ui.nabu.casa") == "192.168.1.5"
    monkeypatch.setattr(settings, "SUPERVISOR_TOKEN", "")
    assert house.reached_by("house.example.com") == "house.example.com"      # a certificate of its own


def test_every_setting_has_a_name_in_every_language():
    app = ROOT / "ha-addon/emkay_home"
    options = set(yaml.safe_load((app / "config.yaml").read_text())["schema"])
    files = sorted((app / "translations").glob("*.yaml"))
    assert len(files) == len(list((ROOT / "emkay_home/locale").iterdir()))
    for f in files:
        said = yaml.safe_load(f.read_text())["configuration"]
        assert set(said) == options and all(v["name"] and v["description"] for v in said.values()), f.name

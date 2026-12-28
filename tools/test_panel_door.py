"""Who may install in the house (emkay_home/panel.py): python -m pytest tools/test_panel_door.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["EMKAY_HOME_OVOS_CONFIG"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import house, kept, panel  # noqa: E402

INSTALLING = ["/api/plugins/install", "/api/plugins/uninstall", "/api/plugins/upgrade", "/api/updates/channel",
              "/api/cp/skills/act", "/api/cp/plugins/act", "/api/cp/plugins-all/act", "/api/cp/backup/upload", "/api/restore",
              "/api/cp/emkay-home-skills/upload", "/api/cp/emkay-home-skills/form", "/api/cp/emkay-home-skills/act", "/api/cp/emkay-home-update/act",
              "/api/cp/radio/act-install", "/api/cp/radio/act-install/", "/api/cp/radio//act-install",
              "//api//plugins/install", "/api/%70lugins/install", "/api/x/../plugins/install", "/api/%2570lugins/install"]
REST = ["/api/cp/home/act", "/api/cp/radio/act", "/api/cp/emkay-home-lang/form", "/api/cp/skills/query", "/api/cp/emkay-home-skills/query",
        "/api/cp/emkay-home-house/act-open", "/api/device/volume", "/api/tryit/ask"]


def test_an_emkay_installs_nothing_but_may_the_rest():
    assert not [p for p in INSTALLING if panel.may_ask("POST", p, False)]
    assert not [p for p in REST if not panel.may_ask("POST", p, False)]
    assert panel.may_ask("GET", "/api/plugins/jobs", False)


def test_the_house_s_password_may_all():
    assert all(panel.may_ask("POST", p, True) for p in INSTALLING + REST)


def test_installing_is_on_unless_turned_off():
    conf = {}
    assert panel.allow_installs(conf) and conf["skills"]["installer"]["allow_pip"] is True
    assert not panel.allow_installs(conf)
    conf["skills"]["installer"]["allow_pip"] = False
    panel.allow_installs(conf)
    assert conf["skills"]["installer"]["allow_pip"] is False


def test_nothing_is_installed_by_voice(monkeypatch, tmp_path):
    from emkay_home import settings
    restarts = []
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(house, "restart_ovos", lambda: restarts.append(1))
    (tmp_path / "mycroft.conf").write_text('{"skills": {"blacklisted_skills": ["ovos-skill-x.y"]}}')
    panel.prepare()
    panel.prepare()
    assert panel._load()["skills"]["blacklisted_skills"] == ["ovos-skill-x.y", panel.STORE_BY_VOICE] and len(restarts) == 1


def test_the_stores_skill_comes_in_once_it_asks(tmp_path, monkeypatch):
    """A house from before: off, until the one in ovos_core is one that asks the house – and then for good."""
    restarts = []
    monkeypatch.setattr(panel.settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(house, "restart_ovos", lambda: restarts.append(1))
    conf = tmp_path / "mycroft.conf"
    conf.write_text(json.dumps({"skills": {"blacklisted_skills": ["ovos-skill-x.y", panel.STORE_BY_VOICE]}}))
    assert not panel.store_asks()                       # not known yet
    here = lambda v: (tmp_path / kept.HERE).write_text(json.dumps({"ovos-skill-store": {"version": v}}))  # noqa: E731
    here("0.1.2")
    assert not panel.store_asks() and not panel.asking() and not restarts
    here("0.2.0")
    assert panel.store_asks() and panel.asking() and len(restarts) == 1
    assert panel._load()["skills"]["blacklisted_skills"] == ["ovos-skill-x.y"]
    assert panel.store_asks() and len(restarts) == 1
    assert not panel.no_store_by_voice(panel._load())   # it isn't put back at the next start

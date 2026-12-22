"""Who may install in the house (emkay_home/panel.py): python -m pytest tools/test_panel_door.py"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["EMKAY_HOME_OVOS_CONFIG"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import panel  # noqa: E402

INSTALLING = ["/api/plugins/install", "/api/plugins/uninstall", "/api/plugins/upgrade", "/api/updates/channel",
              "/api/cp/skills/act", "/api/cp/plugins/act", "/api/cp/plugins-all/act", "/api/cp/backup/upload", "/api/restore",
              "/api/cp/emkay-home-skills/upload", "/api/cp/emkay-home-skills/form", "/api/cp/emkay-home-skills/act",
              "//api//plugins/install", "/api/%70lugins/install", "/api/x/../plugins/install", "/api/%2570lugins/install"]
REST = ["/api/cp/home/act", "/api/cp/emkay-home-lang/form", "/api/cp/skills/query", "/api/cp/emkay-home-skills/query",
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
    from emkay_home import house, settings
    restarts = []
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(house, "restart_ovos", lambda: restarts.append(1))
    (tmp_path / "mycroft.conf").write_text('{"skills": {"blacklisted_skills": ["ovos-skill-x.y"]}}')
    panel.prepare()
    panel.prepare()
    assert panel._load()["skills"]["blacklisted_skills"] == ["ovos-skill-x.y", panel.STORE_BY_VOICE] and len(restarts) == 1

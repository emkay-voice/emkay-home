"""The skills in the house (shelf.py): where each came from, how it is, on and off, and what can be removed."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import asks, house, kept, settings, shelf, skills, terminal  # noqa: E402

HERE = {n: {"name": n, "version": "1.0", "ids": [f"{n}.x"], "summary": "", "folder": n == "ovos-skill-old"}
        for n in ("ovos-skill-weather", "ovos-skill-molbo", "ovos-skill-lamp", "ovos-skill-old")}


@pytest.fixture
def the_house(tmp_path, monkeypatch):
    """Weather came with it, Molbo is from the store, the lamp was made here and Old was, but is taken away."""
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(skills, "ROOT", tmp_path / "emkay-skills")
    (tmp_path / kept.HERE).write_text(json.dumps(HERE))
    kept.save(tmp_path, {"items": [{"name": "ovos-skill-molbo", "version": "1.0", "state": "ok"},
                                   {"name": "ovos-skill-late", "version": "2.0", "state": "failed"}], "house": []})
    rev = tmp_path / "emkay-skills" / "ovos-skill-lamp" / "1"
    rev.mkdir(parents=True)
    (rev / "blocks.json").write_text(json.dumps({"title": "The lamp", "skillId": "ovos-skill-lamp.x"}))
    bus = {"running": {f"{n}.x": {"active": True} for n in HERE}, "asked": [], "restarts": 0}

    def ask(what, data=None, **_):
        bus["asked"].append(what)
        if what == "skillmanager.list":
            return bus["running"]
        bus["running"][data["skill"]]["active"] = what == "skillmanager.activate"
        return {}
    monkeypatch.setattr(terminal, "ask", ask)
    monkeypatch.setattr(house, "restart_ovos", lambda: bus.update(restarts=bus["restarts"] + 1))
    shelf._gone.clear()
    shelf._starting.clear()
    return bus


def now():
    return {s["package"]: (s["from"], s["state"]) for s in shelf.everything()}


def test_where_each_came_from(the_house):
    assert now() == {"ovos-skill-weather": ("house", "on"), "ovos-skill-molbo": ("hand", "on"),
                     "ovos-skill-lamp": ("own", "on"), "ovos-skill-late": ("hand", "failed")}
    the_house["running"] = None
    assert now()["ovos-skill-weather"] == ("house", "")


def test_off_and_on_at_once(the_house):
    assert shelf.turn("ovos-skill-weather", False) and now()["ovos-skill-weather"][1] == "off"
    assert not the_house["running"]["ovos-skill-weather.x"]["active"]
    assert shelf.turn("ovos-skill-weather", True) and now()["ovos-skill-weather"][1] == "on"
    assert not the_house["restarts"]


def test_one_that_was_off_when_ovos_started(the_house):
    shelf.turn("ovos-skill-weather", False)
    lost = the_house["running"].pop("ovos-skill-weather.x")
    shelf.turn("ovos-skill-weather", True)
    assert the_house["restarts"] == 1 and now()["ovos-skill-weather"][1] == "coming"
    the_house["running"]["ovos-skill-weather.x"] = {**lost, "active": True}
    assert now()["ovos-skill-weather"][1] == "on"


def test_only_your_own_can_be_removed(the_house, monkeypatch):
    asked = []

    async def job(path, package, lines, every=0):
        asked.append((path, package))
        return True
    monkeypatch.setattr(asks, "job", job)

    async def go():
        loop = asyncio.get_running_loop()
        assert not await shelf.remove("ovos-skill-weather", loop) and not await shelf.remove("ovos-skill-none", loop)
        for n in ("ovos-skill-molbo", "ovos-skill-lamp", "ovos-skill-late"):
            assert await shelf.remove(n, loop)
    asyncio.run(go())
    assert asked == [("/api/plugins/uninstall", "ovos-skill-molbo")]
    assert "ovos-skill-molbo" not in now() and "ovos-skill-late" not in now()

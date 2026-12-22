"""What comes with the house, also in one from before (defaults.py, and kept.py's move)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import defaults, house, kept, settings  # noqa: E402
from test_kept import Core, pkg  # noqa: E402

FIRST = """# Emkay's skills, for the house
ovos-core[skills-essential,skills-internet,skills-audio]
ovos-skill-geography
ovos-skill-morse-code
ovos-skill-icanhazdadjokes
ovos-openai-plugin  # the house's assistant (assistant.py)
ovos-skill-by-me
/home/ovos/.config/mycroft/emkay-skills/lamp/1  # emkay-home lamp
"""
NOW = "# now\novos-skill-geography>=0.1\novos-skill-date-time\novos-skill-karaoke\novos-phal-plugin-midi\n"


@pytest.fixture
def old(tmp_path, monkeypatch):
    conf = tmp_path / "home" / ".config/mycroft"
    conf.mkdir(parents=True)
    monkeypatch.setattr(settings, "OVOS_CONFIG", conf)
    monkeypatch.setattr(defaults, "FILE", tmp_path / "data" / "defaults.json")
    (tmp_path / "profile").mkdir()
    (tmp_path / "profile" / "skills.list").write_text(NOW)
    monkeypatch.setattr(house, "PROFILE", tmp_path / "profile")
    restarts = []
    monkeypatch.setattr(house, "restart_ovos", lambda: restarts.append(1))
    (conf / "skills.list").write_text(FIRST)
    (conf / "mycroft.conf").write_text(json.dumps({"skills": {"blacklisted_skills": ["ovos-skill-ddg.x"]}}))
    names = ["geography", "morse-code", "icanhazdadjokes", "date-time", "hello-world", "wikihow", "ddg"]
    (conf / kept.HERE).write_text(json.dumps({f"ovos-skill-{n}": {
        "name": f"ovos-skill-{n}", "version": "1.0", "ids": [f"ovos-skill-{n}.x"], "summary": "", "folder": False} for n in names}))
    return conf, restarts


def lines(conf):
    return [ln for ln in (conf / "skills.list").read_text().splitlines() if ln and ln[0] != "#"]


def test_an_old_house_follows(old, tmp_path):
    conf, restarts = old
    assert defaults.follow(False) and len(restarts) == 1
    assert lines(conf) == ["ovos-skill-geography>=0.1", "ovos-openai-plugin  # the house's assistant (assistant.py)",
                           "ovos-skill-by-me", "/home/ovos/.config/mycroft/emkay-skills/lamp/1  # emkay-home lamp",
                           "ovos-skill-date-time", "ovos-skill-karaoke", "ovos-phal-plugin-midi"]
    assert defaults.new() == ["ovos-skill-karaoke"]       # date-time was there, brought by the group
    moved = json.loads((conf / kept.MOVED).read_text())
    assert sorted(i["name"] for i in moved["handed"]) == ["ovos-skill-morse-code", "ovos-skill-wikihow"]
    assert sorted(moved["dropped"]) == ["ovos-skill-ddg", "ovos-skill-hello-world", "ovos-skill-icanhazdadjokes"]
    # the next start: nothing more to do, and what is seen isn't new
    assert not defaults.follow(False) and len(restarts) == 1
    defaults.seen()
    assert defaults.new() == []


def test_a_part_of_the_house_asks_by_name(old):
    """A line with a version is the package too: it isn't added again at every start, with a restart each time."""
    conf, restarts = old
    defaults.follow(False)
    was = lines(conf)
    assert not house.need("ovos-skill-geography", "ovos-PHAL-plugin-midi") and lines(conf) == was
    assert house.need("ovos-openai-plugin", "ovos-new", why="new") and lines(conf) == [*was, "ovos-new  # new"]
    # what an earlier version wrote twice is one line again, and then it is quiet
    (conf / "skills.list").write_text("\n".join([*was, "ovos-skill-geography", "ovos-skill-geography>=0.1"]) + "\n")
    assert defaults.follow(False) and lines(conf) == was
    assert not defaults.follow(False) and len(restarts) == 2


def test_what_is_taken_out_by_hand_stays_out(old):
    conf, _ = old
    defaults.follow(False)
    (conf / "skills.list").write_text("\n".join(ln for ln in lines(conf) if "karaoke" not in ln) + "\n")
    assert not defaults.follow(False) and not [ln for ln in lines(conf) if "karaoke" in ln]


def test_a_new_house_has_nothing_new(old):
    conf, restarts = old
    (conf / "skills.list").write_text(NOW)
    assert not defaults.follow(True) and not defaults.follow(False) and defaults.new() == [] and not restarts


def removing(core):
    core.gone = []
    core.remove = lambda names: [core.gone.append(n) or core.box.pop(n) for n in names]
    return core


def test_what_left_the_list_is_yours(old, tmp_path):
    """In the same container and in the next one, and a watch from before the update can't undo it."""
    conf, _ = old
    core = removing(Core(tmp_path, "one"))
    for n in json.loads((conf / kept.HERE).read_text()):
        core.box[n] = pkg(n)
    core.start()
    defaults.follow(False)
    kept.save(conf, {"items": [], "house": []})
    core.start()
    core.look()
    mine = [i["name"] for i in kept.load(conf)["items"]]
    assert mine == ["ovos-skill-morse-code", "ovos-skill-wikihow"] and not (conf / kept.MOVED).exists()
    assert sorted(core.gone) == ["ovos-skill-ddg", "ovos-skill-hello-world", "ovos-skill-icanhazdadjokes"]
    after = removing(Core(tmp_path, "two"))
    after.start()
    after.look()
    assert {*mine, "ovos-skill-karaoke"} <= set(after.box) and [i["name"] for i in kept.load(conf)["items"]] == mine

"""The pages of what was installed by hand, in the panel (panelpages.py), and that the panel takes the house's own."""
import json
import queue
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import kept, panelpages  # noqa: E402

HOME = Path(__file__).parent.parent / "emkay_home"


def house(folder, skills=(), items=(), folders=()):
    (folder / kept.HERE).write_text(json.dumps(
        {n: {"name": n, "version": "1.0", "ids": [n + ".x"], "summary": "", "folder": n in folders} for n in skills}))
    kept.save(folder, {"items": [i if isinstance(i, dict) else {"name": i, "spec": i, "state": "ok"} for i in items]})


def mirror(listed=()):
    """ovos_webui.mirror, as much of it as is used: it knows skills by their name, and has emkay-home itself."""
    m = SimpleNamespace(listed=lambda: list(listed), folder=lambda: Path("/pages"), started=[],
                        worth_copying=lambda name, where=None: name.startswith("ovos-skill-"),
                        _own=lambda name, where: name == "emkay-home")
    m.start = lambda bus, where: SimpleNamespace(jobs=queue.Queue()) if where else None
    return m


def test_what_is_installed_by_hand(tmp_path):
    house(tmp_path, ["ovos-skill-tv", "ovos-skill-lamp", "ovos-skill-git"],
          ["ovos-tv-provider-dr", {"name": "ovos-skill-late", "spec": "ovos-skill-late", "state": "failed"},
           {"name": "ovos-skill-git", "spec": "ovos-skill-git @ git+https://github.com/a/b", "state": "ok"}],
          folders=["ovos-skill-lamp"])
    assert set(panelpages.by_hand(tmp_path)) == {"ovos-skill-tv", "ovos-tv-provider-dr"}


def test_a_house_without_notes(tmp_path):
    assert panelpages.by_hand(tmp_path) == {} and panelpages.stamp(tmp_path) == (0, 0)


def test_the_panel_copies_them_too(tmp_path):
    house(tmp_path, ["ovos-skill-weather", "ovos-skill-tv"], ["ovos-tv-provider-dr"])
    m = mirror(["ovos-skill-weather", "ovos-teacher-core"])
    panelpages.follow(m, tmp_path)
    assert m.listed() == ["ovos-skill-weather", "ovos-teacher-core", "ovos-skill-tv", "ovos-tv-provider-dr"]
    assert m.worth_copying("ovos-tv-provider-dr") and m.worth_copying("ovos-teacher-core")
    assert not m.worth_copying("requests") and not m.worth_copying("emkay-home")
    assert m.start(None, None) is None


def test_new_and_gone(tmp_path):
    m, jobs = mirror(["ovos-skill-weather"]), queue.Queue()
    house(tmp_path, ["ovos-skill-weather"])
    now = panelpages.look(m, jobs, tmp_path, panelpages.by_hand(tmp_path))
    assert jobs.empty()
    house(tmp_path, ["ovos-skill-weather", "ovos-skill-tv"])
    now = panelpages.look(m, jobs, tmp_path, now)
    assert jobs.get_nowait() == ("catch_up", None) and jobs.empty()
    house(tmp_path, [])         # the weather is on the house's list, so its page stays
    panelpages.look(m, jobs, tmp_path, now)
    assert jobs.get_nowait() == ("uninstall", ["ovos-skill-tv"]) and jobs.empty()


@pytest.mark.parametrize("page", sorted(HOME.glob("controlpanel*.json")), ids=lambda p: p.name)
def test_the_panel_takes_the_page(page):
    """A row's text and a list's meta are labels: a bare "{field}" makes the panel leave the whole page out."""
    key = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    for block in json.loads(page.read_text()).get("blocks", []):
        for label in [block.get("meta"), *(r.get("text") for r in block.get("rows", []))]:
            if label is not None:
                assert key.match(label["key"] if isinstance(label, dict) else label), label

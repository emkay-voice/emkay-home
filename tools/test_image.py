"""A house on a ready-made image, and its updates (emkay_home/image.py).

    python -m pytest tools/test_image.py
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import image, settings  # noqa: E402


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "REQUESTS", tmp_path)

    def say(state, **more):
        (tmp_path / image.FILE).write_text(json.dumps({"state": state, "version": "dev", "build": "202612221900-abc1234", **more}))
    say.asked = lambda: sorted(p.name for p in tmp_path.glob("update-*"))
    return say


def test_an_ordinary_house_has_none_of_it(machine):
    assert image.status() == {"image": False}
    image.ask("check")
    assert machine.asked() == []


def test_a_newer_one_is_offered_and_asked_for_once(machine):
    machine("idle")
    s = image.status()
    assert s["can_check"] and not s["can_update"] and s["name"] == "202612221900-abc1234"
    image.ask("apply")
    assert machine.asked() == []                    # there is none yet
    machine("new", new="0.2.0", new_build="x")
    s = image.status()
    assert s["can_update"] and s["new"] == "0.2.0"
    image.ask("apply")
    assert machine.asked() == ["update-apply"]


@pytest.mark.parametrize("state", image.BUSY)
def test_while_it_works_it_is_left_alone(machine, state):
    machine(state)
    image.ask("check"), image.ask("apply")
    assert machine.asked() == []


def test_half_a_file_is_no_answer(machine):
    (settings.REQUESTS / image.FILE).write_text("{")
    assert image.status() == {"image": False}

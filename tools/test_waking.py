"""The first question after a start is understood (waking.py): the slow ones are asked first."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import settings, waking  # noqa: E402

PIPELINE = ["ovos-converse-pipeline-plugin", "ovos-padatious-pipeline-plugin-high", "ovos-m2v-pipeline-high",
            "ovos-fallback-pipeline-plugin-low"]


class Bus:
    """An intent service whose matchers understand nothing the first times."""

    def __init__(self, sleepy):
        self.sleepy, self.asked = dict(sleepy), []

    def wait_for_response(self, message, answer, timeout):
        stage = [p for p in PIPELINE if p not in message.data["exclude_pipeline"]]
        self.asked.append((stage, message.data["utterance"], message.data["lang"]))
        self.sleepy[stage[0]] = left = self.sleepy.get(stage[0], 0) - 1
        return types.SimpleNamespace(data={"intent": None if left >= 0 else {"intent_name": "what_time_is_it"}})


@pytest.fixture
def house(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(waking.time, "sleep", lambda s: None)
    waking.asleep()
    waking._started.clear()

    def write(**conf):
        (tmp_path / "mycroft.conf").write_text(json.dumps(conf))
    return write


def test_each_is_asked_by_itself_until_it_knows(house):
    house(lang="da-dk", intents={"pipeline": PIPELINE})
    bus = Bus({PIPELINE[1]: 1, PIPELINE[2]: 2})
    waking.wake(bus)
    assert waking.awake()
    assert bus.asked == [([PIPELINE[1]], "hvad er klokken", "da-dk")] * 2 + [([PIPELINE[2]], "hvad er klokken", "da-dk")] * 3


def test_a_house_where_nobody_tells_the_time_is_awake_after_a_while(house, monkeypatch):
    house(lang="en-us", intents={"pipeline": PIPELINE})
    monkeypatch.setattr(waking, "PATIENCE", -1)
    waking.wake(Bus({PIPELINE[1]: 99, PIPELINE[2]: 99}))
    assert waking.awake()


def test_started_again_meanwhile(house):
    house(lang="en-us", intents={"pipeline": PIPELINE})
    waking._started.set()
    waking.wake(Bus({PIPELINE[1]: 1}))
    assert not waking.awake()


def test_every_language_of_the_house_has_its_question():
    assert {lang[:2] for lang in settings.LANGS} <= set(waking.QUESTION)

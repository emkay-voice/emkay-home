"""The first question after a start is understood (waking.py): the slow ones are asked first."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import settings, waking  # noqa: E402

PIPELINE = ["ovos-converse-pipeline-plugin", "ovos-ocp-pipeline-plugin-high", "ovos-padatious-pipeline-plugin-high", "ovos-m2v-pipeline-high",
            "ovos-fallback-pipeline-plugin-low"]
M2V = "ovos-m2v-pipeline-high"


class Bus:
    """An intent service where Model2Vec understands nothing the first times."""

    def __init__(self, sleepy):
        self.sleepy, self.asked = sleepy, []

    def wait_for_response(self, message, answer, timeout):
        if message.msg_type == "mycroft.skills.train":
            self.asked.append("train")
            return types.SimpleNamespace(data={})
        pipeline = json.loads((settings.OVOS_CONFIG / "mycroft.conf").read_text())["intents"]["pipeline"]
        [stage] = [p for p in pipeline if p not in message.data["exclude_pipeline"]]
        self.asked.append((stage, message.data["utterance"], message.data["lang"]))
        if stage == M2V:
            self.sleepy -= 1
        return types.SimpleNamespace(data={"intent": {"intent_name": "time"} if stage == M2V and self.sleepy < 0 else None})


@pytest.fixture
def house(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(waking.time, "sleep", lambda s: None)
    waking.asleep()
    waking._started.clear()

    def write(**conf):
        (tmp_path / "mycroft.conf").write_text(json.dumps(conf))
    return write


def test_everybody_slow_is_asked_and_model2vec_until_it_knows(house):
    house(lang="da-dk", intents={"pipeline": PIPELINE})
    bus = Bus(2)
    waking.wake(bus)
    assert waking.awake()
    asked = [(p, "hvad er klokken", "da-dk") for p in (M2V, M2V, M2V, PIPELINE[1], PIPELINE[2])]
    assert bus.asked == asked[:3] + ["train"] + asked[3:]


def test_a_house_where_nobody_tells_the_time_is_awake_after_a_while(house, monkeypatch):
    house(lang="en-us", intents={"pipeline": PIPELINE})
    monkeypatch.setattr(waking, "PATIENCE", -1)
    waking.wake(Bus(99))
    assert waking.awake()


def test_started_again_meanwhile(house):
    house(lang="en-us", intents={"pipeline": PIPELINE})
    waking._started.set()
    waking.wake(Bus(1))
    assert not waking.awake()


def test_every_language_of_the_house_has_its_question():
    assert {lang[:2] for lang in settings.LANGS} <= set(waking.QUESTION)


def test_awake_before_padatious_has_trained(house, monkeypatch):
    house(lang="en-us", intents={"pipeline": PIPELINE})
    seen = []

    class Slow(Bus):
        def wait_for_response(self, message, answer, timeout):
            if message.msg_type == "mycroft.skills.train":
                seen.append(waking.awake())
            return super().wait_for_response(message, answer, timeout)
    waking.wake(Slow(1))
    house(lang="en-us", intents={"pipeline": [p for p in PIPELINE if p != M2V]})
    waking.asleep()
    waking.wake(Slow(0))
    assert seen == [True, False] and waking.awake()

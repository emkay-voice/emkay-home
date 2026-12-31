"""The people of the house (people.py): the plugin turned on, whose an Emkay is, and those the home knows."""
import json
import sys
import threading
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import emkays, hive, home, house, peers, people, settings  # noqa: E402

KITCHEN, TABLET = hive.client_id("kitchen-key"), hive.client_id("tablet-key")


class Bus:
    """The house's bus with ovos-people-plugin and a teacher on it, as far as this needs them."""

    def __init__(self):
        self.ears, self.sent = {}, []
        self.connected_event = threading.Event()
        self.connected_event.set()
        self.people, self.devices, self.now, self.lessons = {}, {}, {}, [{"id": "k1", "name": "Emma", "teacher": "math", "at": 5, "where": f"emkay-{KITCHEN}", "right": 14, "total": 20}]

    def on(self, name, ear):
        self.ears.setdefault(name, []).append(ear)

    def remove(self, name, ear):
        self.ears[name].remove(ear)

    def answer(self, name, d):
        if name == "ovos.people.get":
            return {"ok": True, "people": [{"id": i, "manages": False, "picture": "", "pictures": False, **p} for i, p in self.people.items()], "devices": self.devices}
        if name == "ovos.people.set":
            i = d.get("id") or f"p{len(self.people) + 1}"
            self.people.setdefault(i, {}).update({k: v for k, v in d.items() if k != "id"})
            return {"ok": True, "id": i}
        if name == "ovos.people.approve":
            return {"ok": self.people.get(d["id"], {}).pop("waiting", None) is True}
        if name == "ovos.people.remove":
            return {"ok": self.people.pop(d["id"], None) is not None}
        if name == "ovos.people.device.set":
            self.devices[d["device"]] = d.get("id")
            return {"ok": True}
        if name == "ovos.people.pictures.set":
            self.people[d["id"]]["pictures"] = bool(d["pictures"])
            return {"ok": True}
        if name == "ovos.people.vouch":
            self.now[d["device"]] = (d["id"], 5)
            return {"ok": True}
        if name == "ovos.people.here.set":
            self.now.pop(d["device"], None)
            return {"ok": True}
        if name == "ovos.people.here.get":
            who = self.now.get(d["device"], (None, 0))
            return {"ok": True, "id": who[0], "level": who[1]}
        if name == "ovos.teacher.math.aside.list":
            return {"items": self.lessons}
        if name == "ovos.teacher.math.aside.settle":
            left = [x for x in self.lessons if x["id"] != d["id"]]
            done, self.lessons = len(left) < len(self.lessons), left
            return {"done": done}
        return None

    def emit(self, message):
        self.sent.append(message)
        got = self.answer(message.msg_type, message.data)
        if got is not None:
            for ear in list(self.ears.get(f"{message.msg_type}.response", [])):
                ear(types.SimpleNamespace(data=got, context={}))

    def wait_for_response(self, message, reply_type, timeout):
        got = self.answer(message.msg_type, message.data)
        return None if got is None else types.SimpleNamespace(data=got)


@pytest.fixture
def the_house(monkeypatch, tmp_path):
    bus, restarts, there = Bus(), [], []
    monkeypatch.setattr(settings, "OVOS_CONFIG", tmp_path)
    monkeypatch.setattr(settings, "CLOUD", False)
    monkeypatch.setattr(people, "FILE", tmp_path / "data" / "people.json")
    monkeypatch.setattr(house, "restart_ovos", lambda: restarts.append(1))
    monkeypatch.setitem(people._bus, "bus", bus)
    monkeypatch.setattr(people, "_teachers", {"math": {"en-US": "maths", "da-DK": "matematik"}})
    monkeypatch.setattr(emkays, "known", lambda cid: cid in (KITCHEN, TABLET, "peer:x"))
    monkeypatch.setattr(hive, "devices", lambda: {KITCHEN: "hive:1", TABLET: "hive:2"})
    monkeypatch.setattr(emkays, "everything", lambda: {"emkays": [{"id": KITCHEN, "name": "Kitchen", "how": "house", "here": True},
                                                                  {"id": TABLET, "name": "Tablet", "how": "house", "here": False},
                                                                  {"id": "peer:x", "name": "Phone", "how": "self", "here": True}]})
    plugin = types.SimpleNamespace(lock=threading.RLock(), home=types.SimpleNamespace(as_dict=lambda: {"people": there}),
                                   _brands_list=lambda: [{"name": "homeassistant", "display_name": "Home Assistant"}])
    monkeypatch.setitem(home._home, "plugin", plugin)
    (tmp_path / "skills.list").write_text("ovos-skill-weather\novos-people-plugin>=0.1.0a3\n")
    return types.SimpleNamespace(bus=bus, restarts=restarts, there=there, conf=tmp_path / "mycroft.conf")


def test_a_house_from_before_gets_it_turned_on_once(the_house):
    the_house.conf.write_text(json.dumps({"lang": "da-dk", "intents": {"pipeline": ["ovos-stop-pipeline-plugin-high", "mine"]}}))
    assert people.ensure() and not people.ensure()
    conf = json.loads(the_house.conf.read_text())
    assert conf["intents"]["pipeline"] == ["ovos-people-pipeline-plugin", "ovos-stop-pipeline-plugin-high", "mine"]
    assert conf["utterance_transformers"] == {"ovos-people-plugin": {}} and conf["lang"] == "da-dk" and the_house.restarts == [1]


def test_a_new_house_has_it_from_the_start(the_house):
    the_house.conf.write_text((house.PROFILE / "mycroft.conf").read_text())
    assert not people.ensure() and not the_house.restarts


def test_taken_off_the_list_by_hand_it_stays_off(the_house):
    (settings.OVOS_CONFIG / "skills.list").write_text("ovos-skill-weather\n")
    the_house.conf.write_text("{}")
    assert not people.ensure() and the_house.conf.read_text() == "{}"


def test_it_is_lent_to_the_emkays_that_think_for_themselves(the_house):
    assert "ovos.people.house" in peers.config()["offer"] and "ovos.people.house" in peers.LENT
    (settings.OVOS_CONFIG / "skills.list").write_text("ovos-skill-weather\n")
    assert "ovos.people.house" not in peers.config()["offer"]


def test_no_voices_and_faces_in_a_cloud_house(the_house, monkeypatch):
    own = {"verifiers": {"voices": "seen", "cards": "proved"}, "minutes": 5}
    the_house.conf.write_text(json.dumps({"utterance_transformers": {"ovos-people-plugin": own}}))
    people.ensure()
    assert people._conf()["utterance_transformers"]["ovos-people-plugin"] == own
    monkeypatch.setattr(settings, "CLOUD", True)
    assert people.ensure()
    assert people._conf()["utterance_transformers"]["ovos-people-plugin"] == {"verifiers": {"cards": "proved"}, "minutes": 5}


def test_the_kind_of_place_moves_the_switches_and_only_then_restarts(the_house):
    the_house.conf.write_text((house.PROFILE / "mycroft.conf").read_text())
    now = people.everything()
    assert (now["kind"], now["show"], now["new"], now["age"]) == ("home", True, "ask", True)
    assert people.place("school") and people.newcomers() == ("approve", True) and the_house.restarts == [1]
    own = people._conf()["utterance_transformers"]["ovos-people-plugin"]
    assert own == {"new_people": "approve", "ask_age": True} or own == {"new_people": "approve"}
    assert people.place("company") and not people.shown() and people.newcomers() == ("off", False) and the_house.restarts == [1, 1]
    assert people.place(show=True) and people.shown() and people.everything()["kind"] == "company"
    assert people.place("company") and people.shown()       # the same again leaves the switches alone
    assert not people.place("castle") and not people.place(new="maybe")
    assert len(the_house.restarts) == 3


def test_somebody_new_is_set_on_its_own(the_house):
    the_house.conf.write_text((house.PROFILE / "mycroft.conf").read_text())
    assert people.place(new="approve") and people.newcomers() == ("approve", True) and the_house.restarts == [1]
    assert people.place(age=False) and people.newcomers() == ("approve", False) and the_house.restarts == [1, 1]
    assert people.place(new="approve", age=False) and the_house.restarts == [1, 1]     # nothing changed
    assert people.everything()["kind"] == "home"


def test_somebody_who_said_hello_waits_for_a_yes(the_house):
    the_house.bus.people["p9"] = {"name": "Peter", "age": 9, "added": "self", "waiting": True}
    peter = people.everything()["people"][0]
    assert peter["waiting"] and peter["added"] == "self" and peter["age"] == 9
    assert people.approve("p9") and "waiting" not in the_house.bus.people["p9"] and not people.approve("p9")
    assert not people.approve("")


def test_a_year_of_birth(the_house):
    year = people.time.localtime().tm_year
    assert people.put(name="Emma", born=year - 9) and the_house.bus.people["p1"]["born"] == year - 9
    assert people.put("p1", born="") and the_house.bus.people["p1"]["born"] == year - 9      # can't be taken away
    for wrong in (year + 1, year - 121, "2017", True, 2017.0):
        assert not people.put("p1", born=wrong)
    assert people.put("p1", born=year - 120)


def test_whose_an_emkay_is_and_who_is_at_it(the_house):
    assert people.put(name="  Emma ", manages=False, picture="cat") and not people.put(name="Emil", picture="skull")
    emma = people.everything()["people"][0]
    assert emma["name"] == "Emma" and emma["picture"] == "cat"
    assert people.give(TABLET, emma["id"]) and people.at(KITCHEN, emma["id"]) and not people.at("peer:y", emma["id"])
    assert people.everything()["emkays"] == [{"id": KITCHEN, "name": "Kitchen", "whose": "", "now": emma["id"], "level": 5},
                                             {"id": TABLET, "name": "Tablet", "whose": emma["id"], "now": "", "level": 0},
                                             {"id": "peer:x", "name": "Phone", "whose": "", "now": "", "level": 0}]
    # one that thinks for itself is an Emkay like the others
    assert people.give("peer:x", emma["id"]) and people.at("peer:x", emma["id"]) and the_house.bus.devices["peer:x"] == emma["id"]
    assert people.everything()["emkays"][2] == {"id": "peer:x", "name": "Phone", "whose": emma["id"], "now": emma["id"], "level": 5}
    assert people.at(KITCHEN) and people.everything()["emkays"][0]["now"] == ""


def test_those_the_home_knows_are_offered_and_never_taken_for_somebody_else(the_house):
    anna, emma = ["homeassistant:person.anna"], ["homeassistant:person.emma"]
    the_house.there += [{"name": "Emma", "sources": emma}, {"name": "Anna", "sources": anna}]
    people.put(name="emma")
    known = people.everything()["known"]
    assert [(p["name"], p["hub"], p["same"]) for p in known] == [("Anna", "Home Assistant", ""), ("Emma", "Home Assistant", "p1")]
    assert not people.known(anna, "same", "p1")                 # nobody here is called Anna
    assert people.known(emma, "same", "p1") and people.known(anna, "add")
    now = people.everything()
    assert not now["known"] and [p["name"] for p in now["people"]] == ["Anna", "emma"]
    # another Emma moves in: the one here is somebody already
    the_house.there.append({"name": "Emma", "sources": ["homey:7"]})
    assert people.everything()["known"][0]["same"] == ""
    assert people.known(["homey:7"], "no") and not people.everything()["known"]
    # taken off the list isn't offered at once again
    assert people.remove("p1") and not people.everything()["known"]


def test_lessons_kept_aside(the_house):
    a = people.everything("da-dk")["aside"]
    assert a == [{"teacher": "math", "subject": "matematik", "id": "k1", "name": "Emma", "at": 5, "where": "Kitchen", "right": 14, "total": 20}]
    assert not people.settle("nobody", "k1", True) and people.settle("math", "k1", True)
    assert not people.everything()["aside"]


def test_only_the_emkay_it_is_about_is_told(the_house, monkeypatch):
    told = []
    monkeypatch.setattr(emkays, "_down", lambda cid, data, msg_type: told.append((cid, data["name"], msg_type)))
    for device in ("hive:2", "hive:9", "local"):
        people.tell(types.SimpleNamespace(msg_type="ovos.people.here.changed", data={"device": device, "name": "Emma"}))
    assert told == [(TABLET, "Emma", "ovos.people.here.changed")]


def test_three_pictures_of_those_there_are(the_house):
    people.put(name="Emma")
    assert people.three("p1", ["cat", "boat", "cat"]) and people.everything()["people"][0]["pictures"] is True
    for wrong in (["cat", "boat"], ["cat", "boat", "gun"], "cat", None, [1, 2, 3]):
        assert not people.three("p1", wrong)
    assert people.three("p1", []) and people.everything()["people"][0]["pictures"] is False


def test_what_they_learned_goes_only_when_asked(the_house, monkeypatch):
    asked, ask, answers = [], people._ask, {"done": True}
    monkeypatch.setattr(people, "_ask", lambda name, data=None, timeout=4: (asked.append(data) or answers) if name == "ovos.teacher.learner.forget" else ask(name, data, timeout))
    for name in ("Emma", "Emil", "emma", "Ida"):
        people.put(name=name)
    ids = {p["name"]: p["id"] for p in people.everything()["people"]}
    assert people.remove(ids["Emil"]) and not asked
    assert not people.remove(ids["Emma"], True) and not asked          # another Emma: hers would go too
    assert people.remove(ids["emma"]) and people.remove(ids["Emma"], True) and asked == [{"name": "emma"}]
    answers.clear()                                                    # no teacher answers: still on the list
    assert not people.remove(ids["Ida"], True) and [p["name"] for p in people.everything()["people"]] == ["Ida"]


def test_it_runs_without_the_plugin_and_the_home(the_house, monkeypatch):
    the_house.bus.connected_event.clear()          # ovos_core isn't up yet
    assert not people.everything()["running"]
    monkeypatch.setitem(people._bus, "bus", None)
    monkeypatch.setitem(home._home, "plugin", None)
    now = people.everything()
    assert not now["running"] and not now["people"] and not now["known"] and not now["aside"]
    assert not people.put(name="Emma") and not people.remove("p1")


def test_an_emkay_may_ask_who_is_at_it_and_no_more():
    assert {n for n in hive.ALLOWED if n.startswith("ovos.people.")} == {"ovos.people.here.get", "ovos.people.here.set", "ovos.people.confirm"}

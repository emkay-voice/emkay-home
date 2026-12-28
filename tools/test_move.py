"""The house moves (emkay_home/move.py): python -m pytest tools/test_move.py"""
import asyncio
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import house, kept, move, settings  # noqa: E402

PASSWORD = "a password for the file"


class House:
    """A house's folders, as both containers see them."""

    def __init__(self, root, monkeypatch):
        self.root, self.mp = root, monkeypatch
        self.at = {"DATA": root / "data", "OVOS_CONFIG": root / "ovos/.config/mycroft", "OVOS_SHARE": root / "ovos/.local/share/mycroft",
                   "OVOS_DATA": root / "ovos/.local/share",
                   "OVOS_STATE": root / "ovos/.local/state/mycroft", "SPEECH_CONFIG": root / "speech", "PERSONA_DIR": root / "personas"}
        self.hive = root / "hive"
        for p in [*self.at.values(), self.hive]:
            p.mkdir(parents=True, exist_ok=True)

    def here(self):
        for k, v in self.at.items():
            self.mp.setattr(settings, k, v)
        a = self.at
        ovos = {n: (a[k], move.OVOS[n][1]) for n, k in (("ovos-config", "OVOS_CONFIG"), ("ovos-share", "OVOS_SHARE"), ("ovos-data", "OVOS_DATA"), ("ovos-state", "OVOS_STATE"))}
        own = {"house": (a["DATA"], move.OWN["house"][1]), "speech": (a["SPEECH_CONFIG"], set()),
               "personas": (a["PERSONA_DIR"], set()), "hivemind": (self.hive, set())}
        self.mp.setattr(move, "OVOS", ovos)
        self.mp.setattr(move, "OWN", own)
        self.mp.setattr(move, "PARTS", {**ovos, **own})
        self.mp.setattr(move, "WORK", a["DATA"] / "move")
        return self

    def put(self, where, name, text):
        f = (self.at.get(where) or self.hive) / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text if isinstance(text, str) else json.dumps(text))

    def get(self, where, name):
        f = (self.at.get(where) or self.hive) / name
        return f.read_text() if f.exists() else None


@pytest.fixture
def houses(tmp_path, monkeypatch):
    old, new = House(tmp_path / "old", monkeypatch), House(tmp_path / "new", monkeypatch)
    old.put("DATA", "emkay-home.json", {"password": {"hash": "old"}, "lang": "da-dk"})
    old.put("DATA", "home/home.json", "the hubs")
    old.put("DATA", "network.jsonl", "a long log")
    old.put("OVOS_CONFIG", "mycroft.conf", {"lang": "da-dk", "webui": {"access_token": "old", "theme": "dark"}})
    old.put("OVOS_CONFIG", kept.FILE, {"items": [{"name": "ovos-skill-mine"}]})
    old.put("OVOS_CONFIG", kept.HERE, "{}")
    old.put("OVOS_CONFIG", "skills/a.b/settings.json", "mine")
    old.put("OVOS_SHARE", "filesystem/skills/a.b/notes.json", "what it remembers")
    old.put("OVOS_SHARE", "intent_cache/x.net", "made again")
    old.put("OVOS_DATA", "ovos-teacher-core/learners.json", "what Emma has learned")
    old.put("OVOS_STATE", "schedule.json", "the plans")
    old.put("OVOS_STATE", "bus.log", "a log")
    old.put("hive", "clients.json", "the Emkays")
    new.put("DATA", "emkay-home.json", {"password": {"hash": "new"}, "lang": "en-us"})
    new.put("OVOS_CONFIG", "mycroft.conf", {"lang": "en-us", "webui": {"access_token": "new", "hostnames": ["203.0.113.7"]}})
    new.put("OVOS_CONFIG", "skills/c.d/settings.json", "the new house's")
    new.put("OVOS_STATE", "schedule.json", "none")
    return old, new


def moved(new):
    """What the two containers do, one after the other."""
    core = kept.Core(new.root / "ovos", new.root / "container")
    core.move_in()
    assert move.finish()


def test_it_comes_along_and_the_new_house_keeps_its_door(houses):
    old, new = houses
    old.here()
    sealed = move.pack(PASSWORD)
    assert b"the hubs" not in sealed and b"clients.json" not in sealed
    new.here()
    move.lay_out(sealed, PASSWORD)
    assert json.loads(new.get("DATA", "emkay-home.json"))["lang"] == "en-us" and move.busy()     # nothing has happened yet
    moved(new)
    assert json.loads(new.get("DATA", "emkay-home.json")) == {"password": {"hash": "new"}, "lang": "da-dk"}
    conf = json.loads(new.get("OVOS_CONFIG", "mycroft.conf"))
    assert conf == {"lang": "da-dk", "webui": {"access_token": "new", "theme": "dark", "hostnames": ["203.0.113.7"]}}
    assert new.get("DATA", "home/home.json") == "the hubs" and new.get("hive", "clients.json") == "the Emkays"
    assert new.get("OVOS_SHARE", "filesystem/skills/a.b/notes.json") == "what it remembers"
    assert new.get("OVOS_DATA", "ovos-teacher-core/learners.json") == "what Emma has learned"
    assert new.get("OVOS_STATE", "schedule.json") == "the plans"
    assert "ovos-skill-mine" in new.get("OVOS_CONFIG", kept.FILE)
    for where, name in (("DATA", "network.jsonl"), ("OVOS_CONFIG", kept.HERE), ("OVOS_SHARE", "intent_cache/x.net"), ("OVOS_STATE", "bus.log")):
        assert new.get(where, name) is None, name
    # what was there is not gone
    assert json.loads(new.get("DATA", "move/before/house/emkay-home.json"))["lang"] == "en-us"
    assert new.get("OVOS_SHARE", "emkay-before/ovos-config/skills/c.d/settings.json") == "the new house's"
    assert not move.busy() and not move.finish()


def test_what_was_installed_by_hand_is_installed_again(houses, tmp_path):
    old, new = houses
    old.here()
    sealed = move.pack(PASSWORD)
    new.here()
    core = kept.Core(new.root / "ovos", new.root / "container")
    core.mark.parent.mkdir()
    core.mark.write_text('{"house": ["ovos-core"]}')
    move.lay_out(sealed, PASSWORD)
    core.move_in()
    assert "house" not in core.notes()          # as in a new container: start() installs the kept ones


def test_a_wrong_password_or_a_changed_file_opens_nothing(houses):
    old, new = houses
    old.here()
    sealed = move.pack(PASSWORD)
    new.here()
    for blob, password, why in ((sealed, "another password", "password"), (sealed[:-1] + bytes([sealed[-1] ^ 1]), PASSWORD, "password"),
                                (b"PK\x03\x04" + sealed, PASSWORD, "file"), (b"", PASSWORD, "file")):
        with pytest.raises(move.Refused, match=why):
            move.lay_out(blob, password)
    assert not move.busy() and not (new.at["DATA"] / "move/opening").exists()


@pytest.mark.parametrize("name", ["../../etc/x", "/etc/x", "house/../../x", "elsewhere/x", "house", "ovos-config/" + kept.SCRIPT, "house/move/in/x"])
def test_only_files_of_a_house(houses, name):
    houses[1].here()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for n in ("house/emkay-home.json", name):
            i = tarfile.TarInfo(n)
            i.size = 2
            t.addfile(i, io.BytesIO(b"{}"))
    with pytest.raises(move.Refused, match="file"):
        move.lay_out(move.seal(out.getvalue(), PASSWORD), PASSWORD)
    assert not move.busy()


def test_no_links(houses):
    houses[1].here()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        i = tarfile.TarInfo("house/x")
        i.type, i.linkname = tarfile.SYMTYPE, "/etc/passwd"
        t.addfile(i)
    with pytest.raises(move.Refused, match="file"):
        move.lay_out(move.seal(out.getvalue(), PASSWORD), PASSWORD)


def test_openvoiceos_that_never_comes_back_leaves_the_house_as_it_was(houses, monkeypatch):
    old, new = houses
    old.here()
    sealed = move.pack(PASSWORD)
    new.here()
    monkeypatch.setattr(house, "restart_ovos", lambda: None)
    move.lay_out(sealed, PASSWORD)
    asyncio.run(move.move_in(seconds=1))
    assert not move.busy() and not move.finish()
    assert json.loads(new.get("DATA", "emkay-home.json"))["lang"] == "en-us"

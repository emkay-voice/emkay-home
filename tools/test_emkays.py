"""The Emkays in the house (emkays.py): who is here, the room each stands in, and saying something on one."""
import sys
import threading
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from emkay_home import emkays, hive, home, house, peers  # noqa: E402

KEY, CID = "kitchen-key", hive.client_id("kitchen-key")
WAY = "Emkay::1::Kitchen"


def msg(data=None, **context):
    return types.SimpleNamespace(data=data or {}, context=context)


class Home:
    """The home's rooms and sites, as ovos-PHAL-plugin-home keeps them."""
    def __init__(self):
        self.rooms = {"home:stue": {"id": "home:stue", "name": "Stue"}}
        self.sites = {}

    def site_room(self, site):
        return self.sites.get(site)

    def update_site(self, site, room=""):
        self.sites[site] = room

    def update_room(self, room_id, name=None):
        rid = f"home:{name.lower()}"
        self.rooms[rid] = {"id": rid, "name": name}
        return rid


@pytest.fixture
def the_house(monkeypatch):
    the_home, sent = Home(), []
    monkeypatch.setitem(home._home, "plugin", types.SimpleNamespace(home=the_home, lock=threading.RLock()))
    known = {"tab": {"offers": {"ovos.intercom": {}}}, "old": {"offers": {}}}
    monkeypatch.setitem(peers._peers, "plugin", types.SimpleNamespace(exchange=types.SimpleNamespace(known=known)))
    monkeypatch.setattr(peers, "emkays", lambda: [{"id": "tab", "name": "Tablet", "online": True, "control": False},
                                                 {"id": "old", "name": "Old", "online": True, "control": True}])
    monkeypatch.setattr(hive, "list_clients", lambda: [{"id": CID, "name": "Kitchen", "last_seen": 5}, {"id": "c0de", "name": "Emkay Code", "last_seen": None}])
    monkeypatch.setattr(house, "load_state", lambda: {"code_clients": ["c0de"]})
    monkeypatch.setitem(emkays._bus, "bus", types.SimpleNamespace(emit=sent.append))
    emkays.nobody()
    emkays._site.clear()
    return the_home, sent


def one(cid):
    return next(e for e in emkays.everything()["emkays"] if e["id"] == cid)


def test_who_is_here(the_house):
    assert not one(CID)["here"] and not one(CID)["say"] and one("c0de")["how"] == "code"
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    assert one(CID)["here"] and not one(CID)["say"]      # its way back isn't known until it says something
    emkays.heard(msg(source=f"{WAY}::abc", session={"site_id": "emkay"}))
    assert one(CID)["say"]
    # two tabs with the same key: here until both are gone
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    emkays.left(msg({"key": KEY, "peer": f"{WAY}::def"}))
    assert one(CID)["here"]
    # it comes again at once, and is heard before the old connection is said to be gone
    emkays.heard(msg(source=f"{WAY}::new"))
    emkays.left(msg({"key": KEY, "peer": f"{WAY}::abc"}))
    assert one(CID)["here"] and one(CID)["say"]
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    emkays.left(msg({"key": KEY, "peer": f"{WAY}::new"}))
    assert not one(CID)["here"] and not one(CID)["say"]


def test_heard_before_it_came(the_house):
    """The bus' handlers run side by side: its first message can be there first."""
    emkays.heard(msg(source=f"{WAY}::abc"))
    assert not one(CID)["say"]
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    assert one(CID)["here"] and one(CID)["say"]


def test_a_room(the_house):
    the_home, _ = the_house
    assert emkays.put(CID, "home:stue") and one(CID)["room"] == "home:stue"
    assert the_home.sites == {f"emkay-{CID}": "home:stue"}
    assert emkays.put("peer:tab", name=" Køkken ") and the_home.sites["emkay-tab"] == "home:køkken"
    assert emkays.put(CID, name="stue") and one(CID)["room"] == "home:stue"      # the one there is
    assert not emkays.put(CID, "home:gone") and not emkays.put("nobody", "home:stue")
    assert emkays.put(CID) and not one(CID)["room"]


def test_one_with_a_site_of_its_own(the_house):
    the_home, _ = the_house
    emkays.put(CID, "home:stue")
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    emkays.heard(msg(source=f"{WAY}::abc", session={"site_id": "mark2"}))
    assert the_home.sites["mark2"] == "home:stue" and one(CID)["room"] == "home:stue"


def test_say_it_there_only(the_house):
    _, sent = the_house
    assert not emkays.say(CID, "Hi")
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    emkays.heard(msg(source=f"{WAY}::abc"))
    assert emkays.say(CID, "Hi")
    assert sent[0].msg_type == "hive.send.downstream" and sent[0].data["peer"] == f"{WAY}::abc"
    assert sent[0].data["payload"]["data"]["utterance"] == "Hi"
    assert emkays.say("peer:tab", "Hi") and sent[1].context["peers_to"] == "tab"
    assert not emkays.say("peer:old", "Hi")


def test_what_a_borrower_asks_comes_from_its_room():
    asked = []
    exchange = types.SimpleNamespace(_lender_request=lambda link, frame: asked.append(frame))
    peers.use_rooms(exchange)
    link = types.SimpleNamespace(device="tab")
    ask = lambda t, site: exchange._lender_request(link, {"id": "1", "message": {  # noqa: E731
        "type": t, "data": {"site_id": site}, "context": {"session": {"site_id": site, "lang": "da-DK"}}}})
    ask("ovos.home.find", "unknown")
    ask("ovos.home.find", "bedroom")
    ask("ovos.calendar.get", "unknown")
    sites = [(f["message"]["data"]["site_id"], f["message"]["context"]["session"]["site_id"]) for f in asked]
    assert sites == [("emkay-tab", "emkay-tab"), ("bedroom", "bedroom"), ("unknown", "unknown")]
    assert asked[0]["message"]["context"]["session"]["lang"] == "da-DK"


def test_one_emkay_that_thinks_in_the_house_or_for_itself(the_house, monkeypatch):
    """It is on the page once, the way it is here now, and its room goes with it (peers.think_in_house)."""
    state, gone, online = {"code_clients": ["c0de"]}, [], {"tab": True}
    monkeypatch.setattr(house, "load_state", lambda: dict(state))
    monkeypatch.setattr(house, "save_state", state.update)
    monkeypatch.setattr(hive, "delete_client", lambda cid: gone.append(cid) or True)
    monkeypatch.setattr(peers, "emkays", lambda: [{"id": "tab", "name": "Kitchen", "online": online["tab"], "control": True}])
    ids = lambda: [e["id"] for e in emkays.everything()["emkays"] if e["how"] != "code"]  # noqa: E731
    emkays.put("peer:tab", "home:stue")
    emkays.pair_up("tab", CID)
    assert emkays.twin(CID) == "peer:tab" and emkays.twin("peer:tab") == CID and emkays.twin("c0de") == ""
    assert ids() == ["peer:tab"] and one("peer:tab")["room"] == "home:stue"
    online["tab"] = False
    emkays.came(msg({"key": KEY, "peer": f"{WAY}::default"}))
    assert ids() == [CID] and one(CID)["room"] == "home:stue"
    assert emkays.put(CID, "") and not emkays._room(emkays.site_of("peer:tab"))
    # again, with a new key: the old one is taken back
    emkays.pair_up("tab", "new")
    assert gone == [CID] and emkays.twin("peer:tab") == "new"

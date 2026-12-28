"""The house as its group's meeting place (emkay_home/peers.py, app.PeersStore),
tried with peers' own storage: the house reads the files as a folder, an
Emkay over WebDAV with the code it got when it was added - and both see
the same files. Then two devices really meet there and connect (WebRTC, no
STUN), the house lending the home.

    pip install "ovos-PHAL-plugin-peers[webrtc]" ovos-people-plugin tornado
    python tools/peers_store_check.py
"""
import asyncio
import base64
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import unquote

os.environ["EMKAY_HOME_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tornado.web  # noqa: E402
from ovos_bus_client.message import Message  # noqa: E402
from ovos_utils.fakebus import FakeBus  # noqa: E402

from emkay_home import app, emkays, hive, peers, settings  # noqa: E402
from ovos_people_plugin import PeopleTransformer  # noqa: E402
from ovos_phal_plugin_peers import PeersPlugin  # noqa: E402
from ovos_phal_plugin_peers.webrtc import AiortcConnector  # noqa: E402
from ovos_phal_plugin_sync.backends import BackendError, make as make_backend  # noqa: E402

DATA = Path(os.environ["EMKAY_HOME_DATA"])


class Proxy(app.PeersStore):
    """As behind Caddy: https."""
    def prepare(self):
        self.request.headers["X-Forwarded-Proto"] = "https"


def serve():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    application = tornado.web.Application([
        (r"/peers-store/?", Proxy),
        (r"/peers-store/([0-9a-f]{16})/?", Proxy),
        (r"/peers-store/([0-9a-f]{16})/([\w.-]+)", Proxy),
    ])
    server = application.listen(0, "127.0.0.1")
    port = list(server._sockets.values())[0].getsockname()[1]
    ready.append(port)
    loop.run_forever()


ready = []
threading.Thread(target=serve, daemon=True).start()
while not ready:
    time.sleep(0.05)
base = f"http://127.0.0.1:{ready[0]}"

# the house: peers on its bus, lending the home and its people, its group made in the house
house_bus = FakeBus()
settings.OVOS_CONFIG = DATA / "ovos"
settings.OVOS_CONFIG.mkdir()
(settings.OVOS_CONFIG / "skills.list").write_text("ovos-people-plugin\n")
house_people = PeopleTransformer(config={"file": str(DATA / "house-people/people.json")})
house_people.bind(house_bus)
house_bus.emit(Message("ovos.people.set", {"name": "Andreas"}))
house_bus.on("ovos.home.set", lambda m: house_bus.emit(m.response(
    {"ok": True, "site": (m.context.get("session") or {}).get("site_id")})))
house = PeersPlugin(bus=house_bus, config=peers.config(), state=DATA / "peers",
                    sync_file=DATA / "peers/none.json", connector=AiortcConnector(), auto=False)
house._has_locally = lambda ns: False
peers._peers.update(plugin=house, bus=house_bus)
peers.ensure_house(house)
code = peers.join_code(base)
raw = json.loads(base64.urlsafe_b64decode(code.split(":", 1)[1] + "=="))
print("the code's place to meet:", raw["st"]["type"], raw["st"]["url"])

# a wrong password, a wrong folder: refused
bad = dict(raw["st"], password="nope")
try:
    make_backend(bad, peers.store_folder()).list()
    raise SystemExit("a wrong password was let in")
except BackendError as e:
    print("wrong password refused:", e)

# an Emkay joins with the code, as pair.js hands it over
tab_bus = FakeBus()
tab_people = PeopleTransformer(config={"file": str(DATA / "tab-people/people.json")})
tab_people.bind(tab_bus)
tab = PeersPlugin(bus=tab_bus, config={}, state=DATA / "tab", sync_file=DATA / "tab/none.json",
                  connector=AiortcConnector(), auto=False)
tab._has_locally = lambda ns: False
got = []
tab_bus.on("ovos.peers.house.join.response", lambda m: got.append(m.data))
tab_bus.emit(Message("ovos.peers.house.join", {"code": code, "name": "Bedroom"}))
assert "error" not in got[-1], got[-1]
end = time.time() + 30
while not tab.exchange.links and time.time() < end:
    house.look()
    tab.look()
    time.sleep(0.2)
assert tab.exchange.links, "never met in the house"
print("met in the house and connected:", list(tab.exchange.links), "- names:",
      [d["name"] for d in house.exchange.status()["devices"]])
time.sleep(0.5)
answers = []
tab_bus.on("ovos.home.set.response", lambda m: answers.append(m.data))
tab_bus.emit(Message("ovos.home.set", {"set": {"on": False}}, {"session": {"site_id": "bedroom"}}))
end = time.time() + 5
while not answers and time.time() < end:
    time.sleep(0.05)
assert answers and answers[0]["site"] == "bedroom", answers
print("the home answered for the bedroom")
print("on the house page:", peers.emkays())
assert peers.permit(peers.emkays()[0]["id"], False)
answers.clear()
tab_bus.emit(Message("ovos.home.set", {"set": {"on": True}}))
end = time.time() + 5
while not answers and time.time() < end:
    time.sleep(0.05)
assert answers[0]["error"]["code"] == "not_allowed", answers
print("only ask: control refused -", answers[0]["error"]["code"])


def until(what, seconds=5):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.05)
    return what()


# "det er Andreas", understood on the Emkay, and known in the house (people.py)
assert until(lambda: tab_people.people.named("Andreas")), "the house's people never came"
heard = tab_people.transform(["Det er Andreas."], {"lang": "da-DK"})[1]
assert heard["user_name"] == "Andreas" and heard["people_answer"] == "Hej Andreas.", heard
device = "peer:" + peers.emkays()[0]["id"]
assert until(lambda: house_people.people.here(device)["name"] == "Andreas"), "the house wasn't told"
house_bus.emit(Message("ovos.people.vouch", {"device": device, "id": house_people.people.named("Andreas")[0]}))
assert until(lambda: tab_people.people.here("local")["level"] == 5), "what is chosen in the house never came"
print("det er Andreas:", heard["people_answer"], "- and the house knows, on", device)
# where it thinks, with one tap: the house gives it its key, over the connection they have
loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()
peers._peers["loop"] = loop
house_bus.on("ovos.emkay_home.think.house", lambda m: peers.think_in_house(house_bus, m))
clients = {}
hive.add_client = lambda name: clients.update({f"key-{len(clients)}": name}) or (f"key-{len(clients) - 1}", "password")
hive.delete_client = lambda cid: True
hive.list_clients = lambda: [{"id": hive.client_id(k), "name": n, "last_seen": None} for k, n in clients.items()]
hive.devices = lambda: {hive.client_id(k): f"hive:{n + 1}" for n, k in enumerate(clients)}
hive.psk = lambda password: None
links = []
tab_bus.on("ovos.emkay_home.think.house.response", lambda m: links.append(m.data))
tab_bus.emit(Message("ovos.emkay_home.think.house", {"host": "evil.example.com"}))
assert until(lambda: links), "no answer"
assert links[0].get("error", {}).get("code") == "not_allowed", links        # it may only ask (above)
peers.permit(peers.emkays()[0]["id"], True)
for host, want in (("evil.example.com", None), ("house.local", "house.local")):
    links.clear()
    tab_bus.emit(Message("ovos.emkay_home.think.house", {"host": host}))
    assert until(lambda: links) and links[0]["ok"], links
    link = json.loads(base64.b64decode(unquote(links[0]["url"].split("#hivemind=")[1])))
    assert link["key"].startswith("key-") and link["host"] != "evil.example.com" and want in (None, link["host"]), link
print("it may think in the house:", link["host"], link["path"], "– the same Emkay as", emkays.twin(hive.client_id(link["key"])))
assert emkays.twin(hive.client_id(link["key"])) == device
# but not one that only claims to be in the house
links.clear()
house_bus.on("ovos.emkay_home.think.house.response", lambda m: links.append(m.data))
house_bus.emit(Message("ovos.emkay_home.think.house", {"host": "house.local"}))
house_bus.emit(Message("ovos.emkay_home.think.house", {"host": "house.local"}, {"peers": {"from": "nobody"}}))
time.sleep(1)
assert not links, links
# taken out of the house: none of its people
peers.remove(peers.emkays()[0]["id"])
house_bus.emit(Message("ovos.people.set", {"name": "Peter"}))
time.sleep(1)
assert not tab_people.people.named("Peter")
print("taken out of the house: it hears of nobody new")
house.shutdown()
tab.shutdown()
print("ok")

"""The people of the house (#162): who uses the Emkays, whose each Emkay is, and who is at it now.

Who is who is ovos-people-plugin's, in the house's OpenVoiceOS: it writes on every sentence who it is from and how
sure that is, over whatever the Emkay says about itself. Here is only what the house page needs around it:

- the plugin is turned on, also in a house from before it. With nobody on the list it does nothing
- what kind of place it is: a home, a school, a company, or open to everybody. It chooses the words, and whether an
  Emkay may be told who is on the list; both can be changed
- the people the home knows (Home Assistant, Homey, Hubitat) are offered, never added by themselves, and never taken
  for somebody of the same name without asking: a class can have two Emmas
- the lessons the teachers have kept aside, as nobody could say whose they were (ovos-teacher-core, docs/who.md)

A person is not an Emkay: one can have none, or three. An Emkay that thinks for itself borrows the list (peers.py, as
`ovos.people.house`), understands "it's Emma now" by itself, and tells the house who is there.

Somebody who said "Hi, I'm Peter" in a school waits on the page for a yes; whether that is asked at all, and how old
they are, is the plugin's setting in mycroft.conf, set by the kind of place and changed on its own page.

    DATA/people.json {"kind": "home", "from": {source: person id}, "not": [source]}
"""
import json
import logging
import threading
import time

from . import emkays, hive, home, house, kept, settings

LOG = logging.getLogger("emkay-home")
FILE = settings.DATA / "people.json"
PLUGIN, PIPELINE = "ovos-people-plugin", "ovos-people-pipeline-plugin"
#: a kind of place: whether an Emkay there may be told who is on the list, whether somebody new is met ("Hi, I'm
#: Peter") and has to wait for a yes, and whether they are asked how old they are
KINDS = {"home": (True, "ask", True), "school": (True, "approve", True), "company": (False, "off", False), "open": (False, "off", False)}
NEW = ("ask", "approve", "off")
OLDEST = 120        # years: the plugin takes no year of birth before that
#: a person's picture, by name: each screen draws it its own way
PICTURES = ("cat", "dog", "fox", "bear", "rabbit", "owl", "fish", "frog", "flower", "tree", "sun", "moon", "star", "boat", "ball", "book")
#: what the plugin says about one Emkay, that its screen wants to know
TOLD = ("ovos.people.here.changed", "ovos.people.which")
_bus = {"bus": None}
_one = threading.Lock()     # one question at a time: two answers of a kind look alike
_teachers = {}      # teacher id -> its subject, by language


# --- the plugin, in the house's OpenVoiceOS ------------------------------------

def _conf() -> dict:
    try:
        return json.loads((settings.OVOS_CONFIG / "mycroft.conf").read_text())
    except FileNotFoundError:
        return {}


def there() -> bool:
    """Is the plugin on the house's list? It can be taken off by hand."""
    lst = settings.OVOS_CONFIG / "skills.list"
    return PLUGIN in {kept.name_of(ln) for ln in (lst.read_text().splitlines() if lst.exists() else [])}


def ensure(show=None, new=None, age=None) -> bool:
    """The plugin turned on, first in the pipeline. In a cloud house nobody is known by voice or face: those would
    leave the house. True if anything changed; ovos_core reads it when it starts, so it is started again."""
    if not there():
        return False
    conf = _conf()
    before = json.dumps(conf)
    own = conf.setdefault("utterance_transformers", {}).setdefault(PLUGIN, {})
    if show is not None:
        own["show_people"] = bool(show)
    if new is not None:
        own["new_people"] = new
    if age is not None:
        own["ask_age"] = bool(age)
    if settings.CLOUD and own.get("verifiers"):
        own["verifiers"] = {k: v for k, v in own["verifiers"].items() if v != "seen"}
    pipeline = (conf.get("intents") or {}).get("pipeline")
    if pipeline and PIPELINE not in pipeline:
        pipeline.insert(0, PIPELINE)
    if json.dumps(conf) == before:
        return False
    kept.write(settings.OVOS_CONFIG / "mycroft.conf", json.dumps(conf, indent=2))
    house.restart_ovos()
    return True


def _own() -> dict:
    """The plugin's settings, as the house's OpenVoiceOS has them."""
    try:
        return (_conf().get("utterance_transformers") or {}).get(PLUGIN) or {}
    except ValueError:
        return {}


def shown() -> bool:
    """May an Emkay be told who is on the list?"""
    return bool(_own().get("show_people", True))


def newcomers() -> tuple:
    """Is somebody new met, and must they wait for a yes – and are they asked how old they are?"""
    own = _own()
    return (own.get("new_people") if own.get("new_people") in NEW else "ask"), bool(own.get("ask_age", True))


# --- what the house itself keeps ------------------------------------------------

def _saved() -> dict:
    try:
        st = json.loads(FILE.read_text())
    except (OSError, ValueError):
        st = {}
    return {"kind": st.get("kind") if st.get("kind") in KINDS else "home", "from": dict(st.get("from") or {}), "not": list(st.get("not") or [])}


def _save(st: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    kept.write(FILE, json.dumps(st))


def place(kind=None, show=None, new=None, age=None) -> bool:
    """What kind of place it is; the switches go where that kind starts. Or only the switches."""
    if new is not None and new not in NEW:
        return False
    if kind is not None:
        if kind not in KINDS:
            return False
        st = _saved()
        if kind != st["kind"]:
            first = KINDS[kind]
            show = first[0] if show is None else show
            new = first[1] if new is None else new
            age = first[2] if age is None else age
        _save({**st, "kind": kind})
    was_new, was_age = newcomers()
    show = None if show is None or bool(show) == shown() else show
    new = None if new is None or new == was_new else new
    age = None if age is None or bool(age) == was_age else age
    if show is not None or new is not None or age is not None:
        ensure(show, new, age)
    return True


# --- asking on the house's bus --------------------------------------------------

def _ask(msg_type: str, data=None, timeout: float = 4) -> dict:
    from ovos_bus_client.message import Message
    if _bus["bus"] is None or not _bus["bus"].connected_event.is_set():
        return {}
    with _one:
        answer = _bus["bus"].wait_for_response(Message(msg_type, data or {}), f"{msg_type}.response", timeout=timeout)
    return (answer.data or {}) if answer else {}


def _ok(msg_type: str, **data) -> bool:
    return bool(_ask(msg_type, data).get("ok"))


def _gather(asks: dict, timeout: float = 2) -> dict:
    """Ask several at once: {key: answer}, of those that answered in time."""
    from ovos_bus_client.message import Message
    bus, got, all_in = _bus["bus"], {}, threading.Event()
    if bus is None or not asks or not bus.connected_event.is_set():
        return {}

    def hear(key):
        def heard(message):
            got[key] = message.data or {}
            if len(got) == len(asks):
                all_in.set()
        return heard
    ears = [(f"{asks[key]}.response", hear(key)) for key in asks]
    for name, ear in ears:
        bus.on(name, ear)
    for name in asks.values():
        bus.emit(Message(name))
    all_in.wait(timeout)
    for name, ear in ears:
        bus.remove(name, ear)
    return dict(got)


# --- the page --------------------------------------------------------------------

def _device(cid: str, numbers=None):
    """What the plugin calls an Emkay: by its number in hivemind-core, or – one that thinks for itself – as here."""
    cid = str(cid)
    if not cid:
        return None
    if cid.startswith(emkays.PEER):
        return cid if emkays.known(cid) else None
    return (hive.devices() if numbers is None else numbers).get(cid)



def _known(st: dict, people: list) -> list:
    """Those the home knows and this list doesn't. `same`: somebody here with that name, who isn't tied to anyone in
    the home – it may be them, and it may not."""
    plugin = home._home["plugin"]
    if plugin is None:
        return []
    with plugin.lock:
        there = list((plugin.home.as_dict().get("people") or []))
        hubs = {b["name"]: b["display_name"] for b in plugin._brands_list()}
    here = {p["id"] for p in people}
    tied = {i for i in st["from"].values() if i in here}
    out = []
    for p in there:
        sources = p.get("sources") or []
        if not sources or any(s in st["not"] or st["from"].get(s) in here for s in sources):
            continue
        same = [q["id"] for q in people if q["name"].casefold() == p["name"].casefold() and q["id"] not in tied]
        out.append({"sources": sources, "name": p["name"], "same": same[0] if len(same) == 1 else "",
                    "hub": ", ".join(dict.fromkeys(hubs.get(s.split(":", 1)[0], s.split(":", 1)[0]) for s in sources))})
    return sorted(out, key=lambda p: p["name"].casefold())


def _aside(emkays_: list, lang: str) -> list:
    """The lessons kept aside, of every teacher in the house, newest first."""
    rooms = {emkays.site_of(e["id"]): e["name"] for e in emkays_}
    out = []
    for teacher, answer in _gather({t: f"ovos.teacher.{t}.aside.list" for t in list(_teachers)}).items():
        subject = next((s for code, s in _teachers.get(teacher, {}).items() if code.lower() == lang.lower()), "") or \
            next((s for code, s in _teachers.get(teacher, {}).items() if code[:2].lower() == lang[:2].lower()), "") or teacher
        for i in answer.get("items") or []:
            out.append({"teacher": teacher, "subject": subject, "id": i["id"], "name": i["name"], "at": i["at"],
                        "where": rooms.get(i.get("where") or "", ""), "right": i.get("right", 0), "total": i.get("total", 0)})
    return sorted(out, key=lambda x: -x["at"])


def everything(lang: str = "en-us") -> dict:
    """The page People, and what an Emkay's page needs of it. `running` is false until the plugin answers."""
    st = _saved()
    got = _ask("ovos.people.get")
    people, whose = got.get("people") or [], got.get("devices") or {}
    numbers = hive.devices()
    all_ = [e for e in emkays.everything()["emkays"] if e["how"] != "code"]
    now = []
    for e in all_:
        device = _device(e["id"], numbers)
        if device:
            here = _ask("ovos.people.here.get", {"device": device}) if people and e["here"] else {}
            now.append({"id": e["id"], "name": e["name"], "whose": whose.get(device) or "",
                        "now": here.get("id") or "", "level": here.get("level") or 0})
    new, age = newcomers()
    return {"running": bool(got.get("ok")), "kind": st["kind"], "kinds": list(KINDS), "show": shown(), "cloud": settings.CLOUD,
            "new": new, "news": list(NEW), "age": age, "year": time.localtime().tm_year, "oldest": OLDEST,
            "pictures": list(PICTURES), "people": sorted(people, key=lambda p: p["name"].casefold()), "emkays": now,
            "known": _known(st, people) if got.get("ok") else [], "aside": _aside(all_, lang)}


def put(person: str = "", name=None, manages=None, picture=None, born=None) -> bool:
    """Somebody new, or changed. `born` is a year; "" is not known, and leaves one already given as it is: the plugin
    can't take a year away again."""
    name = " ".join(str(name).split())[:40] if name is not None else None
    if picture and picture not in PICTURES:
        return False
    born = None if born == "" else born
    year = time.localtime().tm_year
    if born is not None and (isinstance(born, bool) or not isinstance(born, int) or not year - OLDEST <= born <= year):
        return False
    data = {"id": person or None, "name": name, "manages": manages if isinstance(manages, bool) else None, "picture": picture,
            "born": born}
    return _ok("ovos.people.set", **{k: v for k, v in data.items() if v is not None})


def approve(person: str) -> bool:
    """Yes to somebody who said "Hi, I'm Peter" and is waiting for it."""
    return bool(person) and _ok("ovos.people.approve", id=person)


def three(person: str, pictures) -> bool:
    """The three pictures somebody shows that it is them with; none, and they have none."""
    if not isinstance(pictures, list) or len(pictures) not in (0, 3) or any(p not in PICTURES for p in pictures):
        return False
    return _ok("ovos.people.pictures.set", id=person, pictures=pictures or None)


def known(sources, do: str, person: str = "") -> bool:
    """Somebody the home knows: on the list (`add`), the one who is there already (`same`), or not to be asked about
    again (`no`)."""
    st = _saved()
    p = next((p for p in _known(st, (_ask("ovos.people.get").get("people") or [])) if p["sources"] == sources), None)
    if p is None:
        return False
    if do == "no":
        _save({**st, "not": sorted({*st["not"], *sources})})
        return True
    if do == "same":
        if person != p["same"]:
            return False
    elif do == "add":
        got = _ask("ovos.people.set", {"name": p["name"]})
        person = got.get("id") if got.get("ok") else ""
    if not person:
        return False
    _save({**st, "from": {**st["from"], **dict.fromkeys(sources, person)}})
    return True


def _called(name) -> str:
    """A name as the teachers know a learner by it."""
    return " ".join(str(name or "").lower().split())


def remove(person: str, learned: bool = False) -> bool:
    """Off the list. Somebody the home knows isn't offered again: they were just taken off. With `learned`, what the
    teachers keep about them goes too – first, so that somebody still on the list can be asked about again when no
    teacher answers. The teachers know a learner by name: with two of the same name it would be the other's too."""
    if learned:
        everybody = _ask("ovos.people.get").get("people") or []
        name = next((_called(p["name"]) for p in everybody if p["id"] == person), "")
        if not name or sum(_called(p["name"]) == name for p in everybody) > 1:
            return False
        if not _ask("ovos.teacher.learner.forget", {"name": name}, timeout=10).get("done"):
            return False
    if not _ok("ovos.people.remove", id=person):
        return False
    st = _saved()
    gone = [s for s, i in st["from"].items() if i == person]
    _save({**st, "from": {s: i for s, i in st["from"].items() if i != person}, "not": sorted({*st["not"], *gone})})
    return True


def give(cid: str, person: str = "") -> bool:
    """Whose Emkay it is; nobody's in particular without a person."""
    device = _device(cid)
    other = _device(emkays.twin(cid)) if device else None
    if other:
        _ok("ovos.people.device.set", device=other, id=person or None)
    return bool(device) and _ok("ovos.people.device.set", device=device, id=person or None)


def follow(cid: str, new: str) -> None:
    """The same Emkay, known by another id now: whose it is goes with it."""
    whose = (_ask("ovos.people.get").get("devices") or {}).get(_device(cid))
    if whose:
        _ok("ovos.people.device.set", device=_device(new), id=whose)


def at(cid: str, person: str = "") -> bool:
    """Who is at an Emkay now, said by someone signed in to the house: that is as sure as it gets."""
    device = _device(cid)
    if not device:
        return False
    return _ok("ovos.people.vouch", device=device, id=person) if person else _ok("ovos.people.here.set", device=device)


def settle(teacher: str, lesson: str, counts: bool) -> bool:
    """A lesson kept aside: it was theirs, and it counts – or away with it."""
    return teacher in _teachers and bool(_ask(f"ovos.teacher.{teacher}.aside.settle", {"id": lesson, "counts": bool(counts)}).get("done"))


def forget(device) -> None:
    """An Emkay was removed from the house: the next one with its number is everybody's."""
    from ovos_bus_client.message import Message
    if device and _bus["bus"] is not None and _bus["bus"].connected_event.is_set():
        _bus["bus"].emit(Message("ovos.people.device.set", {"device": device}))
        _bus["bus"].emit(Message("ovos.people.here.set", {"device": device}))


# --- what happens on the bus -------------------------------------------------------

def tell(message) -> None:
    """Somebody else is at an Emkay: its own screen is told, and no other."""
    device = (message.data or {}).get("device")
    cid = next((c for c, d in hive.devices().items() if d == device), None)
    if cid:
        emkays._down(cid, dict(message.data), message.msg_type)


def announced(message) -> None:
    d = message.data or {}
    if d.get("teacher_id"):
        _teachers[str(d["teacher_id"])] = {lang: (v.get("subject") or [""])[0] for lang, v in (d.get("langs") or {}).items()}


def _start_now() -> None:
    from ovos_bus_client import MessageBusClient
    from ovos_bus_client.message import Message
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    for name in TOLD:
        bus.on(name, tell)
    bus.on("ovos.teacher.announce", announced)
    bus.on("ovos.teacher.gone", lambda m: _teachers.pop(str((m.data or {}).get("teacher_id")), None))
    bus.run_in_thread()
    _bus["bus"] = bus
    bus.connected_event.wait()
    bus.emit(Message("ovos.teacher.pipeline.ping"))      # those that were there before us


def start() -> None:
    """In a thread of its own: it waits for the bus, and the page needs the loop's few threads meanwhile."""
    def run():
        try:
            _start_now()
        except Exception as e:  # noqa: BLE001 - the house runs without it
            LOG.warning("the house's people can't be asked about: %s", e)
    threading.Thread(target=run, name="people", daemon=True).start()

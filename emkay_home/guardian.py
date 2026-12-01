"""Guardian for the house: what the house sent out and fetched, by host.

The house's OpenVoiceOS writes a network log with ovos-network-log (in
skills.list): every request – when, to which host, how much, who asked, the
service in words; never a path, a query or a body. In Docker each service is
a container of its own, so the entries come here on the messagebus
(``ovos.network.request``), and the house keeps them in one file,
DATA/network.jsonl – seven days, the format Emkay keeps in the browser
(emkay-voice/emkay docs/network-log.md), so Guardian reads the house the way
it reads a phone.

The house's own requests (Emkay and Blocks fetched for the house, the
brands' clouds, Home Assistant …) go in the same file: emkay_home runs
ovos-network-log too, writing straight there (log_this_process()).

The house page shows today in a line, and the hosts a step further down.
"""
import json
import logging
import threading
import time
from collections import defaultdict

from . import house, settings

LOG = logging.getLogger("emkay-home")
PACKAGE = "ovos-network-log"
DAYS = 7
FILE = settings.DATA / "network.jsonl"
_lock = threading.Lock()
_bus = {"client": None}


def log_this_process() -> None:
    """The house's own requests in the house's log: ovos-network-log in this
    process, writing to FILE (not on the bus – it is here already)."""
    import os
    os.environ["OVOS_NETWORK_LOG_FILE"] = str(FILE)
    os.environ["OVOS_NETWORK_LOG_BUS"] = "0"
    try:
        import ovos_network_log
        ovos_network_log.install()
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("the house's own requests aren't logged: %s", e)


def ensure_logged() -> None:
    """ovos-network-log in the house's OVOS – also in a house set up before
    it was in Emkay's list (skills.list is seeded only once)."""
    lst = settings.OVOS_CONFIG / "skills.list"
    try:
        lines = lst.read_text().splitlines() if lst.exists() else []
        if PACKAGE not in (line.strip() for line in lines):
            lst.write_text("\n".join([*lines, PACKAGE]) + "\n")
            house.restart_ovos()
    except OSError as e:
        LOG.warning("could not add the network log to the house's OVOS: %s", e)


def record(entry: dict) -> None:
    """One request, as ovos-network-log writes it ({"t": ms, "host": …})."""
    if not isinstance(entry, dict) or not entry.get("host"):
        return
    entry = {k: entry[k] for k in ("t", "host", "method", "status", "bytes", "who", "kind", "service") if k in entry}
    entry.setdefault("t", int(time.time() * 1000))
    with _lock:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        with FILE.open("a") as f:
            f.write(json.dumps(entry) + "\n")


def entries(since_ms: int = 0) -> list[dict]:
    out = []
    try:
        with _lock, FILE.open() as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("t", 0) >= since_ms:
                    out.append(e)
    except OSError:
        pass
    return out


def prune() -> None:
    """Entries older than a week go."""
    keep = entries(int((time.time() - DAYS * 86400) * 1000))
    with _lock:
        tmp = FILE.with_suffix(".tmp")
        try:
            tmp.write_text("".join(json.dumps(e) + "\n" for e in keep))
            tmp.replace(FILE)
        except OSError:
            pass


def _midnight_ms() -> int:
    lt = time.localtime()
    return int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)) * 1000)


def today() -> dict:
    """Today, by host: how often, how much, the service in words, the last
    time – and which hosts the house had not talked to in the week before."""
    start = _midnight_ms()
    week = entries(start - DAYS * 86400 * 1000)
    before = {e["host"] for e in week if e.get("t", 0) < start}
    hosts = defaultdict(lambda: {"count": 0, "bytes": 0, "last": 0, "service": "", "who": set(), "failed": 0})
    recent = []
    for e in week:
        if e.get("t", 0) < start:
            continue
        h = hosts[e["host"]]
        h["count"] += 1
        h["bytes"] += int(e.get("bytes") or 0)
        h["last"] = max(h["last"], e["t"])
        h["service"] = e.get("service") or h["service"]
        if e.get("who"):
            h["who"].add(e["who"])
        if not e.get("status"):
            h["failed"] += 1
        recent.append(e)
    rows = sorted(({"host": k, **v, "who": sorted(v["who"]), "new": k not in before} for k, v in hosts.items()),
                  key=lambda r: -r["last"])
    return {"requests": sum(r["count"] for r in rows), "hosts": rows,
            "new": [r["host"] for r in rows if r["new"]], "recent": recent[-30:][::-1],
            "logging": PACKAGE in _skills_list()}


def _skills_list() -> set[str]:
    try:
        return {line.strip() for line in (settings.OVOS_CONFIG / "skills.list").read_text().splitlines()}
    except OSError:
        return set()


def _listen_now() -> None:
    from ovos_bus_client import MessageBusClient
    bus = MessageBusClient(host="127.0.0.1", port=8181)
    bus.on("ovos.network.request", lambda m: record(m.data))
    bus.run_in_thread()
    _bus["client"] = bus


async def start() -> None:
    """Keep what the house's OVOS reports on the bus."""
    import asyncio
    ensure_logged()
    prune()
    try:
        await asyncio.get_running_loop().run_in_executor(None, _listen_now)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not listen for the network log: %s", e)

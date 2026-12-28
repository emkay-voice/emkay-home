"""Move the house: everything it knows in one sealed file, unpacked in another house (#157).

From home to the cloud, back again, or from the old PC to a new one. The new
house is set up as any other first – its password, and in the cloud its key –
and keeps that password, its address and its control panel's token. The rest
comes along: the language, the skills installed by hand and what they remember,
the settings, plans and reminders, the calendars, the hubs, the Emkays' names
and rooms.

What stays behind: what the new house fetches by itself (Emkay's site, models,
voices), the network log, the music folder, and the house's own certificate
authority. And the Emkays know the house by its address, so each is added again.

The file holds the keys to the home, so it is always sealed with a password of
its own: scrypt, then AES-GCM in one piece. A wrong password or a changed file
opens nothing.

    EMKAYHOME1 | salt (16) | nonce (12) | sealed tar.gz

Moving in happens in three steps, as ovos_core writes its own files when it
stops: the file is opened and laid out beside the house (lay_out); ovos_core,
restarted, puts its part in place before OVOS starts (kept.py, Core.move_in);
then emkay_home stops, and puts the rest in place as it starts again (finish).
What was there before is kept, in DATA/move/before, until the next move.
"""
import asyncio
import io
import json
import logging
import os
import secrets
import shutil
import tarfile
import time
from pathlib import Path, PurePosixPath

from . import house, kept, settings

LOG = logging.getLogger("emkay-home")
MAGIC = b"EMKAYHOME1"
PASSWORD_MIN = 10
#: a house is some tens of MB; one file of a skill's larger than that is something it fetched
MAX_FILE, MAX_HOUSE = 50 * 1024 * 1024, 400 * 1024 * 1024
WORK = settings.DATA / "move"

#: ovos_core's part, put in place there: {name in the file: (the folder, what is left out of it)}
OVOS = {
    "ovos-config": (settings.OVOS_CONFIG, {kept.HERE, kept.FITS, kept.SCRIPT, kept.HOLD, kept.MOVED, kept.MOVE_IN,
                                           "emkay-terminal.until", "skills.list.before"}),
    "ovos-share": (settings.OVOS_SHARE, {"intent_cache", "emkay-before"}),
    # what a skill keeps in a folder of its own beside mycroft's: what the children have learned (#161)
    "ovos-data": (settings.OVOS_DATA, {"mycroft"}),
    "ovos-state": (settings.OVOS_STATE, {"skills.state", "skills.state.old"}),
}
#: and emkay_home's own
OWN = {
    "house": (settings.DATA, {"move", "network.jsonl"}),
    "speech": (settings.SPEECH_CONFIG, set()),
    "personas": (settings.PERSONA_DIR, set()),
    "hivemind": (Path.home() / ".local/share/hivemind-core", set()),
    "identity": (Path.home() / ".config/hivemind", set()),
}
PARTS = {**OVOS, **OWN}


class Refused(Exception):
    """Why a file isn't let in: "password" (or a changed file), "file", "big", "busy"."""


def _key(password: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2 ** 16, r=8, p=1).derive(password.encode())


def seal(data: bytes, password: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    return MAGIC + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, data, MAGIC)


def unseal(blob: bytes, password: str) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    n = len(MAGIC)
    if blob[:n] != MAGIC or len(blob) < n + 44:
        raise Refused("file")
    try:
        return AESGCM(_key(password, blob[n:n + 16])).decrypt(blob[n + 16:n + 28], blob[n + 28:], MAGIC)
    except InvalidTag:
        raise Refused("password") from None


# --- out ------------------------------------------------------------------------------

def _files(root: Path, leave: set):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if (rel.parts[0] in leave or p.is_symlink() or not p.is_file() or p.suffix in (".log", ".tmp")
                or ".bak" in p.name or p.stat().st_size > MAX_FILE):
            continue
        yield p, rel


def _tar() -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        about = json.dumps({"made": time.time(), "house": 1}).encode()
        i = tarfile.TarInfo("house.json")
        i.size = len(about)
        t.addfile(i, io.BytesIO(about))
        for name, (root, leave) in PARTS.items():
            for p, rel in _files(root, leave) if root.is_dir() else ():
                try:
                    data = p.read_bytes()
                except OSError as e:        # gone meanwhile, or not ours to read
                    LOG.warning("%s stays behind: %s", p, e)
                    continue
                i = tarfile.TarInfo(f"{name}/{rel.as_posix()}")
                i.size, i.mode = len(data), 0o600 if name in OWN else 0o644
                t.addfile(i, io.BytesIO(data))
    return out.getvalue()


def pack(password: str) -> bytes:
    if len(password) < PASSWORD_MIN:
        raise ValueError("password")
    return seal(_tar(), password)


# --- in -------------------------------------------------------------------------------

def busy() -> bool:
    return (WORK / "in").exists() or (settings.OVOS_CONFIG / kept.MOVE_IN).exists()


def lay_out(blob: bytes, password: str) -> None:
    """Open the file and lay it out beside the house; nothing of the house is touched yet."""
    if busy():
        raise Refused("busy")
    data = unseal(blob, password)
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = WORK / "opening"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        size = 0
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
            for m in t:
                path = PurePosixPath(m.name)
                if m.name == "house.json":
                    continue
                size += m.size
                if size > MAX_HOUSE:
                    raise Refused("big")
                # only files, only into the parts of a house
                if not m.isreg() or path.is_absolute() or ".." in path.parts or path.parts[0] not in PARTS or len(path.parts) < 2 \
                        or path.parts[1] in PARTS[path.parts[0]][1]:
                    raise Refused("file")
                to = tmp / path
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(t.extractfile(m).read())
        if not (tmp / "house" / "emkay-home.json").exists():
            raise Refused("file")
        _keep_what_is_the_new_houses(tmp)
        ovos = settings.OVOS_CONFIG / kept.MOVE_IN
        making = ovos.with_name(ovos.name + ".tmp")
        shutil.rmtree(making, ignore_errors=True)
        making.mkdir()
        for name in OVOS:
            if (tmp / name).is_dir():
                shutil.copytree(tmp / name, making / name)
                shutil.rmtree(tmp / name)
        tmp.replace(WORK / "in")
        making.replace(ovos)        # last: from here on it happens
    except (tarfile.TarError, EOFError, OSError, ValueError) as e:
        LOG.warning("the house could not be opened: %s", e)
        raise Refused("file") from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _keep_what_is_the_new_houses(tmp: Path) -> None:
    f = tmp / "house" / "emkay-home.json"
    state = json.loads(f.read_text())
    f.write_text(json.dumps({**state, "password": house.load_state().get("password")}, indent=2))
    # the control panel here is open with the token it started with, by the names it is reached by here
    f = tmp / "ovos-config" / "mycroft.conf"
    conf = json.loads(f.read_text()) if f.exists() else {}
    try:
        now = json.loads((settings.OVOS_CONFIG / "mycroft.conf").read_text())
    except (OSError, ValueError):
        now = {}
    for k in ("access_token", "hostnames"):
        conf.setdefault("webui", {}).pop(k, None)
        if k in (now.get("webui") or {}):
            conf["webui"][k] = now["webui"][k]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(conf, indent=2))


async def move_in(seconds=600) -> None:
    """ovos_core puts its part in place as it starts again; then this house stops, to do the same with the rest."""
    house.restart_ovos()
    for _ in range(seconds):
        if not (settings.OVOS_CONFIG / kept.MOVE_IN).exists():
            break
        await asyncio.sleep(1)
    else:
        LOG.warning("OpenVoiceOS didn't start again: nothing is moved in")
        shutil.rmtree(settings.OVOS_CONFIG / kept.MOVE_IN, ignore_errors=True)
        shutil.rmtree(WORK / "in", ignore_errors=True)
        return
    LOG.info("the house starts again, with what was moved in")
    from . import hive
    hive.stop()
    os._exit(0)         # the container, or s6 in the Home Assistant app, starts it again


def finish() -> bool:
    """At the start, before anything reads the house's files."""
    laid = WORK / "in"
    if not laid.is_dir() or (settings.OVOS_CONFIG / kept.MOVE_IN).exists():
        return False
    before = WORK / "before"
    shutil.rmtree(before, ignore_errors=True)
    for name in OWN:
        if (laid / name).is_dir():
            kept.put_in_place(laid / name, OWN[name][0], before / name)
    shutil.rmtree(laid)
    LOG.info("moved in")
    return True

"""hivemind-core: its clients (the paired Emkays), and keeping it running.

The clients are hivemind-core's own database (ClientDatabase), used the
way `hivemind-core add-client` / `delete-client` use it, so a house set up
here can still be looked after with the stock CLI. A running hivemind-core
sees a new or removed client at the next connection – no restart needed.
"""
import asyncio
import copy
import hashlib
import json
import logging
import secrets
import sys
from pathlib import Path

from ovos_bus_names import both

from . import settings

LOG = logging.getLogger("emkay-home")


def _db():
    # imported late: hivemind-core logs on import, and the page should start
    # (and tests run) even where it is not installed
    from hivemind_core.database import ClientDatabase
    return ClientDatabase()


def client_id(api_key: str) -> str:
    """A handle for a client that is not its secret access key."""
    return hashlib.sha256(api_key.encode()).hexdigest()[:16]


#: What a paired Emkay may put on the house's bus. hivemind-core 5 lets a
#: new client send nothing it was not given (4 had defaults), so the house
#: gives each Emkay what a satellite sends – the defaults hivemind-core 4 had
#: – and its answers about itself, which Home Assistant asks for through the
#: house (ha.py, emkay-voice/ha-ovos-integration#12). Nothing that makes the house
#: do anything else. Each under its Mycroft-era name and its ovos.* one
#: (ovos-bus-names): an Emkay on OVOS' alpha channel may send either.
ALLOWED = [name for msg_type in ("recognizer_loop:utterance",
                                 "recognizer_loop:record_begin",
                                 "recognizer_loop:record_end",
                                 "recognizer_loop:audio_output_start",
                                 "recognizer_loop:audio_output_end",
                                 "recognizer_loop:b64_transcribe",
                                 "speak:b64_audio",
                                 "ovos.common_play.SEI.get.response",
                                 # whether music plays there, for "pause" and "stop" (music.py)
                                 "ovos.common_play.status.response",
                                 "mycroft.volume.get.response",
                                 "mycroft.mic.get_status.response",
                                 # a tap on a house skill's screen (GUI-1 §7, taps.py)
                                 "gui.interaction",
                                 # a skill that needs someone now, and what was tapped (#50, deliver.py)
                                 "ovos.attention.response",
                                 "ovos.attention.action",
                                 "ovos.attention.clear.response",
                                 "ovos.attention.status.response",
                                 # the house's buttons on an Emkay's screen (ovos-skill-home-panel
                                 # there, emkay-bootable hybrid): the house's smart home, asked and
                                 # switched as by voice – what "turn on the light" may do already
                                 "ovos.home.get", "ovos.home.site.get", "ovos.home.set",
                                 "ovos.home.scene.activate",
                                 # who is at this Emkay: asked, said, and three pictures tapped
                                 # (ovos-people-plugin, which lets it speak for itself only)
                                 "ovos.people.here.get", "ovos.people.here.set", "ovos.people.confirm",
                                 # a badge in a corner of its screen, kept by a plugin in the house: who is
                                 # here (ovos-people-plugin). Asked for, and tapped
                                 "ovos.gui-web.badge.get", "ovos.gui-web.badge.tap")
           for name in both(msg_type)]


def allow_emkays():
    """Paired Emkays may send ALLOWED – also those paired before a type was
    added, or under hivemind-core 4. Run at start; a running hivemind-core
    reads it at the next message."""
    try:
        with _db() as db:
            for c in list(db):
                if _live(c) and not set(ALLOWED) <= set(c.allowed_types or []):
                    c.allowed_types = list(dict.fromkeys([*(c.allowed_types or []), *ALLOWED]))
                    db.update_item(c)
    except Exception as e:  # noqa: BLE001 - the house runs without it
        LOG.warning("could not let the Emkays talk: %s", e)


def _live(c):
    # a deleted client stays in the JSON database as api_key "revoked"
    return c.api_key and c.api_key != "revoked" and c.client_id != -1


def list_clients():
    with _db() as db:
        return [{"id": client_id(c.api_key), "name": c.name,
                 "last_seen": c.last_seen if c.last_seen and c.last_seen > 0 else None}
                for c in db if _live(c)]


def devices() -> dict:
    """{an Emkay's id: what ovos-people-plugin calls it}, by its number in hivemind-core – which is what is written
    on everything it sends."""
    with _db() as db:
        return {client_id(c.api_key): f"hive:{c.client_id}" for c in db if _live(c)}


def add_client(name: str):
    """A new client; returns (access key, password).

    The key is 36 hex characters, so "Emkay:<key>" (42 bytes) base64-encodes
    without "=" padding: hivemind-websocket-protocol before 1.0 did not
    URL-decode it (%3D), and a padded one was refused.
    """
    key = secrets.token_hex(18)
    password = secrets.token_urlsafe(24)
    with _db() as db:
        if not db.add_client(name, key, password=password, allowed_types=list(ALLOWED)):
            raise RuntimeError("hivemind-core could not add the client")
    return key, password


def node_id():
    """The house's HiveMind node id: hivemind-core's public key, once it has
    made one (at its first start). None before that."""
    try:
        from hivemind_bus_client.identity import NodeIdentity
        return NodeIdentity(app_name="hivemind-core").public_key or None
    except Exception as e:  # noqa: BLE001 - Emkay derives it itself then
        LOG.warning("no node id yet: %s", e)
        return None


def psk(password: str):
    """The Noise PSK an Emkay needs for this house, and the node id it is for.

    hivemind-core 5 derives it from the password with argon2id (64 MiB,
    seconds on an old phone), salted with the house's node id. The house
    works it out once when it pairs an Emkay and puts it in the pairing
    link, so the phone never has to. None when hivemind-core has no
    identity yet – then Emkay derives it from the password itself."""
    nid = node_id()
    if not nid:
        return None
    from poorman_handshake.noise import derive_psk
    return derive_psk(password, node_id=nid).hex(), nid


def has_key(api_key: str) -> bool:
    """Whether this is the access key of a paired Emkay (not a removed one)."""
    if not api_key or api_key == "revoked":
        return False
    with _db() as db:
        return any(_live(c) and secrets.compare_digest(c.api_key, api_key) for c in db)


def rename_client(cid: str, name: str) -> bool:
    """Give a paired Emkay another name; its key and password stay."""
    with _db() as db:
        for c in db:
            if _live(c) and client_id(c.api_key) == cid:
                return bool(db.add_client(name, c.api_key, admin=c.is_admin))
    return False


def delete_client(cid: str) -> bool:
    with _db() as db:
        for c in db:
            if _live(c) and client_id(c.api_key) == cid:
                return bool(db.delete_client(c.api_key))
    return False


def write_server_config():
    """hivemind-core listens on localhost only – the house reaches it through
    Caddy at /hivemind, over https. Written once; edit it freely afterwards."""
    from ovos_utils.xdg_utils import xdg_config_home
    path = Path(xdg_config_home()) / "hivemind-core" / "server.json"
    if path.exists():
        return
    try:
        # hivemind-core's own defaults (it only fills in missing top-level keys)
        from hivemind_core.config import _DEFAULT
        conf = copy.deepcopy(_DEFAULT)
    except ImportError:
        conf = {}
    ws = dict(conf.get("network_protocol", {}).get("hivemind-websocket-plugin", {}))
    ws.update({"host": "127.0.0.1", "port": settings.HIVEMIND_PORT, "ssl": False})
    # only the websocket, and only on localhost: Caddy is the way in
    conf["network_protocol"] = {"hivemind-websocket-plugin": ws}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(conf, indent=2))
    LOG.info("wrote %s", path)


def _hivemind_core():
    # next to this Python (the image's venv, or a venv not on PATH), else PATH
    here = Path(sys.executable).parent / "hivemind-core"
    return str(here) if here.exists() else "hivemind-core"


_running = {"proc": None}


def stop():
    """hivemind-core stops; the caller sees to it that the house does too."""
    proc = _running["proc"]
    if proc is not None and proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass


async def keep_running(argv=None):
    """Run hivemind-core and start it again if it stops."""
    argv = argv or (_hivemind_core(), "listen")
    delay = 2
    while True:
        LOG.info("starting %s", " ".join(argv))
        try:
            proc = _running["proc"] = await asyncio.create_subprocess_exec(*argv)
            started = asyncio.get_running_loop().time()
            code = await proc.wait()
        except FileNotFoundError:
            LOG.error("%s is not installed; pairing works, but nobody answers", argv[0])
            return
        ran = asyncio.get_running_loop().time() - started
        delay = 2 if ran > 60 else min(delay * 2, 60)
        LOG.warning("%s stopped (%s); again in %ss", argv[0], code, delay)
        from . import emkays
        emkays.nobody()
        await asyncio.sleep(delay)

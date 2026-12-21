"""Emkay Dev in the house: its switch, and Emkay Terminal on the house's page (#111).

The terminal is emkay-terminal itself, in ovos_core – the real files, pip and
logs of the house's OpenVoiceOS – opened over its bus (emkay_terminal.serve,
emkay-voice/terminal). This is the way to it: the house page at /terminal, a
websocket (app.py, TerminalSocket) that wants the house's own sign-in, and the
messages here. An Emkay's pairing key opens the control panel, but not this.

The switch is a file, FILE, holding when Emkay Dev turns itself off again. ovos_core
sees it too, and runs the terminal's side only while it says so (compose:
ovos_core's entrypoint; the add-on: services.d/emkay_terminal). So with
Emkay Dev off nothing in the house listens for a terminal. It is an hour from
when it was last used.
"""
import asyncio
import logging
import secrets
import threading
import time

from . import settings

LOG = logging.getLogger("emkay-home")
PREFIX = "ovos.emkay_terminal."
FILE = settings.OVOS_CONFIG / "emkay-terminal.until"
#: Emkay Dev turns itself off this long after it was last used
SECONDS = 3600
#: how long the first terminal may take to come: it is installed when Emkay Dev is turned on
PATIENCE = 180

_BUS = {"bus": None}
_open = {}      # sid -> Shell


# --- the switch -------------------------------------------------------------------

def until() -> float:
    """When Emkay Dev turns itself off, or 0 when it is off."""
    try:
        t = float(FILE.read_text().strip())
    except (OSError, ValueError):
        return 0
    return t if t > time.time() else 0


def on() -> bool:
    return until() > 0


def turn(on: bool) -> None:
    if not on:
        FILE.unlink(missing_ok=True)
        return
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(f"{time.time() + SECONDS:.0f}\n")
    tmp.replace(FILE)


def used() -> None:
    """Someone types in a terminal: the hour starts again (written once a minute)."""
    t = until()
    if t and t - time.time() < SECONDS - 60:
        turn(True)


# --- the bus ------------------------------------------------------------------------

def attach(bus) -> None:
    _BUS["bus"] = bus
    bus.on(PREFIX + "output", _output)
    bus.on(PREFIX + "closed", _closed)


def _emit(name, **data):
    from ovos_bus_client.message import Message
    bus = _BUS["bus"]
    if bus is not None:
        bus.emit(Message(PREFIX + name, data))


def ask(msg_type, data=None, answer=None, timeout=2):
    """A question on the house's bus, from a thread that may wait: the answer's data, or None."""
    from ovos_bus_client.message import Message
    bus = _BUS["bus"]
    if bus is None:
        return None
    reply = bus.wait_for_response(Message(msg_type, data or {}), answer or f"{msg_type}.response", timeout=timeout)
    return reply.data if reply else None


def _output(message):
    shell = _open.get(message.data.get("sid"))
    if shell:
        shell.output(message.data.get("n"), message.data.get("data") or "")


def _closed(message):
    shell = _open.get(message.data.get("sid"))
    if shell:
        shell.gone()


class Shell:
    """One terminal, between a page and ovos_core. `say(text)` and `ended()` are
    called on the house's own loop, which it is made on."""

    def __init__(self, say, ended):
        self.say, self.ended = say, ended
        self.sid = secrets.token_urlsafe(16)
        self.loop = asyncio.get_running_loop()
        self.keys = 0               # numbers the keys, as the screen's pieces are numbered:
        self.next, self.early = 0, {}   # the bus may turn two messages round
        self.lock = threading.Lock()

    def _start(self, cols, rows, lang):
        """In a thread: ask until the terminal's side answers (it may be on its way, PATIENCE)."""
        end = time.monotonic() + PATIENCE
        tries = 0
        while time.monotonic() < end and self.sid in _open and on():
            tries += 1
            got = ask(PREFIX + "open", {"sid": self.sid, "cols": cols, "rows": rows, "lang": lang})
            if got is None:
                continue
            error = got.get("error")
            if not error or (error == "sid" and tries > 1):     # "sid": an earlier ask came through after all
                return None
            return str(error)
        return "no answer"

    async def start(self, cols, rows, lang):
        """None, or why not."""
        _open[self.sid] = self
        error = await self.loop.run_in_executor(None, self._start, cols, rows, lang)
        if error:
            _open.pop(self.sid, None)
            LOG.warning("Emkay Terminal could not be opened: %s", error)
        return error

    def output(self, n, text):
        if not isinstance(n, int):
            return
        with self.lock:
            if n < self.next:
                return
            self.early[n] = text
            while self.next in self.early:
                self.loop.call_soon_threadsafe(self.say, self.early.pop(self.next))
                self.next += 1

    def input(self, text):
        used()
        _emit("input", sid=self.sid, n=self.keys, data=text)
        self.keys += 1

    def resize(self, cols, rows):
        _emit("resize", sid=self.sid, cols=cols, rows=rows)

    def alive(self):
        _emit("alive", sid=self.sid)

    def gone(self):
        if _open.pop(self.sid, None):
            self.loop.call_soon_threadsafe(self.ended)

    def close(self):
        if _open.pop(self.sid, None):
            _emit("close", sid=self.sid)

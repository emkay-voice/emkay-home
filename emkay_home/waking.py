"""The first question after a start is understood (#137).

OpenVoiceOS says it is ready before it can match a sentence: Model2Vec loads its model the first time somebody asks, and
until then the question is answered by whoever takes what nobody understood.

So the house asks first, when the skills are loaded: Model2Vec what time it is, until it knows, after some seconds. Nobody
answers: `intent.service.intent.get` only matches. `awake()` says so, for the page *About Emkay Home* and for `/api/info`.
It happens again each time OpenVoiceOS has started: after an update, or a new language.

Padatious goes on training in the background, for minutes when the skills are new to it. OpenVoiceOS' common skills are
understood meanwhile, but answers are slower, and Emkay's own skills may have to wait for it. The log says when it is done.
"""
import json
import logging
import threading
import time

from . import settings

LOG = logging.getLogger("emkay-home")

#: asked by nobody, in the house's language: a sentence every house has a skill for
QUESTION = {
    "en": "what time is it", "da": "hvad er klokken", "de": "wie spät ist es", "es": "qué hora es",
    "ca": "quina hora és", "gl": "que hora é", "eu": "zer ordu da", "fr": "quelle heure est-il", "it": "che ore sono",
    "nl": "hoe laat is het", "pt": "que horas são", "sv": "vad är klockan", "nb": "hva er klokka",
}
#: the stages of the pipeline that begin their work with the first question. The others ask skills or a model, or talk
LOOKS = ("ocp", "padatious", "adapt")
M2V = "m2v"
PATIENCE = 60       # seconds: without a skill that tells the time, Model2Vec would never know
TRAINING = 600      # and for Padatious, which has much to do on a small machine
_awake, _started = threading.Event(), threading.Event()


def awake() -> bool:
    return _awake.is_set()


def asleep() -> None:
    """OpenVoiceOS is about to start again."""
    _awake.clear()


def _conf() -> dict:
    try:
        return json.loads((settings.OVOS_CONFIG / "mycroft.conf").read_text())
    except (OSError, ValueError):
        return {}


def _ask(bus, msg_type: str, data: dict, answer: str, timeout: float):
    """What the answer says, None when there is none."""
    from ovos_bus_client.message import Message
    reply = bus.wait_for_response(Message(msg_type, data), answer, timeout=timeout)
    return (reply.data or {}) if reply else None


def wake(bus) -> None:
    """Everything that is slow the first time, once before anybody asks."""
    conf = _conf()
    lang = conf.get("lang") or "en-us"
    pipeline = [str(p) for p in (conf.get("intents") or {}).get("pipeline") or []]
    question, begun = QUESTION.get(lang[:2].lower(), QUESTION["en"]), time.monotonic()

    def match(*stages):
        others = [p for p in pipeline if not any(s in p for s in stages)]
        got = _ask(bus, "intent.service.intent.get", {"utterance": question, "lang": lang, "exclude_pipeline": others},
                   "intent.service.intent.reply", 30)
        return (got or {}).get("intent")

    until = time.monotonic() + PATIENCE
    has_m2v = any(M2V in p for p in pipeline)
    while has_m2v and not match(M2V):
        if _started.is_set():
            return                  # started once more meanwhile
        if time.monotonic() > until:
            LOG.warning("Model2Vec doesn't know %r after %s seconds", question, PATIENCE)
            break
        time.sleep(1)
    if has_m2v:
        _awake.set()
        LOG.info("the house understands common questions, %.0f seconds after the skills were there", time.monotonic() - begun)
    until = time.monotonic() + TRAINING
    while _ask(bus, "mycroft.skills.train", {}, "mycroft.skills.trained", 15) is None:
        if _started.is_set():
            return
        if time.monotonic() > until:
            LOG.warning("Padatious isn't done after %s seconds", TRAINING)
            break
    for stage in LOOKS:
        if any(stage in p for p in pipeline):
            match(stage)
    if _started.is_set():
        return
    _awake.set()
    LOG.info("the house understands all its skills, %.0f seconds after the skills were there", time.monotonic() - begun)


def _run() -> None:
    from ovos_bus_client import MessageBusClient
    bus = MessageBusClient(host="127.0.0.1", port=8181)

    def initialized(_message):
        asleep()
        _started.set()
    bus.on("mycroft.skills.initialized", initialized)
    bus.run_in_thread()
    bus.connected_event.wait()
    if (_ask(bus, "mycroft.skills.is_ready", {}, "mycroft.skills.is_ready.response", 5) or {}).get("status"):
        _started.set()              # it was there before us
    while True:
        _started.wait()
        _started.clear()
        try:
            wake(bus)
        except Exception as e:  # noqa: BLE001 - the house runs without it
            LOG.warning("OpenVoiceOS isn't asked before the first question: %s", e)
            _awake.set()


def start() -> None:
    threading.Thread(target=_run, name="waking", daemon=True).start()

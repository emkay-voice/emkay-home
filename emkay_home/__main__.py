"""emkay-home: the page, and hivemind-core next to it.

    python -m emkay_home            # both
    python -m emkay_home --no-hivemind
"""
import argparse
import asyncio
import logging

from . import app, asks, calendars, defaults, deliver, emkays, guardian, ha, haapp, hive, home, house, kept, media, move, music, netscan, panel, panelpage, peers, people, settings, site, speakers, speech, taps, waking


async def main(run_hivemind=True):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s emkay-home %(levelname)s %(message)s")
    # the house's own requests in the house's network log, first: everything after is in it
    guardian.log_this_process()
    # another house moving in: its files take their place before anything reads them
    try:
        move.finish()
    except OSError as e:
        logging.getLogger("emkay-home").error("the rest of the house could not move in: %s", e)
    haapp.new_password()
    first = house.seed_ovos_profile()
    try:
        # what is installed by hand comes along in an update: ovos_core runs this (kept.py)
        kept.seed(settings.OVOS_CONFIG)
    except OSError as e:
        logging.getLogger("emkay-home").warning("skills installed by hand are not kept: %s", e)
    try:
        # what comes with the house now, also in a house from before
        defaults.follow(first)
    except (OSError, ValueError, KeyError) as e:
        logging.getLogger("emkay-home").warning("the house's skills are left as they were: %s", e)
    try:
        # who is talking to the house (people.py); nothing happens before somebody is on the list
        people.ensure()
    except (OSError, ValueError) as e:
        logging.getLogger("emkay-home").warning("the house can't tell its people apart: %s", e)
    hive.write_server_config()
    hive.allow_emkays()
    panel.prepare()
    speech.look_for_ha()
    speech.apply(restart=False)
    app.make_app().listen(settings.LISTEN_PORT, settings.LISTEN_HOST)
    logging.getLogger("emkay-home").info("the page is on %s:%s", settings.LISTEN_HOST, settings.LISTEN_PORT)
    tasks = [asyncio.create_task(site.keep_updated())]
    # who is here, before hivemind-core lets them in (emkays.py)
    await emkays.start()
    if run_hivemind:
        tasks.append(asyncio.create_task(hive.keep_running()))
    # the house in Home Assistant, if it has been connected (ha.py)
    tasks.append(asyncio.create_task(ha.start()))
    # every brand in the house in one home, and its voice (home.py)
    tasks.append(asyncio.create_task(home.start()))
    # the family's calendars, lists and schedules, and their voice (calendars.py)
    tasks.append(asyncio.create_task(calendars.start()))
    # the house's network: what is on it, who is home, is the internet there (netscan.py)
    tasks.append(asyncio.create_task(netscan.start()))
    # the house's music, searched for the Emkays and played on them (media.py)
    tasks.append(asyncio.create_task(media.start()))
    # ... also for those that think here (music.py)
    tasks.append(asyncio.create_task(music.start()))
    # ... and played on the house's own speakers, in the room asked for (speakers.py)
    tasks.append(asyncio.create_task(speakers.start()))
    # ... lent to Emkays that think for themselves (peers.py)
    tasks.append(asyncio.create_task(peers.start()))
    tasks.append(asyncio.create_task(peers.follow_skills()))
    # a tap on an Emkay's screen, to the house skill that showed it (taps.py)
    tasks.append(asyncio.create_task(taps.start()))
    # what the house says by itself – a reminder, a timer, a plan – where someone hears it (deliver.py)
    tasks.append(asyncio.create_task(deliver.start()))
    # who uses the Emkays, and who is at each now (people.py)
    people.start()
    # the first question is understood too: the house has asked before anybody else does (waking.py)
    waking.start()
    # a skill asked for by voice, for someone signed in to say yes to (asks.py)
    tasks.append(asyncio.create_task(asks.listen()))
    # what the house sends out and fetches (guardian.py)
    tasks.append(asyncio.create_task(guardian.start()))
    # the Emkays in the house, as a page of the house's control panel
    panelpage.start()
    await asyncio.Event().wait()


def run():
    p = argparse.ArgumentParser(prog="emkay-home")
    p.add_argument("--no-hivemind", action="store_true", help="only the page")
    a = p.parse_args()
    asyncio.run(main(not a.no_hivemind))


if __name__ == "__main__":
    run()

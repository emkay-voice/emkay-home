# <img src='https://raw.githubusercontent.com/emkay-voice/design/main/icons/emkay-home.png' card_color='#000000' width='50' height='50' style='vertical-align:bottom'/> Emkay Home

**The OpenVoiceOS for the house** – the one your Emkays – phones, tablets, PCs and TVs with
[Emkay](https://emkay.ai) – think in, or borrow the home from. As easy as
Emkay itself: open the page, tap here and there, and you're up.

> **Status: early alpha.** Docker compose with OVOS, hivemind-core and the
> house page; "Add an Emkay" with a QR code; the house's own certificate;
> Emkay itself served from the house; speech in the house; in all of Emkay's
> languages. There are [five ways to get one](#get-it): one line, a Raspberry Pi
> image, a PC image, a Home Assistant app, or on the computer you already have.
> Background and decisions: [emkay-voice/emkay#33](https://github.com/emkay-voice/emkay/issues/33).

## What it is

Emkay runs OpenVoiceOS in the browser of a device – a phone, tablet, PC or
TV. With Emkay Home the questions go to an OpenVoiceOS in the house instead:
the device keeps the
face, the wake word, the microphone and the speaker; the house has the
skills. Every Emkay in the house shares the same assistant.

Setting that up used to be for nerds (`hivemind-core add-client` in a
terminal, a key and a password typed on the device, a TLS certificate). In
Emkay Home:

- Open its page → pick a language and a password → it's running.
- **"Add an Emkay"** shows a QR code. Scan it with the device → Emkay opens as
  a satellite of the house. Nobody sees the word HiveMind, a key or a
  password, and nothing goes by mail (a pairing link in a mail can end up in
  someone's link scanner – the QR code goes straight from screen to device).
- The paired Emkays by room (kitchen tablet, bedroom phone, the living-room TV…), with who is
  here now, and a way to remove one.

## Get it

Five ways to the same house. Pick the one that fits the machine you have; each has its own
guide on [emkay.ai/home](https://emkay.ai/home/), step by step.

| | For | Guide |
|---|---|---|
| [One line in a terminal](#on-a-linux-machine) | A Linux machine that is always on: a Raspberry Pi, an old PC, a VM or a Proxmox container | [line](https://emkay.ai/home/line/) |
| [Raspberry Pi image](#an-image-for-a-raspberry-pi-or-an-old-pc) | A Raspberry Pi 4 or 5 with nothing on it – no terminal | [pi](https://emkay.ai/home/pi/) |
| [PC or VM image](#an-image-for-a-raspberry-pi-or-an-old-pc) | An old PC, a mini PC or a virtual machine – no terminal | [pc](https://emkay.ai/home/pc/) |
| [Home Assistant app](#in-home-assistant) | Home Assistant OS or Supervised, on a machine with power to spare | [ha-app](https://emkay.ai/home/ha-app/) |
| [On Windows, Mac or Linux](#on-the-computer-you-already-have) | The computer you already have – good for trying it | [app](https://emkay.ai/home/app/) |

### In Home Assistant

For Home Assistant OS and Supervised; with Home Assistant Container or Core, use the one line
on the same machine or another.

1. **Settings → Apps → ⋮ → Repositories** (*Add-ons* before Home Assistant 2026.2): add
   `https://github.com/emkay-voice/emkay-home`.
2. Install **Emkay Home**, start it, and open its web page. *Show in sidebar* puts the house
   page in Home Assistant's side menu.

New versions come as updates in Home Assistant, and everything the house keeps is in its
backups. If the Whisper or Piper app runs there too, the house can use it for its speech.
More in [the app's own guide](ha-addon/emkay_home/DOCS.md).

### An image for a Raspberry Pi or an old PC

[emkay-home-bootable](https://github.com/emkay-voice/emkay-home-bootable) has Emkay Home ready
to write: one image for a Raspberry Pi 4 or 5, and one for a PC or a VM. Write it, start the
machine, open `http://emkay-home.local`, and the page shows the house getting ready.

These are early: the first start fetches the house from the internet, a PC needs a cable to
the router, and the PC image can't be updated yet other than by writing a new one. Images with
everything in them, that work without the internet and update with a way back, are being made.

### On a rented server

For a family without a machine that is always on, a school or a company: the same house in the
cloud, on a server you rent yourself. New, and with a few things to know first –
[cloud/README.md](cloud/README.md).

### Move the house

From the old PC to a new one, or to the cloud and back: *Move the house* on the house page packs
everything the house knows in one sealed file, and unpacks it in another house. The Emkays are
added again.

### On the computer you already have

[emkay-home-portable](https://github.com/emkay-voice/emkay-home-portable) has *Start Emkay Home*
and *Stop Emkay Home* for Windows, macOS and Linux: unzip and double-click. When the computer
sleeps, so does the house.

### On a Linux machine

A Raspberry Pi 4/5 (64-bit), an old PC, a VM or a Proxmox LXC container with Linux on it.
Then one line:

```sh
curl -fsSL https://emkay.ai/home.sh | bash
```

The installer ([`install/home.sh`](install/home.sh)) looks at the machine,
installs Docker if it is missing (Debian, Ubuntu, Raspberry Pi OS, Fedora,
CentOS/RHEL, Mint, Arch, openSUSE, Alpine), puts the setup in
`/opt/emkay-home`, starts it, and ends with the address to open – and a QR
code to scan. Quietly: one line per step on the screen, everything
else in `/tmp/emkay-home-install.log`. In Emkay's languages, after `$LANG`
(or `--lang da`). Running it again updates; `… | bash -s -- --uninstall`
removes it (and asks before deleting any data). In an LXC container, turn on
*nesting* (and *keyctl* if unprivileged) – the installer tells you if it is
missing.

Afterwards, `emkay-home` on the machine looks after it:

```sh
emkay-home              # is it running, its address, a QR code
emkay-home update       # the newest Emkay Home (the same as the one line again)
emkay-home logs         # what the house is doing
emkay-home restart | start | stop
emkay-home shell        # Emkay Terminal inside the assistant
emkay-home uninstall
```

`emkay-home shell` opens [Emkay Terminal](https://github.com/emkay-voice/terminal)
in the assistant's own container, where its skills and its bus are: the same
commands as in Emkay's browser – `help`, `ls-skills`, `ovos-say-to "…"`,
`bus watch`, `ologs -f`, `nano`, `emkay skills reload`, `python` – and
`man <command>` explains each in plain words. It is put there the first time you
open it. `emkay-home shell -c "emkay status"` runs a single line. When you log
in over ssh, a short greeting with the little face says whether the house is
running and where to go from here.

The same terminal is on the house's page too, for those who make skills or want
to look under the hood: **About Emkay Home → Turn on Emkay Dev → Open Emkay
Terminal**. It is the real thing – the house's OpenVoiceOS with its files, logs
and `pip` – so:

- Emkay Dev is off until you turn it on, and turns itself off when it hasn't been
  used for an hour. Off, nothing in the house listens for a terminal.
- It takes the house's password. An Emkay paired with the house can open the
  house's settings with its key, but not the terminal.
- It uses the address the house already has: no new port, and OpenVoiceOS' bus
  stays on the machine itself.
- A skill or plugin you `pip install` there gets its page in the control panel, and comes
  along in updates, as below. Other
  Python packages are gone when an update gives OpenVoiceOS a new container.

A new Emkay doesn't need the terminal: open the house's address and tap
**Add an Emkay**.

By hand, with Docker already there:

```sh
git clone https://github.com/emkay-voice/emkay-home
cd emkay-home/compose
cp .env.example .env        # time zone, ports
docker compose up -d
```

Then open `http://<that machine>/` on a phone, tablet or PC on the same network and
follow the page. The first start takes a few minutes while OpenVoiceOS
installs its skills.

## How it fits together

```
a device with Emkay                             the house (docker compose, host network)
 ┌───────────────────────┐                      ┌───────────────────────────────────────────┐
 │ face, wake word, mic, │  https://<house>/    │ Caddy ── /          → emkay_home (the page)│
 │ speech, voice         │ ───────────────────► │      └─ /hivemind   → hivemind-core ─┐     │
 │ (Emkay, any browser)  │  wss://…/hivemind    │         (tls internal: the house's   │     │
 └───────────────────────┘                      │          own CA)                     ▼     │
                                                │ ovos_messagebus ◄── ovos_core + skills     │
                                                └───────────────────────────────────────────┘
```

| Service | Image | What |
|---|---|---|
| `ovos_messagebus`, `ovos_core` | [ovos-docker](https://github.com/OpenVoiceOS/ovos-docker)'s own (`smartgic/ovos-*:alpha`), `ovos_core` with the house's skills put in ([`core/`](core/Dockerfile)) | stock OpenVoiceOS, as ovos-docker's "server" compose runs it – no microphone or speaker in the house; the Emkays are the ears and the voice |
| `emkay_home` | this repo ([`image/`](image/Dockerfile)) | **hivemind-core 5** (Noise), and **the house page** ([`emkay_home/`](emkay_home)) |
| `emkay_home_panel` | this repo ([`panel/`](panel/Dockerfile)) | the stock [OpenVoiceOS control panel](https://github.com/OpenVoiceOS/ovos-control-panel) for the house's OVOS, on localhost |
| `emkay_home_stt`, `emkay_home_tts` | this repo ([`speech/`](speech/Dockerfile)) | speech in the house, when chosen: the stock `ovos-stt-server` with OpenVoiceOS' onnx-asr plugin (a model per language) and `ovos-tts-server` with OpenVoiceOS' phoonnx (Emkay's voices). Until then they wait, doing nothing |
| `emkay_home_restarter` | `docker:cli` | restarts `ovos_core` (a new language) and the speech servers (a new choice) when the house page asks; the only thing with the Docker socket, and no network |
| `emkay_home_ollama` | `ollama/ollama` – optional, [`compose/assistant.yml`](compose/assistant.yml) | the house's assistant's model, on localhost only; not there unless added |
| `caddy` | `caddy:2` | one https address for everything, with the house's own certificate ([`caddy/Caddyfile`](caddy/Caddyfile)): the house page at `/`, hivemind-core at `/hivemind`, Emkay at `/emkay/`, Emkay Blocks at `/blocks/`, the control panel on port 8500 |

Emkay Home is a profile and a page on top of stock OpenVoiceOS, not a fork:

- **Emkay's skills and defaults** – [`emkay_home/profile/`](emkay_home/profile)
  is seeded into the OVOS config on the first start: `skills.list` (made by
  [`tools/sync_profile.py`](tools/sync_profile.py) from the same
  `requirements/` app.emkay.ai is built from, so the house and the browser
  stay alike) and `mycroft.conf` (ovos-installer's intent pipeline, "about
  Emkay" instead of ovos-skill-personal). After that they are the house's to
  change.
- **What the house reached on the internet** – `skills.list` adds
  [ovos-network-log](https://github.com/emkay-voice/ovos-network-log): the
  house's OVOS (`ovos_core`) writes the same network log as Emkay in the
  browser, so [Guardian](https://github.com/emkay-voice/ovos-skill-guardian)
  can answer "what did you send today?" and "what just happened?" for the
  house too. Host names and amounts only – never addresses, questions or
  answers.
- **hivemind-core** is used through its own client database, like
  `hivemind-core add-client` – a house set up here can still be looked after
  with the stock CLI (`docker exec -it emkay_home hivemind-core list-clients`).
- **The pairing page** could well go upstream to HiveMind, which has no such
  thing yet.

### The house page

`https://<house>/` is ovos-gui-web's settings shell with no face – the same
as ⚙ on an Emkay's screen – drawing the house's pages of its control panel
([The control panel](#the-control-panel)), so there is one of each. Emkay Home
only configures it ([`emkay_home/web/shell.js`](emkay_home/web/shell.js)):

- **The front** has one kind of thing: tiles. Each is a place to go, and says itself how
  it is there (`/api/front`): *Emkays*, *Skills*, *The home*, *Speech and answers*,
  *Privacy* and *Everything else*. Above them is one line on how the house is, and what it
  needs an answer to: an Emkay that wants in, or a skill an Emkay asks for. With no Emkay
  in the house yet, adding one is there too.
- **Skills** is what the house can do (`/api/shelf`, [`emkay_home/shelf.py`](emkay_home/shelf.py)): first how
  to get more – the skill store and Emkay Blocks – then the ones you fetched or made, then
  what came with the house: those with settings of their own, and the rest under *Show all*.
  Each has a page: what it does, what to say to it, its settings, and *Turn off*. What you
  fetched or made can be removed; what came with the house can't, as the next update would bring it back.
- **Emkays** is who lives in the house (`/api/emkays`, [`emkay_home/emkays.py`](emkay_home/emkays.py)): a device
  that asks to come in, *Add an Emkay*, and then each Emkay by the room it stands in, with whether it
  is here now and whether it thinks in the house or for itself. Each has a page: its name, its room – "turn off the light" said there is
  the light in that room –, *Say something here* to find out which it is, and *Remove*. Every Emkay has
  a place of its own that it and the house both work out from its key, so there is nothing to set up.
  An Emkay can change where it thinks, on itself, with one tap: it is in the house already, so the house gives it the
  key it needs. It is still one Emkay here, with its room and whose it is.
- **People**, under *Emkays*, is who uses them (`/api/people`, [`emkay_home/people.py`](emkay_home/people.py)).
  Nothing needs it, and with nobody on the list everything works as always. See [People](#people).
- **The home** and **Speech and answers** are short lists of the pages that
  belong together, each with its own line. Under *The home* are the hubs it uses, all alike: Home Assistant, openHAB, Homey,
  Hue and the rest that are connected, each with how it is, and *Add a hub* with the others.
- The tiles are the panel's pinned pages (`webui.pages.pinned` in
  [`panel/system.conf`](panel/system.conf)). A page pinned with the star in the panel
  gets a tile too.
- **Everything else**: the panel's menu, without what is under a tile. A page it can't draw opens the
  panel itself in a page of this one's look (`webui.screen.frame_pages`
  `"one"`, `?bare=1`), from the panel's own port.
- **The sign-in** is the shell's lock: the house's one password. The panel's
  API is at `/panel/` on the house's address, behind the same sign-in as its
  own port (Caddy's `forward_auth`), so the page reaches it as itself; its
  name, logo and colours (`webui.branding`) are public, as in the panel.
- **The first start**: a password for the house, then the panel's setup
  guide (`webui.setup`): *Language and place*, *Emkays in the house*, *Try a
  question*.

ovos-gui-web's library is a pinned release, fetched when the image is built
([`tools/fetch_gui_web.py`](tools/fetch_gui_web.py)). When Emkay Code in VS
Code asks for the house, it opens `#/code` here: once signed in, the page says
what Emkay Code gets, and *Allow* sends it back to VS Code with a one-time code.

**Where the house is.** OVOS says the time in its location's time zone, and
without one it is in Kansas; the machine running the house often knows no
better (an LXC or a VM on UTC). So the house page sends the browser's time
zone the first time it is opened, and the house writes OVOS' location from it
– with the main city, for the zones of Emkay's languages (`house.set_location`).

**Blocks and the house.** Signed in on the house page, Blocks from the house
gets the house's names from `/api/home` (the login, or a paired Emkay's key),
and the dev Emkay next to the blocks asks the house's home through
`/api/home/bus` – only what a skill asks (get, find, set, scene.activate,
device.get, room.get) – so a home block tried in Blocks really switches the
light – and hears what happens in the home from `/api/home/events`
(server-sent events: ovos.home.event, ovos.home.changed), so a *when the door
opens* block tried there hears the house's door.

**The house's own skills.** *Skills* lists the skills made in Emkay Blocks and
sent to the house (🏠 *To the house*, in Blocks served from the house) – or
uploaded as a zip, or given as a link to GitHub (a `git+https://github.com/…`
line in `skills.list`) –, with
*Edit* – back into Blocks, from the blocks they were made from – *Remove*
(after a warning: they are deleted) and *Make one in Emkay Blocks*. The house keeps them in
its OVOS config volume (`emkay-skills/<package>/<revision>/`) with a line in
`skills.list`, so ovos_core installs them when it starts; a removed one is
put on OVOS' blacklist, as ovos_core never uninstalls (`emkay_home/skills.py`).

**The store in the house.** *Skill store* on the house page is the Emkay store itself, in a
frame as in an Emkay, to look around and search in and get skills from; the *Skills* page
lists what is installed and can find more. Both show only what fits this house: ovos_core looks through it beforehand and tries each package
out without installing it, with the house's own packages held at their versions. What
would need an older or a newer one of those isn't shown, and is refused if it is asked
for anyway; `pip` in Emkay Terminal is held the same way. Until the store has been
looked through – a few minutes after an update – it is empty. Installing, updating and
removing takes the house's password: an Emkay's pairing key opens the house's pages,
but every phone in the house has one, so it installs nothing (`emkay_home/panel.py`).
To turn installing off altogether, set `skills.installer.allow_pip` to `false`.

**An Emkay asks.** *Get* → *In the house* on a paired Emkay asks the house for the skill
(`emkay_home/asks.py`, `/api/skill-ask` with its key). The question is shown on the house page
with the Emkay's name, and nothing is installed before someone signed in there says yes. An
Emkay's key can't say yes, only what fits the house can be asked for, and a question waits for
a day.

**What the house says by itself.** A timer, a reminder or a plan is said on the Emkay it was set on; if
that one isn't here, on the others in the same room, and else on all of them, with a chime first
([`emkay_home/deliver.py`](emkay_home/deliver.py)). *Reminders from the house* on an Emkay's page lets it say only
its own. Plans for later – "turn on the light in an hour" – are kept in the house
([ovos-skill-when](https://github.com/emkay-voice/ovos-skill-when)), so they happen with every Emkay closed.

**Music for the Emkays that think here.** "Play Kim Larsen" finds the same music as the house lends to the others –
the music folder, radio, YouTube – and plays it on the Emkay that asked
([`emkay_home/music.py`](emkay_home/music.py)).

**By voice it is asked for too.** "Install the chess skill", said to an Emkay that thinks in the
house, shows the same question on the house page, and the answer is said on that Emkay. A yes said
aloud installs nothing, as it could be anyone's (`skills.installer.ask` in `mycroft.conf`,
[ovos-skill-store](https://github.com/emkay-voice/ovos-skill-store)).

**What a browser can't do itself.** Some skills need the house: *Build Buddy* fetches LEGO's and
IKEA's building instructions, which a web page may not read, and shows them a step at a time. An
Emkay that thinks for itself borrows that from the house (`emkay_home/peers.py`).

**Skills installed by hand stay.** An update gives OpenVoiceOS a new container, and
what was installed in it goes with the old one. So the house remembers the skills
and plugins you install in Emkay Terminal or from the store, and installs them again
(`emkay_home/kept.py`), one at a time, while everything the house already has stays
at its version. One that doesn't fit the new version is left out, and the rest
work: the house page names it, *Your own skills* lets you forget it, and it is tried
again at the next update. The house's own list is treated the same way when
something in it doesn't fit.

**Guardian for the house.** The house's OpenVoiceOS logs every request it
makes with ovos-network-log (added to `skills.list` in houses set up before
it) and sends it on the bus; the house keeps them for a week in
`DATA/network.jsonl`, in Emkay's format – host, how much, who asked, the
service in words, never a path, a query or a body. What the house itself
fetches and sends (Emkay and Blocks, the brands' clouds, Home Assistant …)
goes in the same log: emkay_home runs ovos-network-log too. The page shows
today by host, and marks a host the house hadn't talked to in the week
before.

### Pairing, step by step

1. On the house page (https, behind its password) "Add an Emkay" makes a
   one-time code, valid for 10 minutes, and shows it as a QR code:
   `http://<house>/#t=<code>`.
2. The device opens the **welcome page** (plain http – it may not trust
   the house yet). The code is in the address' fragment, which a browser
   never sends, so it doesn't cross the network in the clear.
3. The welcome page checks whether the device trusts the house's certificate.
   If not, it offers the certificate and a short guide for the device's system;
   if so, it goes straight on to `https://<house>/pair#t=<code>`.
4. That page asks **where Emkay should think**:
   - **Here on the device** (recommended): Emkay keeps its own brain and only
     borrows the home from the house, with
     [ovos-PHAL-plugin-peers](https://github.com/emkay-voice/ovos-PHAL-plugin-peers)
     (`emkay_home/peers.py`). The code is traded (once) for the house's
     peers code, and Emkay opens with `#house=<code>&name=<name>`; it joins
     the house and connects to it over WebRTC on the LAN, with no STUN.
   - **In the house**: the code is traded (once) for a new hivemind-core
     client of its own, and Emkay opens – from the house,
     `https://<house>/emkay/` – with the pairing link
     `#hivemind=<base64 JSON>`: host, port 443, path `/hivemind`, key,
     password, language – and the Noise PSK, worked out by the house (see
     below). Emkay saves it and is a satellite of the house from then on.

   Both are in the house page's one list of Emkays, with how each thinks; for
   one that thinks for itself, a switch says whether it may control the home
   or only ask.

### The house is its own meeting place

Devices with peers find each other through sealed files in a storage. For the
house that storage is the house itself: `DATA/peers-store`, which the house's
peers reads as a folder and the Emkays reach as `https://<house>/peers-store/`
(a small part of WebDAV, `app.PeersStore`, with a password made from the
house's secret – it is in the code and nowhere else). No GitHub, no Nextcloud,
no account; the address and certificate are the ones the Emkays already trust
from being added. An Emkay on the work PC can't reach it and doesn't need to:
peers lends on the LAN only, and My Emkay (sync) is what crosses networks.

### HiveMind 5

The house runs hivemind-core 5, where every connection is a Noise handshake
(`Noise_XXpsk2`). Emkay speaks it since emkay-voice/emkay#121, and still
speaks HiveMind 4 to an older hub. What Emkay Home does about it:

- **The PSK in the pairing link.** hivemind-core 5 derives the Noise PSK from
  the password with argon2id (64 MiB, seconds on an old phone), salted with
  the house's node id. The house works it out once when it pairs an Emkay and
  puts it in the link (`psk`, and `pskNode`, the node id it is for), so the
  phone never has to. The password is still in the link: if the house ever
  gets a new node id, Emkay derives the PSK from it itself.
- **What an Emkay may send.** A new client in hivemind-core 5 may send nothing
  it was not given. The house gives each Emkay what a satellite sends (the
  defaults hivemind-core 4 had) and its answers about itself – `hive.ALLOWED`,
  also for Emkays paired under 4.
- **The house's own key** (its node id) is kept in a volume of its own
  (`hivemind_identity`, `~/.config/hivemind/` – in `/data` for the Home
  Assistant add-on). Emkays remember the key they met first, so a house that
  lost it would have to pair them all again.
- **Coming from 4.0.0:** nothing to do. Paired Emkays, their keys and
  passwords and the client database carry over (an old JSON database stays
  JSON); the Emkays just talk Noise the next time they connect. Checked
  against a house paired under 4.0.0.

hivemind-core 5 is still an alpha on PyPI, so `image/requirements.txt` pins
one release that is tested with Emkay.

### People

One Emkay in the kitchen, and two children who both do maths with it. The house keeps them apart with
[ovos-people-plugin](https://github.com/emkay-voice/ovos-people-plugin), in its own OpenVoiceOS; the page
*People* (under *Emkays*) is where you say who there is:

- **The list**: a name, a year of birth, a picture, and whether they look after the place – a parent, a teacher, the office.
  Those Home Assistant, Homey or Hubitat know are offered: you add them, or say who on the list they are. The phones
  the network scanner follows are offered as somebody already on the list, never as somebody new. The one it may be
  is chosen for you, and still needs your yes: there can be two Emmas. Each person's page shows what they are linked
  to, where a link can be removed. A link only says whether they are home, never who is at an Emkay. The links are
  kept by ovos-people-plugin (`ovos.people.link`), so they work on any OpenVoiceOS.
- **Somebody new** says *"Hi, I'm Peter"* to an Emkay. The list shows his age and that he added himself. In a school
  he waits at the top of the page until you say *Yes* or *Delete*.
- **What kind of place it is**: a home, a school, a company, or open to everybody. It chooses the words,
  whether the Emkays may know who is on the list, so a visitor in the meeting room doesn't see everybody's names,
  and whether somebody new is remembered, waits for a yes, or isn't met at all – and if they are asked how old they
  are. Each can be changed on its own; they are ovos-people-plugin's `show_people`, `new_people` and `ask_age`.
- **Whose an Emkay is**, on its own page: everybody's, or somebody's own. And **who is at it now**: they say
  *"It's Emma now"*, which is taken as said, or you choose it there, which is taken as confirmed. It
  wears off after ten quiet minutes.
- **Taken off the list**: what they learned stays with the teachers, unless you tick that it is to be deleted too.
- **Three pictures** of their own, chosen on their page. Tapped in the right order on an Emkay everybody shares, they show that
  it really is them.
- **Lessons kept aside**: somebody said they were Emma and answered her questions. It counts when you say it was her.

It is the same whether an Emkay thinks in the house or for itself. One that thinks for itself borrows the list, knows you
also when the house is out of reach, and has the lessons on the Emkay itself.

What an Emkay writes itself about who it is, is never taken for it. The names stay in the house, and move with it.
Someone taken off the list stays with the teachers they had. Voices and faces aren't used, and a house in the
cloud won't take a plugin that does.

## The control panel

The OVOS in the house is looked after with OpenVoiceOS' own control panel, in
Emkay's look as in Emkay itself, set the way any distribution of the panel sets
it: in its own system layer of `mycroft.conf` ([`panel/system.conf`](panel/system.conf)),
with no ovos-audio in the house and the house's own setup guide –
skills and plugins, settings, logs, the message bus – at
`https://<house>:8500/` ("Control panel" on the house page). It sits behind
the house page's sign-in: Caddy asks `emkay_home` first (`forward_auth`), and
for a signed-in browser adds the panel's own token on the way, so there is one
password for the whole house and the token is never shown. A browser that
isn't signed in is sent to the house page and back. The panel edits the same
`mycroft.conf` as `ovos_core` and asks ovos-core to install skills, so they
land where they run. `PANEL_PORT` in `.env` moves it.

What the house page shows is pages of the panel too, in a group of their own,
**Emkay Home**, at the top of the menu: so each part of the house exists
once, and the panel, the house page and an Emkay's ⚙ draw the same page. They
are described as data ([`emkay_home/controlpanel.json`](emkay_home/controlpanel.json),
which names the others in `pages`: `controlpanel-add.json`, `-house`, `-skills`,
`-guardian`, `-speech`, `-assistant`, `-ha`, `-lang`, `-cert`, `-emkay`), and
talk to `emkay_home` over OpenVoiceOS' message bus
([`emkay_home/panelpage.py`](emkay_home/panelpage.py), every message in
[`docs/bus.yaml`](docs/bus.yaml)); the panel only reads the files.

| Page | What it does |
| --- | --- |
| The house | How the house is: "Everything is running", or the first thing that isn't; Open Emkay, and Emkay Blocks for a new skill |
| Emkays in the house | Add an Emkay with a QR code (a one-time code that works for ten minutes), let in a device that asks to join, name the Emkays and remove one. The panel's setup guide has it as a step |
| Add an Emkay | Only the QR code, as the house page opens it |
| Your own skills | The skills made in Blocks, uploaded as a zip or fetched from GitHub; Edit (back into Blocks) and Remove |
| Guardian | What the house sent out today, by host, the hosts new this week first |
| Speech | On the devices or in the house, and the house's voice |
| The house's assistant | Off, or a model server and its model |
| Home Assistant | Its address, then Home Assistant's own login; disconnect |
| Language and place | The house's language and time zone |
| The house's certificate | Its fingerprint, and a QR code a phone gets it from |
| Emkay and Blocks | The build the house serves, and looking for a newer one |

Every setting is a form on its page, never JSON. The home's brands are on
the home's own page, **Home** (ovos-PHAL-plugin-home's).

**On an Emkay's screen too.** An Emkay that thinks in the house (a
satellite) draws the same pages on its own ⚙: the house tells it where the
panel's API is (`panel_api` in `/api/house-info`: `https://<house>/panel/`),
and it asks with its pairing key as a Bearer token – the house lets a paired
Emkay's key through `forward_auth` as it lets the house page's sign-in
(not Emkay Code's keys: those may send skills, not run the house). From
app.emkay.ai that is a cross-site request, so `/panel/` answers its CORS
preflight, and a request with a key reaches the panel without the headers of
where it came from: a page can't send a key across sites without that
preflight, and the panel then goes by the key.

### Speech: on the devices, or in the house

Every Emkay can hear and speak by itself, in the browser – that works
everywhere. On a strong machine the house can do it for all of them instead,
better and faster than a phone or tablet: "Speech" on the house page, *on the devices*
or *in the house*. The house looks at the machine (cores, memory) and
suggests which. Nobody picks plugins or models.

In the house, OpenVoiceOS' own servers do the work: `ovos-stt-server` with
[ovos-stt-plugin-onnx-asr](https://github.com/OpenVoiceOS/ovos-stt-plugin-onnx-asr)
(no torch; a model made for each language, loaded the first time that
language is heard) and `ovos-tts-server` with
[phoonnx](https://github.com/TigreGotico/phoonnx), with the same voices as
Emkay: Emkay (Miro) or Emkayla (Dii), chosen on the house page, or a free
voice. Miro and Dii are CC BY-NC-ND 4.0: free for private use, and for
schools and clubs that don't charge; anyone who charges for it asks
TigreGotico first. The house page shows each voice's licence. For Danish the house
names NVIDIA's Danish Parakeet, which hears Danish best of everything
measured, at a fifth of a second a command on four cores
([docs/danish-speech.md](docs/danish-speech.md)). They have their own
config, so the house's OVOS is left alone. Caddy serves them at
`/speech/stt/` and `/speech/tts/`, only for a paired Emkay (its HiveMind key
as a Bearer token). The pairing link tells a new Emkay about it; one paired
earlier asks `/api/house-info`. The first start downloads the models, a few
minutes. Using it from Emkay is
[emkay#39](https://github.com/emkay-voice/emkay/issues/39).

`python tools/speak.py <house> pairing.json` tries it out the way an Emkay
would (the e2e workflow does): the house says something and hears it back,
with how long each took.

### The house's assistant: off until you turn it on

A tablet can't run a large model; the house can. When an Emkay doesn't know,
it can ask the house's assistant – a model the house lends to the Emkays
with peers (the `ovos.persona` offer,
[peers' docs/LENDING.md](https://github.com/emkay-voice/ovos-PHAL-plugin-peers/blob/main/docs/LENDING.md)
part 4). Each Emkay keeps thinking for itself: only when nothing on it
matched does its own ovos-persona ask the house, through
[ovos-peer-persona-plugin](https://github.com/emkay-voice/ovos-peer-persona-plugin), and only if that Emkay has it turned on (*Where should Emkay
think?*) – the text of the question then goes to the house.

**Off by default**, and nothing in the house changes until it is turned on:
no persona, nothing lent, no model. "The house's assistant" on the house
page (Settings) turns it on with a model server:

- **Ollama in the house** – add it next to the rest (it listens on localhost
  only), then choose a model on the house page; the house suggests one for
  the machine and Ollama downloads it:

  ```sh
  cd /opt/emkay-home/compose
  docker compose -f docker-compose.yml -f assistant.yml up -d
  # with an NVIDIA GPU and the NVIDIA Container Toolkit:
  docker compose -f docker-compose.yml -f assistant.yml -f assistant-gpu.yml up -d
  ```

- **One you already have** – any OpenAI-compatible server on the LAN (an
  Ollama on the PC with the big graphics card, LM Studio, …): type its
  address and pick one of its models.

Turning it on writes the house's persona (`ovos-chat-openai-plugin` against
the server) into ovos_core's personas, has ovos_core install
`ovos-openai-plugin`, makes ovos-persona ignore personas from plugins (that
package brings a demo persona pointing at a server on the internet – the
Emkays must never be handed that), lends `ovos.persona`, and restarts
ovos_core. The persona doesn't catch what the house's own pipeline doesn't
know; it answers the Emkays. Off takes it all back.

### Emkay, served from the house

The Emkays load Emkay itself from the house too, not from the internet
([emkay#30](https://github.com/emkay-voice/emkay/issues/30)). Emkay is a
static site, and every deploy of app.emkay.ai is also published as one
download (the release [`site`](https://github.com/emkay-voice/emkay/releases/tag/site)).
`emkay_home` fetches it on the first start and then once a day when there is
a newer build (checked against its sha256, switched in one step), and Caddy
serves it at `/emkay/`. The house page shows which build it serves, with
"Look for a newer one". Until it has been fetched, a paired device opens
app.emkay.ai, which talks to the house the same way. `EMKAY_URL` in `.env`
can point the Emkays at another Emkay instead.

Emkay Blocks comes along the same way (the release
[`site`](https://github.com/emkay-voice/blocks/releases/tag/site) of
emkay-voice/blocks) and is served at `/blocks/`, with a button on the house
page. On the house's own address, Blocks and the Emkay it runs share the
pairing of the Emkay you use there – so Blocks shows the house's rooms,
devices and scenes (`/api/home`), ready to make a skill for the house. From
blocks.emkay.ai a browser keeps that pairing apart.

### Languages

Emkay Home speaks Emkay's languages – English, Danish, German, Spanish,
Catalan, Galician, Basque, French, Italian, Dutch, Swedish and Portuguese (Portugal
and Brazil) – with Emkay's words for things, so the house page and the Emkays
read alike. The texts are in [`emkay_home/locale/`](emkay_home/locale), one
`.dialog` file per text like an OVOS skill (and like Emkay), so OVOS'
translation tooling can read them. The page follows the house's language,
else the browser's. Only English and Danish were written by someone who
speaks them; the others need a native speaker's look.

## Home Assistant

**Connect to my Home Assistant** on the house page: type Home Assistant's
address, log in on Home Assistant's own page, and you're back. The house gets
a long-lived token of its own (nobody types one, and Home Assistant's
password never passes through the house), kept in `/data/ha.json`.
**Disconnect** gives the token back to Home Assistant.

Then, with the [OpenVoiceOS integration](https://github.com/emkay-voice/ha-ovos-integration)
in Home Assistant:

- **The house** is a device there (accept it once under *Discovered*), with
  its control panel's settings, skills and backups.
- **Every Emkay** paired with the house is its own device, *connected via*
  Emkay Home – volume, listening on/off, state, "say" – added when it
  connects, unavailable while it's away, and gone from Home Assistant when
  you remove it here. An automation can turn off listening in the bedroom at
  night without touching the kitchen.
- **Lights and heating by voice:** the house's OVOS gets
  [ovos-assist-pipeline-plugin](https://github.com/emkay-voice/ovos-assist-pipeline-plugin),
  so what Home Assistant's Assist knows ("turn off the light on the stairs")
  goes to Home Assistant, from every Emkay.
- **Assist can be Emkay.** The house can be chosen as the one who answers in
  Home Assistant's Assist – the button, the app on the phone, Home Assistant's
  Voice speakers – with all its skills
  ([how](https://github.com/emkay-voice/ha-ovos-integration#emkay-in-assist)).
  It takes version 0.10.0 of the integration.

It runs [ovos-phal-plugin-ha-link](https://github.com/emkay-voice/ovos-phal-plugin-ha-link)
in `emkay_home` (`emkay_home/ha.py`), on the house's bus. The Emkays may put
their answers about themselves (volume, microphone) on that bus –
`hive.ALLOWED` in their hivemind-core permissions, also for Emkays paired
before – and nothing that makes the house do anything.

## The home

Every brand in the house in one home, by voice from every Emkay – lights,
heat, blinds and what's happening – and all of it stays in the house.

- **Home Assistant** joins by itself with the house's Home Assistant login
  above: what it exposes to voice assistants, its areas as rooms.
- **IKEA DIRIGERA, Philips Hue, Shelly and openHAB** are found on the
  network: **Find and pair** on the control panel's page **Home**, then press
  the button on the hub (Shelly and openHAB have none – they are just added).
- **Homey Pro, Hubitat, Zigbee2MQTT and LK IHC** – and openHAB with a token –
  are connected on the same page in **Connect a brand**: choose it, fill in
  its address and key, and it connects. No JSON to edit.
- On the same page: every device by room, names you use when you speak,
  which room each Emkay stands in (so "turn off the light" means that
  room), and what is said out loud. Water and smoke are always said, on
  every Emkay.

It is [ovos-PHAL-plugin-home](https://github.com/emkay-voice/ovos-PHAL-plugin-home)
running in `emkay_home` (`emkay_home/home.py`) on the house's bus, with the
brands from `image/requirements.txt`, and its voice
[ovos-skill-home](https://github.com/emkay-voice/ovos-skill-home) in the
house's OVOS. What it keeps – your names and rooms, the hubs' keys and what
is filled in on **Connect a brand** – is in
`/data/home`. With Home Assistant connected too, nothing is said twice: what
the home doesn't know ("turn on the TV") still goes to Home Assistant's
Assist.

For making things with the home – a skill in Emkay Blocks for the house –
a paired Emkay can ask `/api/home` (its HiveMind key as a Bearer token): the
rooms, the devices (with their kind, room and what they can do) and the
scenes, by name. Nothing else: no states, nothing it couldn't ask by voice.

### Who is home, and the internet

The house is the one place that can look at the house's network – an Emkay
in a browser can't. On the control panel's page **On the network**: scan,
press **Follow** on the phones and watches that go with a person, and give
each the name the family uses ("Mum", "Sonia"). Then every Emkay can ask
"who is home?" and "is the internet down?" (and hear whether it is the router
or the provider), "is the printer on the network?" – and Emkay Blocks can
start a skill when someone comes home or leaves, or when the internet goes.
Nothing is followed until someone does it, and nothing is sent out.

It is [ovos-PHAL-plugin-network-scanner](https://github.com/emkay-voice/ovos-PHAL-plugin-network-scanner)
running in `emkay_home` (`emkay_home/netscan.py`) on the house's bus, and its
voice [ovos-skill-network-scanner](https://github.com/emkay-voice/ovos-skill-network-scanner)
in the house's OVOS. What it keeps – the followed devices and their names –
is in `/data/netscan`.

An Emkay that thinks for itself and shares with the house borrows it too
(peers' presets `ovos.netscan`, `ovos.presence` and `ovos.internet`): it can
ask who is home and whether the internet works, and hears when someone comes
home or leaves – asking only; following is done here, on the control panel.

## Certificates

A browser gives a page the microphone only over https, and an https page may
only open `wss://` – so the device has to trust the house. Emkay Home makes
**its own certificate authority** (Caddy's `tls internal`): offline, private,
nothing leaves the house. It is installed once on each phone, tablet and PC –
the welcome page helps. An accepted "not secure" warning is not enough: the
browser then never asks for the microphone, and Emkay can't be installed as
an app.

Already have a trusted certificate for the house (Home Assistant / Nabu
Casa, a Cloudflare tunnel, Tailscale) or your own domain? See
[docs/certificates.md](docs/certificates.md). Emkay.ai runs no certificate
service, and the house doesn't need the internet for its certificate.

## Roadmap

- A Proxmox helper that makes the LXC container itself.
- **Hardware presets** ("private" / "fast", GPU detection), so nobody picks
  STT/TTS plugins by hand.
- Screenshots in the certificate guide; native speakers' look at the texts.

## Development

```sh
python -m venv .venv && .venv/bin/pip install -r image/requirements.txt -e .
EMKAY_HOME_DATA=/tmp/eh/data EMKAY_HOME_OVOS_CONFIG=/tmp/eh/ovos EMKAY_HOME_SITE=/tmp/eh/site \
  HTTP_PORT=8080 HTTPS_PORT=8443 .venv/bin/emkay-home
# Caddy in front of it:
podman run --rm --network host -e HTTP_PORT=8080 -e HTTPS_PORT=8443 \
  -v ./caddy/Caddyfile:/etc/caddy/Caddyfile:ro,Z -v /tmp/eh/site:/emkay-site:ro,z docker.io/library/caddy:2
# and an ovos-messagebus for hivemind-core to talk to
```

[`tools/smoke.py`](tools/smoke.py) walks through the house like a person
would – welcome page, certificate, first start, "Add an Emkay", pairing, the
list – and prints the pairing link:

```sh
python tools/smoke.py 192.168.1.10 --http 8080 --https 8443 [--panel 8500]
```

## Questions and ideas

Ask, share an idea or show what you made in [Emkay Home Help](https://github.com/orgs/emkay-voice/discussions/categories/emkay-home-help) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/emkay-home/issues).

## License

Apache 2.0, like OpenVoiceOS.

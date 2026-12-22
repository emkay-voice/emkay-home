# Emkay Home

The OpenVoiceOS for the house, with every Emkay in it – phone, tablet, PC or
TV – as its satellite. This add-on is the same house as the normal
installation ([emkay.ai/home](https://emkay.ai/home/)), in one container on
your Home Assistant – an option when the machine Home Assistant runs on has
power to spare for the house too.

## Set it up

1. Start the app and open **Open Web UI**: the house page, in Home Assistant.
   Turn on **Show in sidebar** to have it in the side menu. It is there for
   administrators, and asks for the house's own password too.
2. Pick a language and a password, and add each Emkay with a QR code.
3. The Emkays go to the house's own address, `https://<home assistant>:8443/`,
   where the house page is as well. A device's browser warns about the
   certificate the first time, as the house makes its own. The welcome page
   (`http://<home assistant>:8480/`) explains how to trust it.

The house page's **Home Assistant** card connects the house to this Home
Assistant (`http://homeassistant.local:8123`), and with the
[OpenVoiceOS integration](https://github.com/emkay-voice/ha-ovos-integration) the
house and every Emkay become devices here.

## Emkay in Assist

Connected, the house can be the one who answers when you press Home Assistant's
Assist button: **Settings → Voice assistants → Add assistant**, and choose
**Emkay Home** under *Conversation agent*. It answers there without saying it out
loud at home. Home Assistant's own assistant is still there beside it.

## Options

| Option | Default | |
|---|---|---|
| `https_port` | 8443 | The house page and the Emkays |
| `http_port` | 8480 | The welcome page, and the house's certificate |
| `panel_port` | 8500 | The OpenVoiceOS control panel |
| `names` | | More names the house may be opened by, comma-separated |
| `new_password` | | The way in when the house's password is forgotten: write a new one and restart the app. It is taken out of here again |

Everything else is set on the house page.

Change a port only if something else on Home Assistant uses it; the paired
Emkays have to be added again when `https_port` changes.

## Updates

Home Assistant says when there is a new version, with what is new in it – at
most one a day. Its number is the day it was made. An update keeps everything
below, and takes a few minutes: OpenVoiceOS fetches the house's skills again,
and those you have installed yourself.

## What is kept

Everything – the password, the paired Emkays, OVOS' settings and skills, the
house's certificate authority – is in the add-on's own storage, so it is in
Home Assistant's backups. The speech models and Emkay itself are downloaded
again when needed and are left out of them.

## Speech in the house

**Speech** on the house page works here too: the house picks what fits the
machine. On a small Home Assistant, or a busy one, leave speech on the devices.

If the **Whisper** or **Piper** app runs here too, **Speech** can use it
instead of the house's own. Each is chosen by itself. For Danish the house's
own hears far better than the smaller Whisper models.

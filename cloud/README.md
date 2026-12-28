# A house in the cloud

Emkay Home on a server you rent: the same house, on other ground. For a family without a machine
that is always on, and for a school or a company. One house for each – never several in one.

> **Early.** Checked in CI against Let's Encrypt's own test server (`tools/cloud_check.sh`), not yet
> on a real rented server. Plan and what is left: [#157](https://github.com/emkay-voice/emkay-home/issues/157).

## Before you choose

- **Whoever owns the ground can in principle look into the house.** At home that is you. On a rented
  server it is the company you rent from. Choose one you trust, in a country you are fine with.
- **It can't reach your lamps and speakers** – they are at home, and the house isn't. A helper at home
  that lends them to it is planned. Until then it is skills, teachers, lists, calendars and music.
- **It costs what the server costs.** 4 GB of memory is the least, 8 GB is better; 40 GB of disk.

## Make one

Any provider that takes *cloud-init* (*user data*, *cloud config*) when you make a server, with
**Ubuntu 24.04** or **Debian 13** and a public IPv4 address. At Hetzner the field is called *Cloud config*.

1. Make the key to the house, and its fingerprint, in a terminal:

   ```sh
   key=$(openssl rand -hex 24); echo "key: $key"; printf %s "$key" | sha256sum
   ```

2. Put this in the field, with the fingerprint (the long line `sha256sum` wrote, without the `-`):

   ```yaml
   #cloud-config
   runcmd:
     - curl -fsSL https://raw.githubusercontent.com/emkay-voice/emkay-home/main/cloud/start.sh | bash -s -- --key-sha256 FINGERPRINT
   ```

   Only the fingerprint: what is in that field is kept by the provider. The key itself is yours alone.

3. Make the server. After some minutes, open `https://ADDRESS/#k=KEY` with its IP address and your key.
   Choose a password, and add your first Emkay with the QR code.

The key works once. Until the house has a password, nobody gets in without it.

On a server you already have: `curl -fsSL https://emkay.ai/home.sh | bash -s -- --cloud`. It makes the
key itself and shows the link. The firewall is then yours to see to (below).

## What is different from a house at home

| | |
|---|---|
| Certificate | From Let's Encrypt, for the IP address itself – nothing to install on the devices. It lasts six days and is renewed by the house. |
| First start | Only with the key. |
| Password | At least 10 characters. After five wrong ones the house waits, longer each time. |
| Adding an Emkay | With the QR code. A device can't ask to join by itself. |
| The network | The house doesn't look for devices or speakers: the network there is other people's. |
| Firewall | `start.sh` closes everything but 80, 443, 8500 (the control panel's pages, behind the sign-in), ssh, and the UDP ports Linux hands out, where Emkays that think for themselves connect (WebRTC, encrypted). |
| Updates | Every night, the house and the server's own security updates. |
| People | Whoever you put on the list is on a server you rent, with what they learn from the teachers. For a school that is personal data about children: use first names or nicknames, and ask those it takes. Voices and faces are never used here. |

## A name instead of a number

The house doesn't need one: its name is what you call it in Emkay. But a name follows along if the
house moves, and it is nicer to type. Get one that points to the server's IP address –
[deSEC](https://desec.io) and [DuckDNS](https://www.duckdns.org) are free, or use a domain of your own – and
then, on the server:

```sh
curl -fsSL https://emkay.ai/home.sh | bash -s -- --address my-house.dedyn.io
```

Emkays that were added by the number have to be added again.

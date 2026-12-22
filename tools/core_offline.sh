#!/usr/bin/env bash
# A new house without internet: OpenVoiceOS must come up with every skill of the
# house, from what is in its image (core/Dockerfile). As compose starts it, on a
# network that leads nowhere.
#
#   docker build -f core/Dockerfile -t ghcr.io/emkay-voice/emkay-home-core:ci .
#   EMKAY_HOME_VERSION=ci tools/core_offline.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME=offline
DC="docker compose -f compose/docker-compose.yml -f tools/offline.yml"
trap '$DC logs --no-color --tail 200 ovos_core > offline.log 2>&1 || true; $DC down -v >/dev/null 2>&1 || true' EXIT
$DC pull -q ovos_messagebus
# what emkay_home puts there when it starts
docker run --rm -v offline_ovos_config:/c -v "$PWD/emkay_home:/e:ro" --user 0 --entrypoint sh \
  "ghcr.io/emkay-voice/emkay-home-core:${EMKAY_HOME_VERSION:-latest}" \
  -c 'cp /e/profile/skills.list /e/profile/mycroft.conf /c/ && cp /e/kept.py /c/emkay-kept.py && chown -R 1000:1000 /c'
start=$SECONDS
$DC up -d --no-build --no-deps ovos_messagebus
$DC up -d --no-build --no-deps ovos_core
in_core() { $DC exec -T ovos_core "$@"; }
if in_core python -c 'import urllib.request as u; u.urlopen("https://pypi.org", timeout=5)' 2>/dev/null; then
  echo "it has internet: this tests nothing"; exit 1
fi
for _ in $(seq 120); do in_core ovos-hc -s skills >/dev/null 2>&1 && break; sleep 5; done
in_core ovos-hc -s skills || { echo "OpenVoiceOS did not come up"; $DC logs --no-color --tail 150 ovos_core; exit 1; }
echo "OpenVoiceOS is up after $((SECONDS - start)) s, without internet"
sleep 5
in_core python - <<'EOF'
import json, pathlib, time
from ovos_bus_client import Message, MessageBusClient
conf = pathlib.Path("/home/ovos/.config/mycroft")
kept = json.loads((conf / "emkay-kept.json").read_text())
assert not kept["house"] and not kept["items"], kept
here = json.loads((conf / "emkay-here.json").read_text())
off = set(json.loads((conf / "mycroft.conf").read_text())["skills"]["blacklisted_skills"])
bus = MessageBusClient(); bus.run_in_thread(); bus.connected_event.wait(10)
want = {i for p in here.values() for i in p["ids"]} - off
for _ in range(24):
    r = bus.wait_for_response(Message("skillmanager.list"), "mycroft.skills.list", timeout=10)
    running = {k for k, v in (r.data if r else {}).items() if isinstance(v, dict) and v.get("active")}
    if want <= running: break
    time.sleep(5)
print(len(running), "skills run; missing:", sorted(want - running) or "none")
assert len(want) > 30 and want <= running
EOF

#!/usr/bin/env bash
# A house in the cloud, from the outside, without the internet: emkay_home and
# Caddy as they run there, and Pebble – Let's Encrypt's own small test server –
# in the place of Let's Encrypt. Does it get its certificate for a bare IP
# address, and who is let in?
#
#   IMAGE=emkay-home:ci tools/cloud_check.sh        (DOCKER=podman works too)
set -euo pipefail
cd "$(dirname "$0")/.."
D="${DOCKER:-docker}"; IMAGE="${IMAGE:-emkay-home:ci}"; KEY="the-key-of-the-house-0123456789"
W="$(mktemp -d)"; chmod 755 "$W"
# the first container holds the network they all share, with an address of its own
cleanup() { [ "${1:-0}" = 0 ] || for c in caddy house pebble; do echo "=== $c"; $D logs "cc-$c" 2>&1 | tail -40; done
            $D rm -f cc-caddy cc-house cc-pebble cc-net > /dev/null 2>&1 || true; rm -rf "$W"; }
trap 'cleanup $?' EXIT
$D rm -f cc-caddy cc-house cc-pebble cc-net > /dev/null 2>&1 || true

in_net="--network container:cc-net"
$D run -d --name cc-net --init --entrypoint sleep "$IMAGE" 600 > /dev/null
IP="$($D exec cc-net sh -c 'ip -4 -o addr show scope global' | awk '{ print $4; exit }' | cut -d/ -f1)"
[ -n "$IP" ] || { echo "no address"; exit 1; }
echo "• the house is at $IP"

# (the ports a real Let's Encrypt asks on, and the short profile only an IP address gets)
cat > "$W/pebble.json" <<'EOF'
{"pebble": {"listenAddress": "0.0.0.0:14000", "managementListenAddress": "0.0.0.0:15000",
  "certificate": "test/certs/localhost/cert.pem", "privateKey": "test/certs/localhost/key.pem",
  "httpPort": 80, "tlsPort": 443, "ocspResponderURL": "", "externalAccountBindingRequired": false,
  "profiles": {"default": {"description": "90 days", "validityPeriod": 7776000},
               "shortlived": {"description": "six days", "validityPeriod": 575999}}}}
EOF
chmod 644 "$W/pebble.json"
$D run -d --name cc-pebble $in_net -e PEBBLE_VA_NOSLEEP=1 -v "$W/pebble.json:/pebble.json:ro${Z:-}" \
  ghcr.io/letsencrypt/pebble:latest -config /pebble.json > /dev/null
$D cp cc-pebble:/test/certs/pebble.minica.pem "$W/minica.pem"; chmod 644 "$W/minica.pem"

$D run -d --name cc-house $in_net -e EMKAY_HOME_WHERE=cloud -e EMKAY_HOME_ADDRESS="$IP" \
  -e EMKAY_HOME_KEY_SHA256="$(printf %s "$KEY" | sha256sum | cut -d' ' -f1)" "$IMAGE" > /dev/null
up=0
for _ in $(seq 60); do $D exec cc-net python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8099/api/info')" 2> /dev/null && { up=1; break; }; sleep 1; done
[ "$up" = 1 ] || { echo "the house didn't start"; exit 1; }
$D run -d --name cc-caddy $in_net --cap-add NET_BIND_SERVICE -e EMKAY_HOME_WHERE=cloud -e EMKAY_HOME_CERTS=address \
  -e EMKAY_HOME_ADDRESS="$IP" -e EMKAY_HOME_SNI="default_sni $IP" -e EMKAY_HOME_ACME=https://localhost:14000/dir \
  -e SSL_CERT_FILE=/minica.pem -v "$W/minica.pem:/minica.pem:ro${Z:-}" \
  -v "$PWD/caddy/Caddyfile:/etc/caddy/Caddyfile:ro${Z:-}" docker.io/library/caddy:2 > /dev/null

$D cp tools/cloud_check.py cc-net:/tmp/cloud_check.py
$D exec cc-net python /tmp/cloud_check.py "$IP" "$KEY"

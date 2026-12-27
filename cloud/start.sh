#!/usr/bin/env bash
# Emkay Home on a new, empty rented server (cloud/README.md). Run once, as root,
# by cloud-init when the server is made:
#
#   #cloud-config
#   runcmd:
#     - curl -fsSL https://raw.githubusercontent.com/emkay-voice/emkay-home/main/cloud/start.sh | bash -s -- --key-sha256 <hash>
#
# It readies the machine – the firewall, some swap, updates by itself – and then
# runs the installer (install/home.sh --cloud), which gets all the options.
# For Debian and Ubuntu. What happens is in /var/log/emkay-home-cloud.log.
set -o pipefail
# all of it in a function, read whole before it runs: it comes through a pipe
main() {
  [ "$(id -u)" = 0 ] || { echo "run this as root" >&2; exit 1; }
  command -v apt-get > /dev/null || { echo "this is for Debian and Ubuntu; elsewhere: install/home.sh --cloud, and your own firewall" >&2; exit 1; }
  # the link with the key must not end up in a log, so the installer's own
  # words go to the screen only (its log is /tmp/emkay-home-install.log)
  local log=/var/log/emkay-home-cloud.log
  export DEBIAN_FRONTEND=noninteractive
  REF="${EMKAY_HOME_REF:-main}"

  # a new machine may be updating itself at this very moment
  { apt-get -o DPkg::Lock::Timeout=600 update \
    && apt-get -o DPkg::Lock::Timeout=600 install -y curl ufw unattended-upgrades; } >> "$log" 2>&1 \
    || { echo "could not install what is needed, see $log" >&2; exit 1; }

  # The house's containers use the machine's own network, so this holds for them
  # too: only its front (80 for the certificate, 443), the control panel's pages
  # (behind the house's sign-in) and ssh – on the port it really has. And the
  # ports Linux itself gives out, udp only: there an Emkay that thinks for
  # itself reaches the house (WebRTC, emkay_home/peers.py).
  local p
  for p in $(sshd -T 2>/dev/null | awk '$1 == "port" { print $2 }' | sort -u | grep . || echo 22); do ufw allow "$p/tcp"; done >> "$log" 2>&1
  local given; given="$(awk '{ print $1 ":" $2 }' /proc/sys/net/ipv4/ip_local_port_range)"
  for p in 80/tcp 443/tcp 443/udp 8500/tcp "$given/udp"; do ufw allow "$p"; done >> "$log" 2>&1
  ufw --force enable >> "$log" 2>&1 || { echo "no firewall, no house – see $log" >&2; exit 1; }

  # OpenVoiceOS and speech take 3–4 GB: some swap on a small server
  if [ "$(awk '/MemTotal/ { print int($2/1024) }' /proc/meminfo)" -lt 7000 ] && [ -z "$(swapon --noheadings 2>/dev/null)" ]; then
    { fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile \
      && echo '/swapfile none swap sw 0 0' >> /etc/fstab; } >> "$log" 2>&1 || rm -f /swapfile
  fi

  curl -fsSL --retry 5 "https://raw.githubusercontent.com/emkay-voice/emkay-home/$REF/install/home.sh" -o /root/emkay-home.sh \
    && bash /root/emkay-home.sh --cloud --ref "$REF" "$@" || exit 1
  rm -f /root/emkay-home.sh

  # Nobody logs in here, and it faces the internet: the newest house every night
  cat > /etc/systemd/system/emkay-home-nightly.service <<'EOF'
[Unit]
Description=The newest Emkay Home
Wants=network-online.target
After=network-online.target docker.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/emkay-home update
EOF
  cat > /etc/systemd/system/emkay-home-nightly.timer <<'EOF'
[Unit]
Description=The newest Emkay Home, once a night

[Timer]
OnCalendar=*-*-* 03:00
RandomizedDelaySec=2h
Persistent=true

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload && systemctl enable --now emkay-home-nightly.timer >> "$log" 2>&1
}
main "$@"

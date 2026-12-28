# emkay-home: hivemind-core and the house page, in one small image.
# OVOS itself runs from ovos-docker's own images (see compose/).
#
#   podman build -f image/Dockerfile -t emkay-home .
ARG PYTHON_IMAGE=docker.io/library/python:3.12-slim
FROM ${PYTHON_IMAGE}

LABEL org.opencontainers.image.title="Emkay Home" \
      org.opencontainers.image.description="The OpenVoiceOS for the house that Emkays are satellites of: hivemind-core and the pairing page" \
      org.opencontainers.image.source="https://github.com/emkay-voice/emkay-home" \
      org.opencontainers.image.url="https://emkay.ai" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.vendor="emkay-voice"

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore

# the same uid as ovos-docker's ovos user, so the shared OVOS config is writable
RUN groupadd --gid 1000 emkay && useradd --uid 1000 --gid 1000 -m emkay \
 && mkdir -p /data /requests /speech /home/emkay/.config/mycroft /ovos-config /ovos-share /ovos-data /ovos-state /emkay-site /home/emkay/.local/share/hivemind-core /home/emkay/.config/hivemind-core /home/emkay/.config/hivemind \
 && chown -R emkay:emkay /data /requests /speech /ovos-config /ovos-share /ovos-data /ovos-state /emkay-site /home/emkay

# ffmpeg: the house's music to a Snapcast server's groups (emkay_home/speakers.py)
# iproute2: the neighbour table with its states, for who is home (emkay_home/netscan.py)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg iproute2 && rm -rf /var/lib/apt/lists/*

COPY image/requirements.txt /tmp/requirements.txt
# a current pip first: the image's own pip backtracks too deep on the house's
# many packages (resolution-too-deep), a current one resolves them at once
RUN pip install -U pip && pip install -r /tmp/requirements.txt && rm /tmp/requirements.txt
# Piper's list of voices (voices.json), for the house's voice on the house
# page – the plugin itself runs in emkay_home_tts; only its list is read here
RUN pip install --no-deps --pre ovos-tts-plugin-piper

COPY pyproject.toml README.md LICENSE /src/
COPY emkay_home /src/emkay_home
# the house page is ovos-gui-web's settings shell: its library, a pinned release (emkay-home#92)
COPY tools/fetch_gui_web.py /src/tools/fetch_gui_web.py
# and xterm.js for Emkay Terminal's window (emkay-home#111)
COPY tools/fetch_xterm.py /src/tools/fetch_xterm.py
RUN python /src/tools/fetch_gui_web.py /src/emkay_home/web/gui-web \
 && python /src/tools/fetch_xterm.py /src/emkay_home/web/xterm \
 && pip install --no-deps /src && rm -rf /src

# the commit it is made from, for About Emkay Home (emkay_home/about.py)
ARG COMMIT=""
ENV EMKAY_HOME_COMMIT=${COMMIT}

USER emkay
WORKDIR /home/emkay
VOLUME ["/data", "/emkay-site", "/home/emkay/.local/share/hivemind-core", "/home/emkay/.config/hivemind-core", "/home/emkay/.config/hivemind"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8099/api/info', timeout=4)" || exit 1

ENTRYPOINT ["emkay-home"]

# emkay-home-panel: the stock OpenVoiceOS control panel (ovos-control-panel),
# for the OVOS in the house, as it is: Emkay's look, the house's guide and
# what the house leaves out come from its own system layer (panel/system.conf). It talks to
# OVOS over the message bus and edits the same config the ovos_core container
# uses (the shared ovos_config volume); installing skills and plugins it asks ovos-core to do
# (ovos.pip.install), so they land where they run.
#
# Caddy serves it at https://<house>:8500/, behind Emkay Home's own sign-in
# (forward_auth), with the panel's token added on the way (see
# emkay_home/panel.py) – one password for the whole house.
#
#   podman build -f panel/Dockerfile -t emkay-home-panel .
ARG PYTHON_IMAGE=docker.io/library/python:3.12-slim
FROM ${PYTHON_IMAGE}

LABEL org.opencontainers.image.title="Emkay Home – control panel" \
      org.opencontainers.image.description="The stock OpenVoiceOS control panel for the house's OVOS, as Emkay Home runs it" \
      org.opencontainers.image.source="https://github.com/emkay-voice/emkay-home" \
      org.opencontainers.image.url="https://emkay.ai" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.vendor="emkay-voice"

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore

# the same uid as ovos-docker's ovos user: the config volume is theirs
RUN groupadd --gid 1000 ovos && useradd --uid 1000 --gid 1000 -m ovos \
 && mkdir -p /home/ovos/.config/mycroft /home/ovos/.config/ovos_persona /home/ovos/.local/share/mycroft \
 && chown -R ovos:ovos /home/ovos

# the alpha channel, as the panel and Emkay follow it
ARG OVOS_RELEASES_REF=main
# opentelemetry-api 1.46.0 (2026-12-04) breaks fastapi 0.165's telemetry
# (get_logger() takes 1 positional argument): every page answered 500. Held
# below it until fastapi follows
# 0.0.1a118: a package's other pages ("pages": the house's own pages, #91)
# and a button whose answer is an address to open ("open")
RUN pip install --pre "ovos-control-panel>=0.0.1a118" "opentelemetry-api<1.46" \
      -c "https://raw.githubusercontent.com/OpenVoiceOS/ovos-releases/${OVOS_RELEASES_REF}/constraints-alpha.txt"

# Emkay Home as a distribution of the panel: its system layer of
# mycroft.conf (its name, the house's icon and Emkay's colours, a dark
# theme; the services the house leaves to the Emkays – speech, media,
# listening, a screen, hardware – and no companion plugins for a container;
# the Emkay store under "Show"; Emkay may show it in a frame; the house's
# setup guide). Only the panel reads it (MYCROFT_SYSTEM_CONFIG); what is chosen on
# the panel's own Control panel page goes in the user layer and wins.
# emkay_home itself, for its page (the Emkays in the house): only its
# controlpanel.json is read here; the page talks to emkay_home over the bus
COPY pyproject.toml README.md LICENSE /src/
COPY emkay_home /src/emkay_home
RUN pip install --no-deps /src && rm -rf /src
# the home (emkay_home/home.py), for its page "Home": only its controlpanel.json
# is read here; the page talks to the home over the bus
RUN pip install --no-deps --pre "ovos-PHAL-plugin-home>=0.2.10"
# lending the home to Emkays that think for themselves (emkay_home/peers.py),
# for its page "Shared between devices": the house, its code, who may do what
RUN pip install --no-deps --pre "ovos-PHAL-plugin-peers>=0.3.5"
# the family's calendars (emkay_home/calendars.py), for its page "Calendar": only
# its controlpanel.json is read here; the page talks to the manager over the bus.
# ics too, so the page knows calendar addresses can be added
RUN pip install --no-deps --pre "ovos-PHAL-plugin-calendar>=0.1.3" "ovos-calendar-plugin-ics>=0.1.0a1"
# the house's network (emkay_home/netscan.py), for its page "On the network": only
# its controlpanel.json is read here; the page talks to the plugin over the bus
RUN pip install --no-deps --pre "ovos-PHAL-plugin-network-scanner>=0.1.2"
# the skills in the house's OVOS that bring a page of their own (profile/skills.list):
# the house's buttons, "Home buttons" (which pages, which meters), and "About Emkay".
# Only their controlpanel.json is read here; what a page saves goes to the skill's
# settings in the shared configuration, and the skill in ovos_core follows it
RUN pip install --no-deps --pre "ovos-skill-home-panel>=0.1.0a4" "ovos-skill-about-emkay>=0.1.2"
# the house's speakers (emkay_home/speakers.py), for its page "Speakers": only
# its controlpanel.json is read here; the page talks to the manager over the bus
RUN pip install --no-deps --pre "ovos-PHAL-plugin-media-output>=0.1.3"
# the house's personas (the house's assistant, emkay_home/assistant.py): ovos-persona
# runs in ovos_core, but the panel's Personas page is shown, can check a persona
# and lists its solvers only where ovos-persona and the solver plugins are
# installed – here too, so the panel shows the same personas the house has
RUN pip install --pre ovos-persona ovos-openai-plugin \
      -c "https://raw.githubusercontent.com/OpenVoiceOS/ovos-releases/${OVOS_RELEASES_REF}/constraints-alpha.txt"
COPY panel/system.conf /opt/emkay/system.conf
COPY panel/emkay-home-logo.svg /opt/emkay/emkay-home-logo.svg
ENV MYCROFT_SYSTEM_CONFIG=/opt/emkay/system.conf

USER ovos
WORKDIR /home/ovos

# on localhost only: Caddy is the way in
ENV OVOS_WEBUI_HOST=127.0.0.1 OVOS_WEBUI_PORT=8599
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8599/healthz', timeout=4)" || exit 1

ENTRYPOINT ["ovos-control-panel"]

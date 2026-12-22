# emkay-home-core: the house's OpenVoiceOS with its skills in it – ovos-docker's
# ovos-core image, and what emkay_home/profile/skills.list names installed as
# ovos-docker's own entrypoint would do it (the same uv, the same channel).
#
# So a new house, and each new container after an update, starts with its skills
# there: nothing to fetch, and no internet needed. The list is kept in the image
# too; emkay_home/kept.py holds the house's own list up against it, and installs
# only what isn't in the image.
#
#   podman build -f core/Dockerfile -t emkay-home-core .
ARG OVOS_IMAGE=docker.io/smartgic/ovos-core:alpha
FROM ${OVOS_IMAGE}

LABEL org.opencontainers.image.title="Emkay Home – OpenVoiceOS" \
      org.opencontainers.image.description="ovos-docker's ovos-core with the skills of the house" \
      org.opencontainers.image.source="https://github.com/emkay-voice/emkay-home" \
      org.opencontainers.image.url="https://emkay.ai" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.vendor="emkay-voice"

USER ovos
COPY --chown=ovos:ovos emkay_home/profile/skills.list /home/ovos/.venv/emkay-image.list
RUN uv pip install --no-cache --compile-bytecode -r /home/ovos/.venv/emkay-image.list \
      -c "https://raw.githubusercontent.com/OpenVoiceOS/ovos-releases/${OVOS_RELEASES_REF:-main}/constraints-${OVOS_CHANNEL:-alpha}.txt"

# syntax=docker/dockerfile:1.7
# station is a named build context containing the verified native station bundle.
FROM ubuntu:26.04 AS connector
ENV DEBIAN_FRONTEND=noninteractive CMAKE_POLICY_VERSION_MINIMUM=3.5
RUN --mount=type=bind,from=station,target=/bundle \
    set -eux; cd /bundle; sha256sum -c SHA256SUMS; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates git build-essential cmake pkg-config dpkg-dev debhelper librtlsdr-dev libsoapysdr-dev \
        /bundle/packages/libcsdr0_*.deb /bundle/packages/libcsdr-dev_*.deb; \
    git clone https://github.com/luarvique/owrx_connector.git /tmp/connector; \
    git -C /tmp/connector checkout --detach 5b014234cf0f1f49b01ec85f8b29d04c471d28ac; \
    cd /tmp/connector; dpkg-buildpackage -b -us -uc; \
    mkdir /out; cp /tmp/*.deb /out/

FROM connector AS dtmb
WORKDIR /tmp/tv
COPY ci/dtmb /tmp/tv/scripts
RUN --mount=type=bind,from=station,target=/bundle \
    if ls /bundle/packages/openwebrx-dtmb_*.deb >/dev/null 2>&1; then \
        cp /bundle/packages/openwebrx-dtmb_*.deb openwebrx-dtmb.deb; \
    else apt-get update && apt-get install -y nasm libx264-dev patch && bash scripts/package.sh; fi

FROM ubuntu:26.04
ARG OWRX_VARIANT=full-local
ARG OWRX_REVISION=unknown
LABEL org.opencontainers.image.title="OpenWebRX-Advanced" \
      org.opencontainers.image.source="https://github.com/Iu-yang1/OpenWebRX-Advanced" \
      org.opencontainers.image.revision=${OWRX_REVISION} \
      io.openwebrx.variant=${OWRX_VARIANT}
ENV HOME=/tmp
COPY docker/advanced/install-bundle.sh /usr/local/bin/owrx-install-bundle
RUN --mount=type=bind,from=station,target=/bundle \
    --mount=type=bind,from=connector,source=/out,target=/connector-debs \
    bash /usr/local/bin/owrx-install-bundle "$OWRX_VARIANT"
RUN --mount=type=bind,from=dtmb,source=/tmp/tv,target=/tv \
    apt-get update && apt-get install -y --no-install-recommends /tv/openwebrx-dtmb.deb && \
    /usr/lib/openwebrx/dtmb/ffmpeg -hide_banner -decoders | grep libdra && openwebrx-dtmb 10000000 8 4 </dev/null && rm -rf /var/lib/apt/lists/*
COPY docker/advanced/collect-licenses.py /usr/local/bin/owrx-collect-licenses
COPY docker/advanced/THIRD-PARTY.md /usr/share/openwebrx-advanced/THIRD-PARTY.md
COPY ci/native-decoders/sources.json /usr/share/openwebrx-advanced/source-lock.json
RUN python3 /usr/local/bin/owrx-collect-licenses
COPY docker/advanced/entrypoint.sh /usr/local/bin/owrx-entrypoint
RUN chmod 755 /usr/local/bin/owrx-entrypoint
USER openwebrx
WORKDIR /tmp
EXPOSE 8073
VOLUME ["/var/lib/openwebrx"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD curl -fsS http://127.0.0.1:8073/ -o /dev/null || exit 1
ENTRYPOINT ["/usr/bin/tini","-g","--","/usr/local/bin/owrx-entrypoint"]
CMD ["openwebrx"]

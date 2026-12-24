FROM debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl clang lld libc6-dev && rm -rf /var/lib/apt/lists/*
ARG BLOOD_VERSION=0.0.19
ARG SHA256_X86_64=1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8
ARG SHA256_ARM64=248d179c4d42c238a05ab8508b5de2c9ee32782290532274e8056393e46d1e90
RUN if [ "$(uname -m)" = aarch64 ]; then A=arm64 S=$SHA256_ARM64; else A=x86_64 S=$SHA256_X86_64; fi; F="blood-$BLOOD_VERSION-linux-$A.tar.gz" \
    && curl -fsSLO "https://github.com/anomalyco/blood/releases/download/v$BLOOD_VERSION/$F" \
    && echo "$S  $F" | sha256sum -c - \
    && mkdir /opt/blood && tar -xzf "$F" -C /opt/blood && rm "$F"
ENV PATH=/opt/blood:$PATH
WORKDIR /src
COPY *.blood ./
RUN blood build gateway.main --lto=full -o /gateway

FROM debian:trixie-slim
COPY --from=build /gateway /gateway
USER 65532
ENTRYPOINT ["/gateway"]

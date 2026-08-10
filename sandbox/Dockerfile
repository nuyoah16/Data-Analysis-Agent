FROM debian:bookworm-slim

ARG DEBIAN_MIRROR=http://deb.debian.org

USER root

RUN sed -i "s|http://deb.debian.org|${DEBIAN_MIRROR}|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        coreutils \
        curl \
        default-mysql-client \
        git \
        jq \
        postgresql-client \
        python3 \
        ripgrep \
        sqlite3 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 sandbox

USER sandbox
WORKDIR /workspace

FROM debian:bookworm-slim

USER root

RUN apt-get update \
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

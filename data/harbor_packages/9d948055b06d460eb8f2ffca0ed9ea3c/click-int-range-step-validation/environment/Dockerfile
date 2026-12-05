FROM python:3.12.8-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && \
    apt-get install -y --no-install-recommends git ca-certificates && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pytest==8.3.4 flit_core==3.11.0

RUN useradd -m -s /bin/bash orbit && \
    mkdir -p /workspace /logs/verifier && \
    chown -R orbit:orbit /workspace /logs

WORKDIR /workspace

ADD --chown=orbit:orbit baseline.tar.gz /workspace/
ENV PYTHONPATH=/workspace/src

USER orbit

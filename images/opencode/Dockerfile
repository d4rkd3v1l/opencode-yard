ARG OPENCODE_VERSION
ARG OPENCODE_DIGEST
FROM ghcr.io/anomalyco/opencode:${OPENCODE_VERSION}@${OPENCODE_DIGEST}
RUN apk add --no-cache \
    git curl \
    python3 py3-pip uv \
    nodejs npm \
    jq ripgrep fd openssl bash \
    socat
ENV PATH="/root/.local/bin:$PATH"

ARG OPENCODE_VERSION
ARG OPENCODE_DIGEST
FROM ghcr.io/anomalyco/opencode:${OPENCODE_VERSION}@${OPENCODE_DIGEST}
ARG NESTED_CONTAINERS=0
RUN apk add --no-cache \
    git curl \
    python3 py3-pip uv \
    nodejs npm \
    jq ripgrep fd openssl bash \
    socat
# Opt-in nested rootless Podman. The subuid ranges fit inside ocy's keep-id
# namespace and avoid uid/gid 1000, which maps the host user.
RUN if [ "$NESTED_CONTAINERS" = "1" ]; then \
        apk add --no-cache podman crun passt && \
        printf '%s\n' 'agent:x:1000:1000:agent:/root:/bin/sh' >> /etc/passwd && \
        printf '%s\n' 'agent:x:1000:' >> /etc/group && \
        printf '%s\n' 'agent:1:999' 'agent:1001:64535' > /etc/subuid && \
        cp /etc/subuid /etc/subgid && \
        mkdir -p /etc/containers && \
        printf '%s\n' '[storage]' 'driver = "vfs"' 'graphroot = "/tmp/containers/storage"' > /etc/containers/storage.conf && \
        printf '%s\n' '[engine]' 'events_logger = "file"' \
            'events_logfile_path = "/root/.local/share/containers/events.log"' \
            'cgroup_manager = "cgroupfs"' '' \
            '[containers]' 'cgroups = "disabled"' 'netns = "host"' > /etc/containers/containers.conf; \
    fi
ENV PATH="/root/.local/bin:$PATH"

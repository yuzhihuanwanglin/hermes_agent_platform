# Runtime image with the version-control CLI the diff endpoint needs.
#
# OpenCode 1.19.6 computes `GET /session/{id}/diff` from git snapshots it keeps under
# /root/.local/share/opencode/repos. The upstream Alpine image ships no `git`, so every diff comes
# back as an empty list even when the model really wrote a file. This layer installs that one binary;
# nothing else changes and no model key lives here.
#
#     docker build -f deploy/opencode-git.Dockerfile -t hermes-opencode:1.19.6-git .
#
# Point the stack at it with deploy/docker-compose.opencode-git.example.yml.
ARG OPENCODE_BASE_IMAGE=ghcr.io/anomalyco/opencode:1.19.6
FROM ${OPENCODE_BASE_IMAGE}

RUN apk add --no-cache git

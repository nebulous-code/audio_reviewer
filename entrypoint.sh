#!/bin/sh
# Create a user matching PUID/PGID so files written to the mount are owned
# by the host user, then drop privileges and run the server.
set -e

PUID="${PUID:-1000}"
PGID="${PGID:-1000}"

if ! getent group app >/dev/null 2>&1; then
    addgroup --gid "$PGID" app 2>/dev/null || true
fi
if ! getent passwd app >/dev/null 2>&1; then
    adduser --uid "$PUID" --gid "$PGID" --disabled-password --gecos "" app 2>/dev/null || true
fi

exec gosu "$PUID:$PGID" "$@"

#!/bin/sh
# Host-only Tart network, pinned guest and dedicated login key.
set -eu
[ "$#" -eq 1 ] || exit 2
port=22
if [ "${LIVEARENA_GUEST_IP:-}" = 127.0.0.1 ]; then port=22022; fi
exec /usr/bin/ssh -p "$port" -F /dev/null -T -o BatchMode=yes -o IdentitiesOnly=yes \
  -i "$HOME/.ssh/livearena-guest" -o ForwardAgent=no -o ClearAllForwardings=yes \
  -o ConnectTimeout=8 -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile="$HOME/.ssh/livearena-known-hosts" -o HostKeyAlias=192.168.128.2 "admin@${LIVEARENA_GUEST_IP:-192.168.128.2}" "$1"

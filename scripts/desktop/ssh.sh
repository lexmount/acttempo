#!/bin/sh
# Host-only Tart network, pinned guest and dedicated login key.
set -eu
[ "$#" -eq 1 ] || exit 2
port=22
if [ "${ACTTEMPO_GUEST_IP:-}" = 127.0.0.1 ]; then port=22022; fi
exec /usr/bin/ssh -p "$port" -F /dev/null -T -o BatchMode=yes -o IdentitiesOnly=yes \
  -i "$HOME/.ssh/acttempo-guest" -o ForwardAgent=no -o ClearAllForwardings=yes \
  -o ConnectTimeout=8 -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile="$HOME/.ssh/acttempo-known-hosts" -o HostKeyAlias=192.168.128.2 "admin@${ACTTEMPO_GUEST_IP:-192.168.128.2}" "$1"

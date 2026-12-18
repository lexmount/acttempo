#!/bin/sh
# Host-only Tart network, pinned guest and dedicated login key.
set -eu
[ "$#" -eq 1 ] || exit 2
exec /usr/bin/ssh -F /dev/null -T -o BatchMode=yes -o IdentitiesOnly=yes \
  -i "$HOME/.ssh/ostone-guest" -o ForwardAgent=no -o ClearAllForwardings=yes \
  -o ConnectTimeout=8 -o StrictHostKeyChecking=yes \
  -o UserKnownHostsFile="$HOME/.ssh/ostone-known-hosts" -o HostKeyAlias=192.168.128.2 "admin@${OSTONE_GUEST_IP:-192.168.128.2}" "$1"

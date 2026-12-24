#!/bin/bash
# Provision pinned upstream checkouts and fixtures on the selected machine.
set -euo pipefail
umask 077
base=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-}" in
  mac|ubuntu) mode=$1 ;;
  --help) echo 'Usage: bash scripts/setup-osworld.sh mac|ubuntu'; exit 0 ;;
  *) exit 2 ;;
esac
root="$HOME/acttempo/osworld-v21"
mkdir -p "$root"
cd "$root"
checkout() {
  if [[ ! -d "$1/.git" ]]; then
    git clone --no-checkout "https://github.com/$2.git" "$1"
    git -C "$1" checkout --detach "$3"
  fi
  [[ $(git -C "$1" rev-parse HEAD) == "$3" && -z $(git -C "$1" status --porcelain -uno --ignore-submodules=all) ]] ||
    { echo "Check pinned checkout $1" >&2; exit 1; }
}
checkout v21 xlang-ai/OSWorld-V2 3d778a3c9a34a079316f70df023b166700445792
checkout v21-web Task-Web/OSWorld-web 60c89fe6a8ed934668619d8d26132848239eb8ee
git -C v21-web submodule update --init --recursive --jobs 4
if [[ "$mode" == mac ]];then
  exec sh "$base/scripts/setup-standalone.sh"
fi
test -r /dev/kvm
export DOCKER_CONTEXT=rootless
docker info >/dev/null
DOCKER_CONTEXT=default docker info >/dev/null
(cd v21 && uv sync --frozen --python 3.12)
image=osworld-v2-ubuntu-x86.qcow2
if [[ ! -e "$image" ]]; then
  hf download xlangai/v2-image "$image.zip" --repo-type dataset --revision 6e16459a2feb5a8f1ed65babcfe7a2a6205d049d --local-dir .
  echo "14b08aa7ba6c023ecb91d46de8df5de32af4d1d6bd75ea925519caf9677fc8b3  $image.zip" | sha256sum -c -
  unzip "$image.zip" "$image"
fi
HOST_SUFFIX=127.0.0.1.nip.io CADDY_SCHEME=http:// docker compose -p acttempo21 -f v21-web/docker-compose.yml build
python3 "$base/scripts/osworld-web.py" .
docker compose -p acttempo21 -f web-local.json up -d
python3 "$base/scripts/osworld-web.py" . --check
bash "$base/scripts/osworld-gitlab.sh"
DOCKER_CONTEXT=default PATH="$PWD/v21/.venv/bin:$PATH" bash "$base/scripts/osworld-smoke.sh" . 32768 "$PWD/Caddyfile"

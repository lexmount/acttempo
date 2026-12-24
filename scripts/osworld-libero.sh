#!/bin/bash
# Make the pinned clones for 033 and 064 available to both guests, even without outbound Git.
set -euo pipefail
umask 077
root=${1:?private cache directory}
host=${2:?SSH destination}
mkdir -p "$root"
cd "$root"

if [[ ! -d LIBERO.git ]]; then
  git init -q --bare --initial-branch=main LIBERO.git
fi
bundle() {
  local owner=$1 commit=$2 branch=$3 file=$4
  if ! git -C LIBERO.git cat-file -e "$commit^{commit}" 2>/dev/null; then
    git -C LIBERO.git -c http.version=HTTP/1.1 fetch --no-tags "https://github.com/$owner/LIBERO.git" "$commit"
  fi
  git -C LIBERO.git update-ref "refs/heads/$branch" "$commit"
  if [[ ! -s "$file" ]]; then
    git -C LIBERO.git bundle create "../$file.tmp" "refs/heads/$branch"
    mv "$file.tmp" "$file"
  fi
  [[ "$(git bundle list-heads "$file")" == "$commit refs/heads/$branch" ]]
  rsync -rt --checksum "$file" "$host:acttempo/osworld-v21/"
}
bundle Lifelong-Robot-Learning 8f1084e3132a39270c3a13ebe37270a43ece2a01 osworld LIBERO.bundle
bundle ThisisXXZ 36cca4b242a957079753977935fccddd3cc185e0 task033 LIBERO033.bundle

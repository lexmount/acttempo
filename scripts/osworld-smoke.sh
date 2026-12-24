#!/usr/bin/env bash
# Check the pinned OSWorld 2.1 guest before starting any product trials.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${1:?pass the directory containing the extracted OSWorld disk}"
image=osworld-v2-ubuntu-x86.qcow2
test -f "$image" && test ! -L "$image"
echo "28b617987f3edf14edd835069cdde6a6e4708be8e4ae4eb957200d5da335186a  $image" | sha256sum -c -
runtime=happysixd/osworld-docker@sha256:0e6497a9295647cf05bf2b2af522fdd79bdeba2737595259cab310a3bcf6baa9
cid=$(docker run --rm -d --device /dev/kvm --cap-add NET_ADMIN --cpus=4 --memory=6g \
  -e DISK_SIZE=32G -e RAM_SIZE=4G -e CPU_CORES=4 \
  --mount "type=bind,source=$PWD/$image,target=/System.qcow2,readonly" \
  -p 127.0.0.1::5000 "$runtime")
trap 'docker rm -fv "$cid" >/dev/null' EXIT
port=$(docker port "$cid" 5000/tcp)
[[ "$port" == 127.0.0.1:* ]]
for attempt in {1..90}; do
  [[ $(docker inspect -f '{{.State.Running}}' "$cid") == true ]] || break
  if curl --noproxy '*' -fs --max-time 4 "http://$port/screenshot" | python3 -c '
import io,sys
from PIL import Image
data=sys.stdin.buffer.read()
if not data:
    sys.exit(1)
with Image.open(io.BytesIO(data)) as im:
    im.load()
    if im.format not in {"PNG","JPEG"} or im.size != (1920, 1080):
        sys.exit(1)
    print("Guest screenshot:", *im.size)
'; then
    python3 - "$here/osworld-guest.py" "$port" "${3:-$PWD/Caddyfile}" <<'PYTHON'
import hashlib, json, runpy, sys, urllib.request
guest = runpy.run_path(sys.argv[1])
def execute(code):
    request = urllib.request.Request("http://" + sys.argv[2] + "/execute",
        data=json.dumps({"command": ["python","-c",code], "shell": False}).encode(),
        headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(request, timeout=25) as response:
        result = json.load(response)
        if result["returncode"] != 0:
            sys.exit("Guest command failed")
        return result["output"].strip()
execute(guest["GUEST_SPACE"])
print("Guest storage ready")
import pathlib,re
routes=pathlib.Path(sys.argv[3])
if routes.is_file():
    with guest["loopback_sites"](re.findall(r"http://([a-z0-9.-]+)", routes.read_text())) as names:
        execute(guest["guest_hosts"](names))
        print("Guest loopback routes verified",len(names))
text = "<!doctype html>\n" + "abc中文" * 18000
guest["send_action"]("text " + text, execute)
digest = execute("import hashlib,subprocess;print(hashlib.sha256(subprocess.check_output(['xclip','-selection','clipboard','-o'])).hexdigest())")
if digest != hashlib.sha256(text.encode()).hexdigest():
    sys.exit("Guest clipboard corruption")
print("Long clipboard transfer verified")
# Check what an actual X11 entry received, not the runner's command string.
for commands in (["write a<b>c"], ["key a", "key <", "key b", "key >", "key c"]):
    lines = ["import subprocess, time, pyautogui as g",
             "p = subprocess.Popen(['zenity','--entry'], stdout=subprocess.PIPE)",
             "time.sleep(2)"]
    lines.extend(guest["action"](cmd) for cmd in commands)
    lines.extend(["g.press('enter')", "print(p.communicate(timeout=5)[0].decode().strip())"])
    if execute("\n".join(lines)) != "a<b>c":
        sys.exit("Guest keyboard input mismatch")
print("X11 text and individual keys verified")
PYTHON
    if [[ -n "${2:-}" ]]; then
      python3 "$here/osworld-web-probe.py" "$cid" "$port" "$2" "${3:?pass absolute Caddyfile path}"
      python3 "$here/osworld-isolation.py" "$2"
    fi
    exit 0
  fi
  sleep 3
done
docker logs --tail 16 "$cid" >&2
exit 1

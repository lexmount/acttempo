"""Run one pinned OSWorld guest. Forward official evaluator calls to the local controller."""

import base64
import contextlib
import hashlib
import importlib
import io
import json
import os
import queue
import re
import select
import selectors
import signal
import socket
import socketserver
import string
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

root = Path.cwd()


def model_request(**data):
    reply({"model_request": data})
    response = json.loads(sys.stdin.readline())
    if not isinstance(response, str) or not response.strip():
        raise ValueError("Invalid model response")
    return response


def forward_text(
    prompt,
    image_paths=None,
    options=None,
    *,
    system=None,
    default_model="gpt-4o",
    default_max_tokens=512,
):
    images = []
    if isinstance(image_paths, (str, Path)):
        image_paths = [image_paths]
    for path in image_paths or []:
        path = Path(path)
        images.append((path.suffix, base64.b64encode(path.read_bytes()).decode()))
    return model_request(
        kind="text",
        prompt=prompt,
        images=images,
        options=options,
        system=system,
        default_model=default_model,
        default_max_tokens=default_max_tokens,
    )


def forward_chat(messages, options=None):
    return model_request(kind="chat", messages=messages, options=options)


def call(*args):
    return subprocess.check_output(args, text=True).strip()


# Sent to the disposable KVM guest only. The source qcow2 is mounted read-only.
GUEST_SPACE = r'''
import pathlib, shutil, subprocess
if shutil.disk_usage("/").free < 5 * 2**30:
    root = subprocess.check_output(["findmnt","-n","-o","SOURCE,FSTYPE","/"], text=True).split()
    sectors = int(pathlib.Path("/sys/block/sda/size").read_text())
    start = int(pathlib.Path("/sys/block/sda/sda3/start").read_text())
    if root != ["/dev/sda3","ext4"] or sectors != 104857600 or start != 1054720:
        raise RuntimeError("Unexpected OSWorld guest disk layout")
    subprocess.run(["sudo","-S","bash","-ec", """
        /usr/sbin/sfdisk --relocate gpt-bak-std /dev/sda
        echo ', +' | /usr/sbin/sfdisk --no-reread --no-tell-kernel -N 3 /dev/sda
        /usr/bin/partx --update --nr 3 /dev/sda
        /usr/sbin/resize2fs /dev/sda3
    """],input="osworld-public-evaluation"+chr(10),text=True,check=True)
    if shutil.disk_usage("/").free < 5 * 2**30:
        raise RuntimeError("Insufficient space for OSWorld setup")
'''


# Nested Docker would claim 172.17.0.1, the outer guest control gateway.
GUEST_DOCKER = r"""
import subprocess, pathlib, json
config = pathlib.Path("/etc/docker/daemon.json")
if config.exists():
    raise RuntimeError("Unexpected Docker configuration in the OSWorld guest")
subprocess.run(["sudo", "-S", "mkdir", "-p", "/etc/docker"], input="osworld-public-evaluation\n", text=True, check=True)
subprocess.run(["sudo", "-n", "tee", str(config)], input=json.dumps({
    "bip":"10.233.0.1/24",
    "default-address-pools":[{"base":"10.234.0.0/16","size":24}]
}), text=True, check=True, stdout=subprocess.DEVNULL)
"""


@contextlib.contextmanager
def reserve_sites(directory, source, sites):
    """Acquire shared web backends in a stable order for setup through grading."""
    import fcntl

    with contextlib.ExitStack() as resources:
        for name in shared_sites(source, sites):
            handle = resources.enter_context((directory / f".site-{name}.lock").open("a"))
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def shared_sites(source, sites):
    text = re.sub("[^a-z0-9]", "", source.lower())
    names = {site.removesuffix(".127.0.0.1.nip.io").split(".")[-1] for site in sites}
    return sorted(name for name in names if re.sub("[^a-z0-9]", "", name.lower()) in text)


def prepare_offline(task_id, source, sites):
    # Reviewed against the pinned task hashes. Only local applications,
    # no web session, simulator, clock-dependent fixture or external account.
    if task_id not in {"047", "059", "061", "093", "105", "106", "107", "108"}:
        return False
    return not shared_sites(source, sites)


@contextlib.contextmanager
def loopback_sites(sites):
    """Resolve only this worker's registered test names, preserving HTTP Host."""
    names = set(sites) | {"gitlab.127.0.0.1.nip.io", "pages.127.0.0.1.nip.io"}
    if not all(re.fullmatch(r"[a-z0-9.-]+\.127\.0\.0\.1\.nip\.io", h) for h in names):
        raise ValueError("Expected local fixture names")
    original = socket.getaddrinfo

    def resolve(host, *args, **kwargs):
        return original("127.0.0.1" if host in names else host, *args, **kwargs)

    socket.getaddrinfo = resolve
    try:
        yield sorted(names)
    finally:
        socket.getaddrinfo = original


def guest_hosts(names):
    # Only the ephemeral VM needs a hosts file entry for Chrome.
    lines = "".join("127.0.0.1 " + name + chr(10) for name in names)
    return f"""import subprocess,socket
subprocess.run(["sudo","-S","python3","-c","import sys;open('/etc/hosts','a').write(chr(10)+sys.argv[1])",{lines!r}],input="osworld-public-evaluation"+chr(10),text=True,stdout=subprocess.DEVNULL,check=True)
assert all(socket.gethostbyname(name)=="127.0.0.1" for name in {names!r})
"""


def install_flatpak(execute, command, *args, **kwargs):
    """Keep the same VM and downloaded runtimes across a dropped connection."""
    deadline = time.monotonic() + 4200
    for attempt in range(3):
        remaining = int(deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError("Flatpak setup exceeded 70 minutes")
        kwargs.update(timeout=remaining, check=True)
        try:
            return execute(command, *args, **kwargs)
        except Exception as exc:
            # OSWorld wraps command failures in a plain Exception.
            if attempt == 2 or not any(
                reason in str(exc) for reason in ("Connection reset by peer", "Connection timed out")
            ):
                raise
            time.sleep(2)


def serve(cid, port, web_port, caddy, task_id, cache):
    bridge = json.loads(subprocess.check_output(["docker", "inspect", cid]))[0]["NetworkSettings"]
    guest = bridge["Networks"]["bridge"]
    sites = re.findall(r"http://([a-z0-9.-]+)", Path(caddy).read_text())
    if not sites or not all(h.endswith(".127.0.0.1.nip.io") for h in sites):
        raise ValueError("Expected loopback test sites")

    class Forward(socketserver.BaseRequestHandler):
        def handle(self):
            if self.client_address[0] != guest["IPAddress"]:
                return
            with socket.create_connection(("127.0.0.1", self.server.target_port), 10) as upstream:
                with selectors.DefaultSelector() as poll:
                    poll.register(self.request, selectors.EVENT_READ, upstream)
                    poll.register(upstream, selectors.EVENT_READ, self.request)
                    while events := poll.select(15):
                        for key, _ in events:
                            data = key.fileobj.recv(65536)
                            if not data:
                                return
                            key.data.sendall(data)

    with contextlib.ExitStack() as stack:

        def relay(target_port):
            server = stack.enter_context(
                socketserver.ThreadingTCPServer((guest["Gateway"], 0), Forward)
            )
            server.target_port = int(target_port)
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            return server.server_address[1]

        upstream = relay(web_port)

        def execute(source):
            import requests

            response = requests.post(
                "http://" + port + "/execute",
                json={"command": ["python", "-c", source], "shell": False},
                timeout=90,
            )
            response.raise_for_status()
            result = response.json()
            if result.get("returncode") != 0:
                raise RuntimeError(str(result)[:450])
            return result["output"]

        import requests

        for _ in range(150):
            if call("docker", "inspect", "-f", "{{.State.Running}}", cid) != "true":
                raise RuntimeError(call("docker", "logs", "--tail", "5", cid))
            try:
                if requests.get("http://" + port + "/screenshot", timeout=3).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(1)
        else:
            raise TimeoutError("Guest not ready")
        source = Path(f"evaluation_examples/task_class/task_{task_id}.py").read_text()
        standby = os.environ.get("OSWORLD_STANDBY") == "1"
        early = standby and prepare_offline(task_id, source, sites)
        if standby and not early and sys.stdin.readline() != "begin\n":
            return
        stack.enter_context(reserve_sites(root, source, sites))
        execute(GUEST_SPACE)
        names = stack.enter_context(loopback_sites(sites))
        execute(guest_hosts(names))
        if task_id == "082":
            execute(GUEST_DOCKER)
        execute(f"""import subprocess,socket,time
p=subprocess.Popen(['socat','TCP-LISTEN:{web_port},bind=127.0.0.1,reuseaddr,fork','TCP:{guest["Gateway"]}:{upstream}'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
time.sleep(.4)
assert p.poll() is None
import requests
r=requests.get('http://travelhubpro.127.0.0.1.nip.io:{web_port}/',timeout=6)
assert r.status_code==200,r.status_code
""")
        if task_id in {"026", "041"}:
            for local in (38921, 38922):
                dest = relay(local)
                execute(f"""import subprocess,time
p=subprocess.Popen(['socat','TCP-LISTEN:{local},bind=127.0.0.1,reuseaddr,fork','TCP:{guest["Gateway"]}:{dest}'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
time.sleep(.4)
assert p.poll() is None""")
            url = "http://gitlab.127.0.0.1.nip.io:38921"
            execute(f"import requests;assert requests.get('{url}/users/sign_in',timeout=8).ok")
            os.environ["GITLAB_URL"] = url
            os.environ["GITLAB_PRIVATE_TOKEN"] = (root / "gitlab/token").read_text().strip()
        from desktop_env.desktop_env import DesktopEnv, PythonController, SetupController
        from PIL import Image

        env = DesktopEnv.__new__(DesktopEnv)
        env.vm_ip = "127.0.0.1"
        env.server_port = int(port.split(":")[1])
        env.chromium_port = int(call("docker", "port", cid, "9222/tcp").split(":")[1])
        env.vlc_port = int(call("docker", "port", cid, "8080/tcp").split(":")[1])
        env.client_password = "osworld-public-evaluation"
        env.enable_proxy = env.force_disable_vnc = env.force_disable_recording = False
        env.cache_dir_base = env.local_output_dir = cache
        env.os_type = "Ubuntu"
        env.action_history = []
        env.controller = PythonController(env.vm_ip, env.server_port)
        env.setup_controller = SetupController(
            env.vm_ip, env.server_port, env.chromium_port, env.vlc_port, cache, env.client_password
        )
        if os.getenv("OSWORLD_LOCAL_JUDGE") == "1":
            from desktop_env.evaluators import model_client

            model_client.generate_text = forward_text
            model_client.generate_chat = forward_chat
        module = importlib.import_module("evaluation_examples.task_class.task_" + task_id)
        if task_id == "082":
            # Only host requests need the mapped port. Chrome uses guest localhost:3000.
            endpoint = call("docker", "port", cid, "3000/tcp")
            if not re.fullmatch(r"127\.0\.0\.1:[0-9]+", endpoint):
                raise RuntimeError("Missing private simulator port")
            module._host_aws_base_url = lambda host: f"http://{endpoint}"
        task = getattr(module, "Task" + task_id)()
        assert task.id == task_id
        env._set_task_info(task)
        env.setup_controller.reset_cache_dir(env.cache_dir)
        env._apply_task_runtime_overrides(task)
        if task_id == "035":
            # Chromium blocks the fixture's notification permission on HTTP nip.io.
            # Only this VM's loopback TeamChat origin needs a secure context.
            origin = f"http://teamchat.127.0.0.1.nip.io:{web_port}"
            launch = env.setup_controller.launch

            def launch_teamchat(command, shell=False):
                if isinstance(command, list) and command[:1] == ["google-chrome"]:
                    command = [
                        *command,
                        "--host-resolver-rules=MAP teamchat.127.0.0.1.nip.io 127.0.0.1",
                        f"--unsafely-treat-insecure-origin-as-secure={origin}",
                    ]
                return launch(command, shell=shell)

            env.setup_controller.launch = launch_teamchat
        if task_id in {"105", "106"}:
            archive = root / "Slicer-5.6.2.tar.gz"
            with archive.open("rb") as stream:
                if (
                    hashlib.file_digest(stream, "sha256").hexdigest()
                    != "4898c99915f132b8ca202a04eb49d9b60890b8535d6c772333a76531707fb491"
                ):
                    raise ValueError("Slicer archive checksum mismatch")
            env.setup_controller._upload_file_setup(
                [{"local_path": str(archive), "path": "/tmp/Slicer.tar.gz"}]
            )
            env.setup_controller.execute(
                [
                    "bash",
                    "-ec",
                    """
mkdir -p "$HOME/.local/opt" "$HOME/.local/bin"
tar -xzf /tmp/Slicer.tar.gz -C "$HOME/.local/opt"
ln -s "$HOME/.local/opt/Slicer-5.6.2-linux-amd64/Slicer" "$HOME/.local/bin/Slicer"
test -x "$HOME/.local/bin/Slicer"
""",
                ],
                timeout=180,
                check=True,
            )
        if task_id in {"033", "061", "105", "106"}:
            setup_execute = env.setup_controller.execute

            def install(command, *args, **kwargs):
                text = " ".join(command)
                if task_id == "061" and "flatpak install" in text:
                    return install_flatpak(setup_execute, command, *args, **kwargs)
                if any(
                    marker in text
                    for marker in ("pip install opencv-python", "SLICER_BIN=")
                ):
                    kwargs.update(timeout=900, check=True)
                return setup_execute(command, *args, **kwargs)

            env.setup_controller.execute = install
        if task_id in {"033", "064"}:
            bundle, branch, owner, revision = (
                (
                    "LIBERO033.bundle",
                    "task033",
                    "ThisisXXZ",
                    "36cca4b242a957079753977935fccddd3cc185e0",
                )
                if task_id == "033"
                else (
                    "LIBERO.bundle",
                    "osworld",
                    "Lifelong-Robot-Learning",
                    "8f1084e3132a39270c3a13ebe37270a43ece2a01",
                )
            )
            env.setup_controller._upload_file_setup(
                [{"local_path": str(root / bundle), "path": "/tmp/LIBERO.bundle"}]
            )
            execute(f"""import subprocess
subprocess.run(["git","clone","--bare","-b","{branch}","/tmp/LIBERO.bundle","/tmp/LIBERO.git"],check=True)
subprocess.run(["git","config","--global","url.file:///tmp/LIBERO.git.insteadOf","https://github.com/{owner}/LIBERO.git"],check=True)
""")
        if not env._setup_task(task, False)[0]:
            raise RuntimeError("Setup failed")
        if task_id == "035":
            from playwright.sync_api import sync_playwright

            # Keep the CDP grant alive until the task finishes. Chrome removes
            # session-scoped permission overrides when its client disconnects.
            pw = stack.enter_context(sync_playwright())
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{env.chromium_port}")
            context = browser.contexts[0]
            page = next((p for p in context.pages if p.url.startswith(origin + "/")), None)
            if page is None:
                raise RuntimeError("TeamChat page unavailable")
            if not page.evaluate("isSecureContext"):
                raise RuntimeError("TeamChat secure context unavailable")
            if page.evaluate("Notification.permission") != "granted":
                context.grant_permissions(["notifications"], origin=origin)
            if page.evaluate("Notification.permission") != "granted":
                raise RuntimeError("TeamChat notification permission unavailable")
        if task_id == "061":
            execute(
                "import subprocess;subprocess.run(['flatpak','info','org.darktable.Darktable'],check=True)"
            )
        if task_id in {"105", "106"}:
            execute(
                "import subprocess;subprocess.run(['pgrep','-f','[S]licerApp-real'],check=True)"
            )
        if task_id == "033":
            execute(
                "import importlib.util as u;assert all(u.find_spec(n) for n in 'cv2 h5py robosuite mujoco bddl gym termcolor easydict cloudpickle'.split())"
            )
        if task_id in {"033", "064"}:
            execute(f"""import os,shutil,subprocess
subprocess.run(["git","config","--global","--unset","url.file:///tmp/LIBERO.git.insteadOf"],check=True)
revision=subprocess.check_output(["git","-C","/home/user/LIBERO","rev-parse","HEAD"],text=True).strip()
if revision != "{revision}":
    raise RuntimeError("Unexpected LIBERO revision")
os.unlink("/tmp/LIBERO.bundle")
shutil.rmtree("/tmp/LIBERO.git")
""")
        if early:
            print("Offline desktop prepared", file=sys.stderr, flush=True)
            if sys.stdin.readline() != "begin\n":
                return
        time.sleep(2)

        def snap():
            im = Image.open(io.BytesIO(env.controller.get_screenshot()))
            if im.size != (1920, 1080):
                raise ValueError(im.size)
            data = io.BytesIO()
            im.save(data, "JPEG", quality=88)
            return base64.b64encode(data.getvalue()).decode()

        # Verify input readiness without clicking or changing the task desktop.
        execute("import pyautogui as g; assert tuple(g.size()) == (1920, 1080)")
        if os.getenv("OSWORLD_LIVE") == "1":
            if not env.controller.recording_enabled or getattr(task, "disable_recording", False):
                raise ValueError("Task prohibits recording")
            stop = threading.Event()
            frame_requests = queue.Queue()
            video = threading.Thread(
                target=stream_desktop, args=(env.controller, stop, frame_requests), daemon=True
            )
            video.start()
            stack.callback(video.join, 3)
            stack.callback(stop.set)

            def snap():
                # Acknowledge a command with the next live frame. A second HTTP
                # screenshot can block the display server during video capture.
                response = queue.Queue()
                frame_requests.put(response)
                return response.get(timeout=8)

        interact(task, env, snap, execute)


# Advertise the same shortcuts we accept. The host never sends raw key names
# to the VM's Python interpreter.
NAMED_KEYS = set(
    "enter tab esc backspace delete up down left right home end space pageup pagedown".split()
) | {f"f{i}" for i in range(1, 13)}
GUEST_KEYS = (
    NAMED_KEYS
    | {"super", "ctrl+alt+o"}
    | {
        f"{modifier}+{key}"
        for modifier in ("ctrl", "alt", "shift", "ctrl+shift", "alt+shift")
        for key in NAMED_KEYS | set(string.ascii_lowercase + string.digits + "-=.,/;[]")
        if (modifier, key) != ("alt", "f2")
    }
)


def interact(task, env, snap, execute):
    phases = getattr(task, "get_phases", lambda: [])()
    scores = []
    count = 0
    for i, phase in enumerate(phases or [{"instruction": task.instruction}]):
        if i:
            env.action_history.clear()
            env._traj_no = i
            env._step_no = 0
            phase["setup"](env.setup_controller, use_proxy=False)
            time.sleep(phase.get("pause_after_setup_seconds", 5))
        env.instruction = phase["instruction"]
        simulator = getattr(env, "user_simulator", None)
        reply(
            dict(
                instruction=env.instruction,
                frame=snap(),
                id=task.id,
                interactive=simulator is not None,
                keyboard=sorted(GUEST_KEYS),
                final_phase=not phases or i + 1 == len(phases),
            )
        )
        for line in sys.stdin:
            cmd = json.loads(line)
            if isinstance(cmd, str) and cmd.startswith("ask "):
                if simulator is None or not cmd[4:].strip() or len(cmd) > 4100:
                    raise ValueError("Unexpected simulator question")
                answer = simulator.respond(cmd[4:])
                reply(dict(answer=answer, frame=snap()))
                continue
            if cmd == "grade":
                time.sleep(1)
                count += len(env.action_history)
                if not phases:
                    reply(dict(score=env.evaluate(), actions=count))
                    return
                score = float(phase["evaluate"](env))
                scores.append(score)
                break
            if cmd != "screen":
                print("GUI", cmd.split()[0], file=sys.stderr, flush=True)
                code = send_action(cmd, execute)
                env.action_history.append(code)
                time.sleep(0.4)
            reply(dict(frame=snap()))
        else:
            return
        minimum = phase.get("gate_min_score")
        if (minimum is not None and score < float(minimum)) or (phase.get("gate") and score <= 0):
            break
    total = round(max(0.0, min(1.0, sum(scores))), 4)
    reply(dict(score={"score": total, "phases": scores}, actions=count))


def send_action(cmd, execute):
    code = action(cmd)
    prefix = "import pyautogui as g\n"
    if len(code.encode()) < 100000:
        execute(prefix + code)
        return code
    # Linux limits each argv string, including python -c. Stage the UTF-8
    # bytes in the disposable guest, then issue exactly one clipboard paste.
    import secrets

    path = "/tmp/livestage-" + secrets.token_hex(16)
    data = cmd[5:].encode()
    try:
        for start in range(0, len(data), 22000):
            mode = "ab" if start else "xb"
            execute(f"with open({path!r},{mode!r}) as f: f.write({data[start : start + 22000]!r})")
        execute(prefix + paste(f"open({path!r},'rb').read()"))
    finally:
        execute(f"import os; os.unlink({path!r})")
    return code


def paste(value):
    return (
        "import subprocess; "
        "subprocess.run(['xclip','-selection','clipboard'],"
        f"input={value},stdout=subprocess.DEVNULL,"
        "stderr=subprocess.DEVNULL,check=True,timeout=5); g.hotkey('ctrl','v')"
    )


def action(cmd):
    if cmd.startswith("wheel "):
        x, y, dx, dy = map(int, cmd.split()[1:])
        if not (0 <= x < 1920 and 0 <= y < 1080 and max(abs(dx), abs(dy)) <= 20):
            raise ValueError("Invalid wheel input")
        return f"g.moveTo({x},{y}); g.hscroll({-dx}); g.scroll({dy})"
    if cmd.startswith("with "):
        _, modifiers, pointer = cmd.split(" ", 2)
        keys = modifiers.split("+")
        if not set(keys) <= {"ctrl", "shift", "alt"} or len(keys) > 3:
            raise ValueError("Invalid modifiers")
        if pointer.split()[0] not in {"click", "double", "rightclick", "drag"}:
            raise ValueError("Expected pointer input")
        return f"with g.hold({keys!r}):\n    {action(pointer)}"
    if cmd.startswith("text "):
        return paste(f"{cmd[5:]!r}.encode()")
    if re.fullmatch(r"write [ -~]{1,256}", cmd):
        # The pinned PyAutoGUI X11 keymap turns < into >.
        if "<" in cmd[6:]:
            return paste(f"{cmd[6:]!r}.encode()")
        return f"g.write({cmd[6:]!r}, interval=0.005)"
    if re.fullmatch(r"key [ -~]", cmd):
        if cmd[-1] == "<":
            return paste("b'<'")
        return f"g.press({cmd[-1]!r})"
    if cmd in GUEST_KEYS:
        return f"g.hotkey(*{cmd.split('+')!r})"
    op, *pts = cmd.split()
    coords = list(map(int, pts))
    if len(coords) != (4 if op == "drag" else 2) or any(
        not 0 <= v < (1920, 1080)[i % 2] for i, v in enumerate(coords)
    ):
        raise ValueError("Invalid coordinates")
    x, y = coords[:2]
    if op == "drag":
        return f"g.moveTo({x},{y});g.dragTo({coords[2]},{coords[3]},duration=0.6)"
    if op in ("scrollup", "scrolldown"):
        return f"g.scroll({4 if op == 'scrollup' else -4},{x},{y})"
    fn = {"click": "click", "double": "doubleClick", "rightclick": "rightClick", "hover": "moveTo"}[
        op
    ]
    return f"g.{fn}({x},{y})"


write_lock = threading.Lock()


def reply(data):
    with write_lock:
        print(json.dumps(data), file=sys.__stdout__, flush=True)


def stream_desktop(controller, stop, frame_requests):
    with controller.open_stream(fps=10, image_format="jpeg", quality=85, queue_size=1) as stream:
        while not stop.is_set():
            event = stream.recv_event(timeout=1)
            if event and event["type"] == "frame":
                frame = base64.b64encode(event["data"]).decode()
                reply({"live": frame})
                with contextlib.suppress(queue.Empty):
                    frame_requests.get_nowait().put(frame)
            elif event and event["type"] == "stream_error":
                raise RuntimeError("Desktop stream lost")


@contextlib.contextmanager
def watch_controller():
    """Interrupt blocked setup when the SSH controller closes its input pipe."""
    done = threading.Event()
    poll = select.poll()
    poll.register(sys.stdin.fileno(), select.POLLHUP | getattr(select, "POLLRDHUP", 0))

    def watch():
        while not done.is_set():
            if poll.poll(250) and not done.is_set():
                os.kill(os.getpid(), signal.SIGINT)
                return

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(timeout=1)


def main(uid):
    os.umask(0o077)
    os.chdir(root / "v21")
    sys.path.insert(0, str(Path.cwd()))
    if call("git", "rev-parse", "HEAD") != "3d778a3c9a34a079316f70df023b166700445792":
        raise ValueError("Wrong OSWorld revision")
    name = "task_" + uid + ".py"
    expected = json.load(open("benchmark_releases/osworld-v2.1.task_hashes.json"))["files"][name][
        "sha256"
    ]
    if (
        hashlib.sha256((Path("evaluation_examples/task_class") / name).read_bytes()).hexdigest()
        != expected
    ):
        raise ValueError("Task hash mismatch")
    if (
        os.getenv("OSWORLD_LOCAL_JUDGE") != "1"
        and b"model_client" in (Path("evaluation_examples/task_class") / name).read_bytes()
    ):
        raise RuntimeError("Official model evaluator not connected")
    web_port = int(call("docker", "port", "acttempo21-caddy-1", "80/tcp").split(":")[1])
    os.environ["DOCKER_CONTEXT"] = os.getenv("OSWORLD_GUEST_CONTEXT", "default")
    image = Path(os.environ["OSWORLD_IMAGE"]).resolve(strict=True)
    os.environ.update(
        WEBSITE_HOST_SUFFIX=f"127.0.0.1.nip.io:{web_port}",
        OSWORLD_FILE_BASE_URL=str(root / "assets"),
        OSWORLD_BENCHMARK_RELEASE="osworld-v2.1",
        NO_PROXY="*",
    )
    runtime = "happysixd/osworld-docker@sha256:0e6497a9295647cf05bf2b2af522fdd79bdeba2737595259cab310a3bcf6baa9"
    cid = call(
        "docker",
        "run",
        "--rm",
        "-d",
        "--device",
        "/dev/kvm",
        "--cap-add",
        "NET_ADMIN",
        "--cpus=4",
        "--memory=6g",
        "-e",
        "DISK_SIZE=32G",
        "-e",
        "RAM_SIZE=4G",
        "-e",
        "CPU_CORES=4",
        "--mount",
        f"type=bind,source={image},target=/System.qcow2,readonly",
        "-p",
        "127.0.0.1::5000",
        "-p",
        "127.0.0.1::9222",
        "-p",
        "127.0.0.1::8080",
        *(["-p", "127.0.0.1::3000"] if uid == "082" else []),
        runtime,
    )
    try:
        with watch_controller(), tempfile.TemporaryDirectory() as cache:
            serve(
                cid,
                call("docker", "port", cid, "5000/tcp"),
                web_port,
                root / "Caddyfile",
                uid,
                cache,
            )
    finally:
        # Docker also removes the guest if the host shuts down before finally.
        result = subprocess.run(["docker", "rm", "-fv", cid], capture_output=True, text=True)
        if result.returncode and "No such container" not in result.stderr:
            result.check_returncode()


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        main(sys.argv[1])

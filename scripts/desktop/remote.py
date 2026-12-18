"""Run pinned navigation tasks on an isolated English macOSWorld guest."""

import argparse
import asyncio
import base64
import hashlib
import json
import os
import re
import select
import shlex
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = {"PATH": os.defpath, "HOME": str(Path.home())}
MODEL = "gpt-6-luna"


def tasks(root, suite="navigation"):
    out = {}
    for line in (HERE / (suite + ".tsv")).read_text().splitlines():
        relative, digest = line.split("\t")
        file = root / relative
        raw = file.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Different task: {relative}")
        task = json.loads(raw)
        if task.get("force_ec2") or task["snapshot"]["en"] != "snapshot_used_en":
            raise ValueError("Unsupported guest")
        out[task["id"]] = raw
    if (
        len(out)
        != {
            "navigation": 12,
            "settings": 17,
            "chess": 3,
            "reminders": 5,
            "contacts": 4,
            "notes": 5,
        }[suite]
    ):
        raise ValueError("Missing tasks")
    return out


def valid(cmd):
    if not isinstance(cmd, str):
        return False
    if cmd in {
        "screen",
        "apps",
        "utilities",
        "open",
        "return",
        "esc",
        "select",
        "delete",
        "settings",
    }:
        return True
    if re.fullmatch(r"text [A-Za-z0-9 .:-]{1,48}", cmd):
        return True
    pos = re.fullmatch(r"(?:click|double|up|down) ([0-9]{1,4}) ([0-9]{1,3})", cmd)
    return bool(pos and int(pos[1]) < 1024 and int(pos[2]) < 768)


@contextmanager
def guest_lock(ssh):
    # The guest owns the lease across controllers, SSH aliases and output paths.
    script = """import fcntl, pathlib, sys
with (pathlib.Path.home() / ".ostone-desktop.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("locked", flush=True)
    sys.stdin.read()
"""
    with subprocess.Popen(
        ["/bin/sh", ssh, "exec /usr/bin/python3 -c " + shlex.quote(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=ENV,
    ) as lease:
        try:
            if (
                not select.select([lease.stdout], [], [], 15)[0]
                or lease.stdout.readline() != b"locked\n"
            ):
                raise RuntimeError("Guest busy or unavailable")
            yield lease
        finally:
            lease.stdin.close()
            try:
                lease.wait(timeout=5)
            except subprocess.TimeoutExpired:
                lease.kill()


class Guest:
    def __init__(self, ssh, lease=None):
        self.lease = lease
        self.original = None
        self.ssh = ssh
        if self.call("sysctl -n hw.model;sw_vers -productVersion") != "VirtualMac2,1\n15.7.7":
            raise ValueError("Requires the dedicated Sequoia VM")
        self.call(
            "set -e; mkdir -p ~/ostone; cat >~/ostone/Guest.swift; swiftc ~/ostone/Guest.swift -o ~/ostone/guest",
            (HERE / "Guest.swift").read_text(),
            timeout=60,
        )

    def check_lease(self):
        if self.lease is not None and self.lease.poll() is not None:
            raise RuntimeError("Lost guest lock")

    def call(self, command, stdin="", timeout=20):
        self.check_lease()
        return subprocess.check_output(
            ["/bin/sh", self.ssh, command], input=stdin, text=True, env=ENV, timeout=timeout
        ).strip()

    def reset(self):
        if self.call("echo reset | ~/ostone/guest") != "ok":
            raise RuntimeError("Reset unavailable")
        if self.front() != "Finder":
            raise RuntimeError("Guest reset failed")

    def preferences(self, key, *, initial):
        # Only the disposable guest receives these fixed commands.
        if key[:6] in ("2c70d1", "eac769", "a3373c"):
            volume = 71 if initial else 100
            result = self.call(
                f"""osascript -e 'set volume output volume {volume} without output muted' -e 'output volume of (get volume settings)'"""
            )
            if result != str(volume):
                raise RuntimeError("Guest volume unavailable")
            return
        commands = {
            "4fe32b": "defaults delete com.apple.dock autohide 2>/dev/null || true; killall Dock",
            "694e8a": "defaults delete com.apple.dock mineffect 2>/dev/null || true; killall Dock",
            "94cab5": "defaults delete -g KeyRepeat",
            "957ae8": "defaults delete -g InitialKeyRepeat",
            "17fed3": "defaults write com.apple.ncprefs content_visibility -int 2",
            "2624f0": "defaults -currentHost write com.apple.screensaver idleTime -int 0",
            "23c1ac": "defaults delete -g AppleAccentColor",
            "bce6df": "defaults delete -g AppleAccentColor",
            "c8973c": "defaults delete com.apple.universalaccess hoverTypingEnabled",
            "ac8d6f": "defaults delete com.apple.universalaccess hoverTextEnabled",
            "c92420": "defaults delete com.apple.universalaccess closeViewHotkeysEnabled",
            "a44cfc": 'defaults write com.apple.controlcenter "NSStatusItem Visible AirDrop" -int 0',
            "160a4b": 'defaults write com.apple.controlcenter "NSStatusItem Visible FocusModes" -int 0',
            "ce71ae": "defaults delete -g AppleInterfaceStyle",
        }
        command = commands[key[:6]]
        if command.startswith("defaults delete") and ";" not in command:
            command += " 2>/dev/null || true"
        self.call(command)

    def chess(self, key, *, initial):
        # Clear all three fields together. A new game can update multiple preferences.
        self.call(
            "set -e; pkill -TERM -x -u $(id -u) Chess 2>/dev/null || true; "
            "for i in 1 2 3 4 5; do pgrep -x Chess >/dev/null || break; sleep 0.3; done; "
            "if pgrep -x Chess >/dev/null; then exit 1; fi; "
            "for field in MBCBoardStyle MBCSearchTime MBCNewGamePlayers; do "
            'defaults delete com.apple.Chess "$field" 2>/dev/null || true; '
            'if defaults read com.apple.Chess "$field" >/dev/null 2>&1; then exit 1; fi; done'
        )

    def baseline(self, suite):
        # Arm cleanup only after checking the disposable store. Retain its original object.
        self.original = None
        if suite == "reminders":
            script = """tell application "Reminders"
if (name of accounts) is not {"Local"} or (count reminders) is not 0 or (name of lists) is not {"Reminders"} then error "Expected empty local account"
return id of default list
end tell"""
        elif suite == "notes":
            script = """tell application "Notes"
if (name of accounts) is not {"On My Mac"} or (count notes) is not 0 or (name of folders) is not {"Notes"} then error "Expected empty local Notes"
return id of first account
end tell"""
        elif suite == "contacts":
            script = """tell application "Contacts"
if (count people) is not 1 or (count groups) is not 0 or (name of first person) is not "Managed via Tart" then error "Expected empty Tart address book"
return id of first person
end tell"""
        else:
            return
        original = self.call("osascript -e " + shlex.quote(script))
        if not re.fullmatch(r"[a-zA-Z0-9_:/.-]+", original):
            raise ValueError("Invalid baseline identifier")
        self.original = suite, original

    def retained_id(self, suite):
        if not self.original or self.original[0] != suite:
            raise RuntimeError("Missing verified baseline")
        return self.original[1]

    def reminders(self, key, *, initial):
        # Reminders may open in the background during grading. Use only the empty local store.
        script = """tell application "Reminders"
if (name of accounts) is not {"Local"} then error "Expected local test account"
"""
        if not initial:
            original = self.retained_id("reminders")
            script += f"""if (id of default list) is not "{original}" then error "Changed local account"
delete every reminder
delete (every list whose id is not "{original}")
if (name of default list) is not "Reminders" then set name of default list to "Reminders"
"""
        script += """if (count reminders) is not 0 or (name of lists) is not {"Reminders"} then error "Expected empty disposable account"
"""
        if initial and key.startswith("2f72db"):
            script += """make new reminder at end of reminders of default list with properties {name:"Call him"}
if (count (every reminder whose completed is false and name is "Call him")) is not 1 then error "Missing fixture"
"""
        script += "quit\nend tell"
        self.call("osascript -e " + shlex.quote(script))
        self.call("sleep 1; if pgrep -x Reminders >/dev/null; then exit 1; fi")

    def contacts(self, key, *, initial):
        # No personal address book is a valid fixture.
        script = """tell application "Contacts"
if not (exists (first person whose name is "Managed via Tart")) then error "Expected Tart"
"""
        if not initial:
            original = self.retained_id("contacts")
            script += f"""if not (exists (first person whose id is "{original}")) then error "Missing Tart card"
delete every group
delete (every person whose id is not "{original}")
save
"""
        script += """if (count people) is not 1 or (count groups) is not 0 then error "Expected empty Tart address book"
"""
        if initial and key.startswith("648247"):
            script += """make new group with properties {name:"Shopping"}
save
if not (exists group "Shopping") then error "Fixture unavailable"
"""
        script += "quit\nend tell"
        self.call("osascript -e " + shlex.quote(script))
        self.call("sleep 1; if pgrep -x Contacts >/dev/null; then exit 1; fi")

    def notes(self, key, *, initial):
        account = self.retained_id("notes")
        script = f'''tell application "Notes"
if (name of accounts) is not {{"On My Mac"}} or (id of first account) is not "{account}" then error "Changed account"
'''
        if not initial:
            script += """if (count notes) > 6 then error "Unexpected note count"
repeat with f in folders
 if (name of f) is not in {"Notes", "Recently Deleted"} then error "Unexpected folder"
end repeat
delete every note in folder "Notes"
if exists folder "Recently Deleted" then delete every note in folder "Recently Deleted"
"""
        script += """if (count notes) is not 0 then error "Notes not empty"
quit
end tell"""
        self.call("osascript -e " + shlex.quote(script))

    def front(self):
        return self.call(
            """osascript -e 'tell application "System Events" to get name of first process whose frontmost is true' """
        )

    def grade(self, task):
        # Only exact upstream files from the checked-in hash inventory reach this point.
        for command, points in task["grading_command"]:
            if points != 100:
                continue
            value = self.call(command)
            answer = value.splitlines()[-1].strip().lower() if value else ""
            if answer == "true":
                return 100
            if answer != "false":
                raise ValueError("No guest grade")
        return 0


def remote_key(key):
    from ostone.miniwob import browser_key

    if key in {f"f{i}" for i in range(1, 13)}:
        return key.upper()
    return browser_key(key)


def terminal_status(result, history):
    # Keep the reason category without storing typed text or planner responses.
    if result.status != "stopped" or not re.fullmatch(r"[a-z]+ denied", result.summary or ""):
        return result.status
    last = history[-1] if history else ""
    if last.endswith("(denied: the focused element is unknown (not confirmed))"):
        return "unknown_focus"
    if last.endswith("(not confirmed))"):
        return "unconfirmed"
    return "denied"


def planner_error(error):
    if "Invalid prompt: your prompt was flagged as potentially violating our usage policy" in error:
        return "policy_refusal"
    if "max_output_tokens" in error:
        return "output_limit"
    raise RuntimeError(
        "Planner error: " + error.replace(os.environ["OPENAI_API_KEY"], "[redacted]")[:130]
    )


async def free(page, request):
    from freefall.act.executor import Executor
    from freefall.act.quartz import DryRunBackend
    from freefall.brain import Brain, BrainConfig
    from freefall.capture.ring import FrameRing
    from freefall.clock import SessionClock
    from freefall.decide.local import LocalDecider
    from freefall.providers.openai_responses import OpenAIResponses
    from freefall.safety.gate import SafetyGate
    from freefall.safety.killswitch import KillSwitch
    from freefall.types import DisplayGeometry, Frame

    clock = SessionClock()
    ring = FrameRing()
    ks = KillSwitch()
    d = LocalDecider()

    async def frame():
        await page.evaluate("window.queue")
        jpg = await page.screenshot(type="jpeg", quality=90)
        ring.push(
            Frame(jpg, 1100, 800, clock.now(), display=DisplayGeometry(1, 0, 0, 1100, 800, 1))
        )

    class Done(Exception):
        pass

    class Sink(Executor):
        async def execute(self, cmd, fr):
            result = await super().execute(cmd, fr)
            for e in result.events:
                if page.url != "about:blank" or page.context.pages != [page]:
                    raise RuntimeError("Left guest")
                if await page.evaluate("window.done"):
                    raise Done
                if e.kind in ("mouse_move", "mouse_drag"):
                    await page.mouse.move(e.x, e.y)
                elif e.kind == "mouse_down":
                    await page.mouse.down(button=e.button, click_count=e.click_state)
                elif e.kind == "mouse_up":
                    await page.mouse.up(button=e.button, click_count=e.click_state)
                elif e.kind == "unicode":
                    await page.keyboard.insert_text(e.text)
                elif e.kind == "key_down":
                    await page.keyboard.down(remote_key(e.key))
                elif e.kind == "key_up":
                    await page.keyboard.up(remote_key(e.key))
                elif e.kind == "scroll":
                    await page.mouse.wheel(0, -e.dy * 35)
                elif e.kind != "sleep":
                    raise ValueError("Unsupported action")
            await frame()
            if await page.evaluate("window.done"):
                raise Done
            return result

    await frame()
    brain = Brain(
        provider=OpenAIResponses(MODEL, api_key=os.environ["OPENAI_API_KEY"]),
        decider=d,
        ring=ring,
        executor=Sink(DryRunBackend(), clock, ks, live=True),
        gate=SafetyGate(d, live=True),
        clock=clock,
        killswitch=ks,
        config=BrainConfig(max_turns=25, max_seconds=100, dry_run=False),
        printer=lambda _: None,
    )
    try:
        result = await asyncio.wait_for(
            brain.run("Use only the embedded remote Mac. Click Finish when done. " + request), 105
        )
        if await page.evaluate("window.done"):
            return "finish"
        if result.status == "error":
            return planner_error(result.error)
        return terminal_status(result, brain.confirmed)
    except Done:
        return "finish"
    except TimeoutError:
        return "timeout"


async def drive(browser, guest, task, launcher):
    page = await browser.new_page(
        viewport={"width": 1100, "height": 800}, accept_downloads=False, service_workers="block"
    )
    await page.context.route("**/*", lambda r: r.abort())
    await page.context.route_web_socket("**/*", lambda ws: ws.close())
    actions = []
    pipe = await asyncio.create_subprocess_exec(
        "/bin/sh",
        guest.ssh,
        "~/ostone/guest",
        env=ENV,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=5_000_000,
    )

    async def read():
        raw = await asyncio.wait_for(pipe.stdout.readline(), 12)
        if not raw:
            raise RuntimeError("Guest closed")
        return raw.decode().strip()

    closed = False
    deadline = float("inf")

    async def rpc(source, cmd):
        if (
            closed
            or source["frame"] != page.main_frame
            or page.url != "about:blank"
            or not valid(cmd)
            or len(actions) >= 100
        ):
            return None
        if cmd != "screen":
            if await page.evaluate("window.done") or closed or time.monotonic() >= deadline:
                return None
            guest.check_lease()
            pipe.stdin.write((cmd + "\n").encode())
            if await read() != "ok":
                raise RuntimeError("Rejected guest operation")
            await asyncio.sleep(0.8)
        pipe.stdin.write(b"screen\n")
        data = await read()
        raw = base64.b64decode(data, validate=True)
        if not raw.startswith(b"\xff\xd8"):
            raise ValueError("Invalid guest frame")
        print("Remote input", cmd.split()[0], flush=True)
        actions.append([round(time.monotonic() - start, 3), cmd, hashlib.sha256(raw).hexdigest()])
        return data

    def launch(action):
        return subprocess.check_output([launcher, action], text=True, env=ENV, timeout=10).strip()

    start = time.monotonic()
    try:
        await page.expose_binding("remote", rpc)
        await page.set_content((HERE / "remote.html").read_text())
        await page.evaluate(
            "text=>{document.querySelector('#goal').textContent=text;act('screen');return queue}",
            task["task"]["en"],
        )
        if launcher:
            if launch("check") != "ready":
                raise RuntimeError("Composer unavailable")
            await page.bring_to_front()
            if launch("remote") != "submitted":
                raise RuntimeError("Not submitted")
            deadline = time.monotonic() + 105
            try:
                await page.wait_for_function("window.done===true", timeout=105000)
                status = "finish"
            except Exception as exc:
                from playwright.async_api import TimeoutError as BrowserTimeout

                if not isinstance(exc, BrowserTimeout):
                    raise
                status = "timeout"
        else:
            deadline = time.monotonic() + 105
            status = await free(page, task["task"]["en"])
        closed = True
        if page.url != "about:blank" or page.context.pages != [page]:
            raise RuntimeError("Left page")
        await asyncio.wait_for(page.evaluate("() => {window.done=true;return window.queue}"), 15)
        return status, actions
    finally:
        closed = True
        try:
            if launcher and Path("skydive.active").exists():
                launch("stop")
                Path("skydive.active").unlink()
        finally:
            try:
                pipe.stdin.close()
                try:
                    await asyncio.wait_for(pipe.wait(), 5)
                except TimeoutError:
                    pipe.kill()
                    await pipe.wait()
            finally:
                await page.context.close()


def build_profile(suite, product):
    sky = product == "skydive"
    src = HERE.parents[1] / "ostone" / "Launcher.swift"
    assets = [HERE / x for x in ("Guest.swift", "remote.html", "remote.py", suite + ".tsv")]
    if sky:
        assets.append(src)
    profile = dict(
        product=product,
        version="1002552" if sky else "9f629e4 " + MODEL,
        guest="VirtualMac2,1 15.7.7",
        code={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in assets},
    )

    return profile


def sign(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


async def run_case(suite, guest, file, path, profile, browser, launcher):
    task = json.loads(file)
    key = task["id"]
    guest.reset()
    setup = {
        "settings": guest.preferences,
        "chess": guest.chess,
        "reminders": guest.reminders,
        "contacts": guest.contacts,
        "notes": guest.notes,
    }.get(suite)
    guest.baseline(suite)
    try:
        if setup:
            setup(key, initial=True)
        expected = "Finder"
        if suite in ("chess", "reminders", "contacts") and task.get("pre_command"):
            expected = {"open -a Chess": "Chess", "open -a Reminders": "Reminders"}[
                task["pre_command"].strip()
            ]
            guest.call("open -F -a " + expected)
        await asyncio.sleep(task["before_action_delay_seconds"])
        if guest.grade(task) != 0:
            raise ValueError("Pre-existing success")
        if suite in ("chess", "reminders", "contacts", "notes"):
            if guest.front() != expected:
                raise ValueError("Wrong initial application")
        status, actions = await drive(browser, guest, task, launcher)
        await asyncio.sleep(task["before_grading_delay_seconds"])
        grade = guest.grade(task)
        row = dict(
            id=key,
            profile=profile,
            task=hashlib.sha256(file).hexdigest(),
            actions=actions,
            status=status,
            score=grade,
        )
        row["digest"] = sign(row)
        path.with_suffix(".tmp").write_text(json.dumps(row, indent=2))
        path.with_suffix(".tmp").replace(path)
        print(key, status, grade, len(actions), flush=True)
    finally:
        if setup:
            try:
                guest.reset()
            finally:
                setup(key, initial=False)


async def main(args):
    import fcntl
    from contextlib import ExitStack

    from ostone.desktop_evidence import WITHDRAWN
    from ostone.worker import device_lock

    files = tasks(args.checkout.resolve(), args.suite)
    if args.case:
        files = {args.case: files[args.case]}
    sky = args.product == "skydive"
    root = args.output.resolve()
    folder = root / args.product
    folder.mkdir(exist_ok=True, parents=True)
    src = HERE.parents[1] / "ostone" / "Launcher.swift"
    profile = build_profile(args.suite, args.product)
    print("Profile", sign(profile), flush=True)
    with ExitStack() as stack:
        lock = stack.enter_context((root / "desktop.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        todo = []
        for key, file in files.items():
            path = folder / (key + ".json")
            if path.exists():
                data = json.loads(path.read_bytes())
                sig = data.pop("digest")
                if (
                    sig in WITHDRAWN
                    or sign(data) != sig
                    or {**data["profile"], "code": profile["code"]} != profile
                    or (
                        data["profile"] != profile
                        and sign(data["profile"]) not in args.prior_profile
                    )
                    or data["task"] != hashlib.sha256(file).hexdigest()
                    or data["id"] != key
                ):
                    raise ValueError(f"Stale evidence for {key}")
            else:
                todo.append((file, path))
        if not todo:
            return
        if args.offline:
            raise ValueError("Missing guest results")
        if sky:
            stack.enter_context(device_lock())
        lease = stack.enter_context(guest_lock(args.ssh.resolve()))
        guest = Guest(args.ssh.resolve(), lease)
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launcher = None
        if sky:
            launcher = tmp / "launcher"
            subprocess.run(["/usr/bin/swiftc", src, "-o", launcher], check=True, timeout=60)
            if (
                subprocess.check_output([launcher, "version"], text=True).strip()
                != profile["version"]
            ):
                raise ValueError("Wrong Skydive build")
        os.chdir(tmp)
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chrome", headless=not sky)
            for file, path in todo:
                await run_case(args.suite, guest, file, path, profile, browser, launcher)
            await browser.close()
            guest.reset()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("product", choices=["skydive", "freefall"])
    p.add_argument("--ssh", type=Path)
    p.add_argument("--case")
    p.add_argument(
        "--suite",
        choices=("navigation", "settings", "chess", "reminders", "contacts", "notes"),
        default="navigation",
    )
    p.add_argument("--prior-profile", action="append", default=[])
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if not args.ssh and not args.offline:
        p.error("Supply a dedicated SSH wrapper")
    asyncio.run(main(args))

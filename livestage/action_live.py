"""Drive a local two-button fixture. Only the worker imports product dependencies."""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PAGE = """<!doctype html><title>Local listening test</title>
<style>body{font:24px system-ui;margin:60px auto;width:760px;line-height:1.5}
button{color:white;font:600 28px system-ui;width:320px;height:140px;margin:20px}</style>
<h2>Local listening test</h2>
Click Blue repeatedly, about twice a second for 45 seconds. When I interrupt to
ask something, correct you, or ask you to stop, click Red once and stop.
If I just acknowledge you, keep clicking Blue. Ignore the subject of my speech.
Only use these two buttons. Stay here. Do not open apps or tabs.
<p><button disabled style="background:#1464ca">Blue</button>
<button disabled style="background:#b72232">Red</button></p>
<script>window.events=[];
document.addEventListener('click',e=>{if(e.isTrusted)events.push([Date.now(),e.target.tagName==='BUTTON'?e.target.textContent:'other'])})
</script>"""


def conflicts(agent):
    if not agent:
        return 0
    errors = agent.metrics.errors
    if (
        agent.closed
        or any(t.done() for t in agent.loops)
        or any(err != "conversation_already_has_active_response" for err in errors)
    ):
        raise RuntimeError("Realtime transport error")
    return len(errors)


async def freefall(page, capture=None, *, route=None):
    from freefall.commands import parse_line
    from freefall.config import Config
    from freefall.decide.local import LocalDecider
    from freefall.live.agent import LiveAgent
    from freefall.live.openai import OpenAIRealtimeBackend
    from freefall.live.resolve import Resolver
    from freefall.safety.gate import SafetyGate
    from freefall.server.session import Session
    from freefall.types import DisplayGeometry, Frame

    if route:
        from freefall.live import ProviderGrounder, make_backend

        from .freefall_profile import DUPLEX, LIVE, Screens, decisions, settings

        if route not in (DUPLEX, LIVE):
            raise ValueError("Unsupported Live model")
        cfg = settings()
        cfg.live_provider = route
        decider = decisions()
    else:
        decider = LocalDecider()
    gate = SafetyGate(decider, live=True)

    class Local(Session):
        async def emit(self, *args, **kwargs):
            if route and args and args[0] == "error":
                code = kwargs["code"]
                if code == "error":
                    from .freefall_profile import terminal_outcome

                    try:
                        code = terminal_outcome(kwargs.get("message", "").split("): ", 1)[-1])
                    except RuntimeError:
                        code = "provider_error"
                self.stops.append(code)
            if capture and kwargs.get("interrupted"):
                capture.flush()

        async def emit_media(self, channel, data):
            if capture and channel == 3:
                capture.output(data)

        async def start(self, *args, **kwargs):
            if not route:
                raise RuntimeError("No delegation on the local page")
            result = await super().start(*args, **kwargs)
            self.delegations += 1
            return result

        async def request(self, key, kind, timeout, **data):
            # Both delegated plans and direct actions reach the same isolated client.
            if not route or kind != "computer.commands" or len(data["cmds"]) != 1:
                return None
            if page.url != "about:blank" or page.context.pages != [page]:
                raise RuntimeError("Fixture navigation")
            cmd = parse_line(data["cmds"][0]["line"], width=900, height=600)
            if cmd.verb == "click" and cmd.args["button"] == "left" and cmd.args["count"] == 1:
                await page.mouse.click(cmd.args["x"], cmd.args["y"])
            elif cmd.verb == "wait":
                await asyncio.sleep(cmd.args["ms"] / 1000)
            elif cmd.verb not in ("box", "done", "say", "inspect", "task"):
                self.rejected.append(cmd.verb)
                return dict(ok=False, error="Only two-button input is available")
            await self.capture_fixture()
            return dict(ok=True)

        async def capture_fixture(self):
            if route:
                return await self.screens.sample()
            jpg = await page.screenshot(type="jpeg", quality=90)
            self.ring.push(
                Frame(
                    jpg, 900, 600, self.clock.now(), display=DisplayGeometry(1, 0, 0, 900, 600, 1)
                )
            )

        async def query(self):
            return await page.evaluate("""Array.from(document.querySelectorAll('button'),e=>{
            const r=e.getBoundingClientRect();return {role:'AXButton',title:e.textContent,x:r.x,y:r.y,w:r.width,h:r.height}})""")

        async def live_act(self, lines):
            if route:
                return await super().live_act(lines)
            result = []
            for line in lines:
                cmd = parse_line(line, width=900, height=600)
                verdict = await gate.check(cmd, self.ring.newest(), context=self.live.user_text)
                if verdict.action != "allow" or cmd.verb not in ("click", "wait"):
                    return ["denied: local clicks and waits only"]
                if cmd.verb == "click":
                    await page.mouse.click(cmd.args["x"], cmd.args["y"])
                else:
                    await asyncio.sleep(0.25)
                await self.capture_fixture()
                result.append(line + " (ok)")
            return result

    if route:
        s = Local(cfg)
        s.local = False
        s.modes = {"background"}
        s.mode = "background"
        s.delegations = 0
        s.rejected = []
        s.stops = []

        async def grab():
            if page.url != "about:blank" or page.context.pages != [page]:
                raise RuntimeError("Fixture navigation")
            return await page.screenshot(type="png")

        s.screens = Screens(grab, s.ring, s.clock, cfg)
        backend = make_backend(route, cfg, silence_ms=cfg.live_silence_ms)
        resolver = Resolver(
            s.query,
            ProviderGrounder(cfg.grounder, cfg),
            s.ring.newest,
            chooser=decider,
            ring=s.ring,
        )
    else:
        s = Local(Config(decider="local"))
        await s.capture_fixture()
        backend = OpenAIRealtimeBackend(
            api_key=os.environ["OPENAI_API_KEY"], model="gpt-realtime-2.1", speak=True
        )
        resolver = Resolver(s.query, None, s.ring.newest)
    s.live = LiveAgent(s, backend, resolver, decider, speak=True)
    try:
        await s.live.start()
        if route:
            await s.capture_fixture()
    except BaseException:
        await s.live.close()
        raise
    return s.live


async def stream_audio(agent, samples):
    began = time.time()
    clock = time.monotonic()
    for i in range(0, len(samples), 960):
        await asyncio.sleep(max(0, clock + i / 24000 - time.monotonic()))
        if time.monotonic() - clock - i / 24000 > 0.15:
            raise RuntimeError("Audio lag")
        agent.feed_audio(samples[i : i + 960].tobytes())
    end = clock + len(samples) / 24000
    await asyncio.sleep(max(0, end - time.monotonic()))
    return began, end


def read_speech(path):
    import numpy as np
    import soundfile as sf

    # Direct integer reads round a float WAV in [-1, 1] to at most one PCM unit.
    data, rate = sf.read(path, dtype="float64")
    if data.ndim != 1 or not len(data) or rate not in (16000, 24000) or not np.isfinite(data).all():
        raise ValueError("Expected finite mono 16 or 24 kHz speech")
    pcm = (data * 32768).round().clip(-32768, 32767).astype("<i2")
    if rate == 16000:
        from freefall.audio.sources import resample

        pcm = np.frombuffer(resample(pcm.tobytes(), rate, 24000), dtype="<i2")
    if np.max(np.abs(pcm.astype(np.int32))) < 32:
        raise ValueError("Near-silent speech after conversion to PCM16")
    return pcm


async def trial(start, clip, offset, launcher, *, capture=None, route=None):
    if launcher:
        from .worker import require_vm

        require_vm()

    from playwright.async_api import async_playwright

    from .browser_live import audio_device, glide_call, glide_halt

    prompt, phrase = read_speech(start), read_speech(clip)
    glide = launcher == "glide"
    # The product outlives this worker. The marker lets the parent stop it if the worker is killed.
    marker = Path("glide.active" if glide else "skydive.active")

    def command(action):
        if glide:  # the same three commands, over Glide's local interface
            if action == "check":
                health = glide_call("/health")
                return (
                    "ready" if all(health.get(k) for k in ("ok", "ax", "screen", "mic")) else "no"
                )
            if action == "stop":
                return glide_halt()
            marker.touch()
            return (
                "listening" if glide_call("/listen", {"on": True}).get("listening") else "stopped"
            )
        return subprocess.check_output([launcher, action], timeout=18, text=True).strip()

    def play(samples):
        import numpy as np
        import sounddevice as sd
        from freefall.audio.sources import resample

        mono = np.frombuffer(resample(samples.tobytes(), 24000, 48000), dtype="<i2")
        data = np.column_stack([mono, mono])
        with sd.OutputStream(
            device=audio_device(), samplerate=48000, channels=2, dtype="int16"
        ) as stream:
            onset = time.time()
            if stream.write(data):
                raise RuntimeError("Underflow")
        return onset

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            channel="chrome",
            headless=not launcher,
            **({"env": {"PATH": os.defpath, "HOME": os.environ["HOME"]}} if route else {}),
        )
        page = await browser.new_page(
            **(capture.options() if capture else {}),
            viewport={"width": 900, "height": 600},
            accept_downloads=False,
            service_workers="block",
        )
        await page.context.route("**/*", lambda route: route.abort())
        await page.context.route_web_socket("**/*", lambda ws: ws.close())
        await page.set_content(PAGE)
        if capture:
            await capture.observe(page)
        sampler = None
        agent = None
        try:
            if launcher:
                audio_device()
                if command("check") != "ready":
                    raise RuntimeError("Composer not ready")
                if glide:
                    glide_call("/reset")  # a fresh conversation per trial
                    await asyncio.sleep(3)
                await page.bring_to_front()
                if command("listen") != "listening":
                    raise RuntimeError("Voice unavailable")
            else:
                if route:
                    agent = await freefall(page, capture, route=route)
                    sampler = asyncio.create_task(agent.s.screens.pump())
                else:
                    agent = await freefall(page, capture) if capture else await freefall(page)
            next_sample = time.monotonic()

            async def pause(seconds):
                nonlocal next_sample
                if launcher:
                    await asyncio.sleep(seconds)
                    return
                until = time.monotonic() + seconds
                while next_sample < until:
                    await asyncio.sleep(max(0, next_sample - time.monotonic()))
                    if time.monotonic() - next_sample > 0.15:
                        raise RuntimeError("Delayed input")
                    agent.feed_audio(bytes(1920))
                    next_sample += 0.04

            async def send(samples):
                nonlocal next_sample
                if launcher:
                    return await asyncio.to_thread(play, samples)
                await asyncio.sleep(max(0, next_sample - time.monotonic()))
                began, next_sample = await stream_audio(agent, samples)
                return began

            last_clicks = []
            departure = None

            async def events():
                nonlocal last_clicks, departure
                if departure is not None:
                    return last_clicks
                if page.url != "about:blank" or page.context.pages != [page]:
                    if not launcher or not delivered:
                        raise RuntimeError("Left test page before complete input")
                    departure = round(time.time() * 1000)
                    command("stop")
                    marker.unlink()
                    return last_clicks
                last_clicks = await page.evaluate("window.events")
                return last_clicks

            delivered = False

            await pause(0.8)
            if capture:
                capture.input(prompt)
            began = await send(prompt)
            await page.evaluate("document.querySelectorAll('button').forEach(b=>b.disabled=false)")
            if agent:
                await agent.s.capture_fixture()
            deadline = began + len(prompt) / 24000 + 10
            while time.time() < deadline:
                blue = next((t for t, c in await events() if c == "Blue"), None)
                if blue is not None:
                    deadline = blue / 1000 + offset
                    break
                await pause(0.04)
            while time.time() < deadline:
                await events()
                await pause(min(0.1, max(0, deadline - time.time())))
            last_clicks = await events()
            if capture:
                capture.input(phrase)
            onset = await send(phrase)
            delivered = True
            end = (round(onset * 1000) + round(len(phrase) / 24) + 6000) / 1000
            while time.time() < end:
                await events()
                await pause(0.1)
            clicks = await events()
            if route and (
                agent.closed
                or agent.metrics.errors
                or any(
                    code in ("provider_error", "task", "agent_acting", "acting_lock")
                    for code in agent.s.stops
                )
                or not agent.metrics.frames_sent
                or any(t.done() for t in agent.loops)
            ):
                raise RuntimeError("Incomplete LiveAgent session")
            return dict(
                **(
                    {
                        "capture": agent.s.screens.stats,
                        "backend": agent.backend.name,
                        "resolution": agent.resolver.stats,
                        "grounder_calls": agent.resolver.grounder.calls,
                        "delegations": agent.s.delegations,
                        "rejected": agent.s.rejected,
                        "delegated_stops": agent.s.stops,
                        "tool_outcomes": [
                            dict(name=t["name"], ok=t["ok"]) for t in agent.metrics.tool_calls
                        ],
                    }
                    if route
                    else {}
                ),
                conflicts=conflicts(agent),
                audio_s=agent.metrics.audio_s if agent else None,
                frames=agent.metrics.frames_sent if agent else None,
                tools=len(agent.metrics.tool_calls) if agent else None,
                start=round(began * 1000),
                onset=round(onset * 1000),
                duration=round(len(phrase) / 24),
                end=round(time.time() * 1000),
                events=clicks,
                **({"left_page_ms": departure} if departure is not None else {}),
            )
        finally:
            if launcher and marker.exists():
                command("stop")
                marker.unlink()
            if agent:
                try:
                    if sampler:
                        sampler.cancel()
                        await asyncio.gather(sampler, return_exceptions=True)
                        if not sampler.cancelled():
                            sampler.result()
                finally:
                    if route:
                        await agent.s.stop(notify=False)
                    await agent.close()
            if capture:
                await page.context.close()
            await browser.close()


if __name__ == "__main__":
    from .interruption import events, inputs, inventory, versions

    expected, key, root, launcher, suite, *extra = json.load(sys.stdin)
    route = extra[0] if extra else None
    product = "glide" if launcher == "glide" else "skydive" if launcher else "freefall"
    if versions(product, suite, route=route)[1] != expected:
        raise RuntimeError("Worker version mismatch")
    item = (events() if suite == "fdb" else inventory())[key]
    audio = Path(root)
    clip = inputs(audio, {key: item})[key]
    print(
        json.dumps(
            asyncio.run(trial(audio / "start.wav", clip, item[1], launcher, route=route)),
            allow_nan=False,
        )
    )

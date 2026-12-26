"""Direct, bounded input to the disposable macOSWorld guest."""

import asyncio
import os

from .freefall_profile import LUNA, Screens, decisions, settings

KEYS = {
    "return": "return",
    "enter": "return",
    "esc": "esc",
    "escape": "esc",
    "cmd+a": "select",
    "cmd+c": "copy",
    "cmd+v": "paste",
    "cmd+o": "open",
    "cmd+shift+n": "folder",
    "cmd+,": "settings",
    "cmd+space": "spotlight",
    "delete": "delete",
    "backspace": "delete",
}


def command(cmd):
    a = cmd.args
    if cmd.verb == "press":
        return KEYS.get("+".join(a["keys"]))
    if cmd.verb == "type":
        return "text " + a["text"]
    if cmd.verb == "drag":
        return "drag " + " ".join(str(a[k]) for k in ("x1", "y1", "x2", "y2"))
    if cmd.verb == "scroll" and not a["dx"] and a["dy"]:
        verb = "down" if a["dy"] > 0 else "up"
    elif cmd.verb in ("double", "move"):
        verb = cmd.verb
    elif cmd.verb == "click":
        verb = {("left", 1): "click", ("left", 2): "double", ("right", 1): "right"}.get(
            (a["button"], a["count"])
        )
        if not verb:
            return None
    else:
        return None
    return f"{verb} {a['x']} {a['y']}"


async def drive(task, grab, send, focus, stats):
    from freefall.act.executor import Executor
    from freefall.act.quartz import DryRunBackend
    from freefall.brain import Brain, BrainConfig
    from freefall.capture.ring import FrameRing
    from freefall.clock import SessionClock
    from freefall.providers.openai_responses import OpenAIResponses
    from freefall.safety.gate import SafetyGate
    from freefall.safety.killswitch import KillSwitch

    cfg = settings()
    clock, ring, stop = SessionClock(), FrameRing(), KillSwitch()
    d = decisions()
    screens = Screens(grab, ring, clock, cfg)
    stats.update(capture=screens.stats, confirmations=[], unsupported=[])

    class GuestGate(SafetyGate):
        async def assess(self, cmd, frame=None, context="", **kw):
            if cmd.verb in ("press", "type"):
                target = await focus()
                if target and not kw.get("targets"):
                    kw.update(app=target["app"], targets=[target])
            return await super().assess(cmd, frame, context, **kw)

    async def confirm(cmd, v):
        field = await focus()
        ok = bool(
            field
            and field["app"] == "com.apple.calculator"
            and not v.force
            and command(cmd) in ("return", "select", "delete")
        )
        stats["confirmations"].append([cmd.verb, ok])
        return ok

    class GuestExecutor(Executor):
        async def _post_events(self, res):
            if res.command.verb == "wait":
                return await super()._post_events(res)
            wire = command(res.command)
            if not wire or stop.stopped or not await send(wire):
                stats["unsupported"].append(res.command.verb)
                res.error = "Unsupported guest operation"
                return
            await screens.sample()

    brain = Brain(
        provider=OpenAIResponses(LUNA, api_key=os.environ["OPENAI_API_KEY"]),
        decider=d,
        ring=ring,
        executor=GuestExecutor(DryRunBackend(), clock, stop, live=True),
        gate=GuestGate(d, live=True, confirm=confirm),
        clock=clock,
        killswitch=stop,
        config=BrainConfig(max_turns=25, max_seconds=100, max_tokens=cfg.max_tokens, dry_run=False),
        printer=lambda _: None,
    )
    async with screens.running():
        try:
            result = await asyncio.wait_for(brain.run(task), 105)
        except TimeoutError:
            return "timeout"
        if result.status == "error":
            from .freefall_profile import terminal_outcome

            return terminal_outcome(result.error or "")
        return result.status

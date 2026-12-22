"""Drive a disposable Mac login window through its pinned SSH connection."""

import asyncio
import base64
import io
import os
import secrets
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

import asyncvnc
from PIL import Image


# RFB 3.8 uses 2 for Bell and 3 for ServerCutText. asyncvnc 1.3.0
# reverses these, so a sequence of bells can block the next screenshot.
class Console(asyncvnc.Client):
    async def read(self):
        kind = (await self.reader.readexactly(1))[0]
        if kind == 2:
            return asyncvnc.UpdateType.BELL
        if kind == 3:
            await self.reader.readexactly(3)
            length = int.from_bytes(await self.reader.readexactly(4), "big")
            if length > 65536:
                raise ValueError("clipboard too large")
            await self.reader.readexactly(length)
            return asyncvnc.UpdateType.CLIPBOARD
        if kind != 0:
            raise ValueError("Unsupported update")
        await self.reader.readexactly(1)
        for _ in range(int.from_bytes(await self.reader.readexactly(2), "big")):
            await self.video.read()
        return asyncvnc.UpdateType.VIDEO

    async def perform(self, cmd):
        if cmd.startswith(("click ", "double ", "hover ")):
            action, x, y = cmd.split()
            self.mouse.move(int(x) * 2, int(y) * 2)
            if action != "hover":
                await asyncio.sleep(0.12)
                self.mouse.click()
                if action == "double":
                    self.mouse.click()
        elif cmd in ("text ec2-user", "text 000000"):
            value = self.trial_secret if cmd == "text 000000" else "ec2-user"
            for ch in value:
                self.keyboard.write(ch)
                await asyncio.sleep(0.07)
        elif cmd in ("esc", "return", "delete"):
            self.keyboard.press({"esc": "Escape", "return": "Return", "delete": "BackSpace"}[cmd])
        elif cmd == "select":
            self.keyboard.press("Super_L", "a")
        else:
            return False
        await self.drain()
        return True

    async def picture(self):
        pixels = await asyncio.wait_for(self.screenshot(), 15)
        if pixels.shape != (1536, 2048, 4):
            raise ValueError("Unexpected console resolution")
        buf = io.BytesIO()
        Image.fromarray(pixels).convert("RGB").resize((1024, 768)).save(buf, "JPEG", quality=70)
        return base64.b64encode(buf.getvalue()).decode()


@asynccontextmanager
async def session(guest, env):
    guest.reset()
    guest.call("""set -e
test "$(stat -f %Su /dev/console)" = admin
rmdir ~/.livestage-new-guest
if id ec2-user 2>/dev/null; then exit 1; fi""")
    helper = os.environ.get("LIVESTAGE_SCREEN_HELPER", str(Path.home() / ".ssh/livestage-screen-auth"))
    auth = subprocess.check_output([helper], env=env, timeout=8, text=True).rstrip("\n")
    proc = await asyncio.create_subprocess_exec(
        "/bin/sh",
        guest.ssh,
        "exec nc 127.0.0.1 5900",
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        client = await asyncio.wait_for(
            Console.create(proc.stdout, proc.stdin, username="admin", password=auth), 15
        )
        del auth
        await client.picture()
        client.trial_secret = secrets.token_hex(10)
        guest.call(
            """set -e
sudo -n sysadminctl -addUser ec2-user -fullName ec2-user -password - >/dev/null 2>&1
id -u ec2-user""",
            client.trial_secret + "\n",
            timeout=35,
        )
        guest.call(
            """osascript -e 'tell application "System Events" to keystroke "q" using {command down, shift down, option down}'"""
        )
        guest.console = client
        yield
    finally:
        proc.stdin.close()
        if proc.returncode is None:
            proc.terminate()
        await proc.wait()

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from livearena.batch import replay


class DisconnectTest(unittest.TestCase):
    def test_disconnect_after_activity_does_not_cache_partial_audio(self):
        async def interrupted():
            yield SimpleNamespace(kind="activity", active=True)
            raise ConnectionError("lost audio")

        self.check_failure(interrupted, ConnectionError)

    def test_key_crossing_the_error_limit_is_redacted(self):
        async def rejected():
            yield SimpleNamespace(kind="error", text="x" * 126 + "sensitive-test-token")

        message = self.check_failure(rejected, RuntimeError)
        self.assertNotIn("sensitive", message)
        self.assertIn("[redacted]", message)

    def check_failure(self, interrupted, error):
        backend = SimpleNamespace(
            connect=AsyncMock(), send_audio=AsyncMock(), events=interrupted, close=AsyncMock()
        )
        deps = {
            name: MagicMock()
            for name in (
                "pyarrow",
                "pyarrow.parquet",
                "soundfile",
                "freefall",
                "freefall.audio",
                "freefall.audio.sources",
                "freefall.live",
                "freefall.live.agent",
                "freefall.live.openai",
            )
        }
        samples = MagicMock(ndim=1)
        deps["soundfile"].read.return_value = samples, 24000
        deps["freefall.audio.sources"].resample.return_value = b""
        deps["freefall.live.openai"].OpenAIRealtimeBackend.return_value = backend
        sleep = asyncio.sleep
        with (
            patch.dict(sys.modules, deps),
            patch.dict("os.environ", OPENAI_API_KEY="sensitive-test-token"),
            patch("asyncio.sleep", lambda _: sleep(0)),
            tempfile.TemporaryDirectory() as tmp,
        ):
            from livearena.cekura import call

            path = Path(tmp) / "input.flac"
            path.touch()
            with self.assertRaises(error) as caught:
                replay({"trial": path}, tmp, "live", call, revision="test", workers=1)
            backend.close.assert_awaited_once()
            self.assertFalse((Path(tmp) / "trial.json").exists())
            return str(caught.exception)

import io
import unittest
import wave
from unittest.mock import AsyncMock, Mock

from services.discord_pcm import PCM_FRAME_BYTES, native_pcm_source
from services.voicevox import VoicevoxClient


def wav(frame_count=961, *, rate=48000, channels=2):
    f = io.BytesIO()
    with wave.open(f, "wb") as output:
        output.setframerate(rate)
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.writeframes(b"\x01\x02" * channels * frame_count)
    return f.getvalue()


class DiscordPcmTests(unittest.TestCase):
    def test_frame_alignment_preserves_all_samples(self):
        source = native_pcm_source(wav())
        self.assertIsNotNone(source)
        self.assertEqual(source.read(), b"\x01\x02" * 1920)
        self.assertEqual(source.read(), b"\x01\x02" * 2 + bytes(PCM_FRAME_BYTES - 4))
        self.assertEqual(source.read(), b"")
        source.cleanup()

    def test_legacy_empty_invalid_and_truncated_wav_use_fallback(self):
        for data in (wav(rate=24000), wav(channels=1), wav(0), wav()[:-4], b"not wav"):
            self.assertIsNone(native_pcm_source(data))


class VoicevoxFormatTests(unittest.IsolatedAsyncioTestCase):
    async def test_query_requests_native_pcm_without_affecting_speed_or_speaker(self):
        client = VoicevoxClient("http://engine", Mock())
        client.audio_query = AsyncMock(return_value={"speedScale": 1.0})
        client.synthesize = AsyncMock(return_value=b"wav")
        self.assertEqual(await client.tts("test", 3, 1.25), b"wav")
        client.synthesize.assert_awaited_once_with(
            {"speedScale": 1.25, "outputSamplingRate": 48000, "outputStereo": True}, 3
        )

"""Create a Discord PCM source from compatible WAV bytes without spawning FFmpeg."""

import io
import wave

import discord

SAMPLE_RATE = 48_000
CHANNELS = 2
SAMPLE_WIDTH_BYTES = 2
PCM_FRAME_BYTES = SAMPLE_RATE // 50 * CHANNELS * SAMPLE_WIDTH_BYTES
MAX_SAMPLE_FRAMES = 60 * SAMPLE_RATE


def native_pcm_source(wav_bytes: bytes) -> discord.PCMAudio | None:
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as audio:
            if (
                audio.getframerate() != SAMPLE_RATE
                or audio.getnchannels() != CHANNELS
                or audio.getsampwidth() != SAMPLE_WIDTH_BYTES
                or audio.getcomptype() != "NONE"
                or not 0 < audio.getnframes() <= MAX_SAMPLE_FRAMES
            ):
                return None
            data = audio.readframes(audio.getnframes())
            if len(data) != audio.getnframes() * CHANNELS * SAMPLE_WIDTH_BYTES:
                return None
    except (wave.Error, EOFError, ValueError):
        return None
    # discord.PCMAudio discards incomplete 20 ms frames. Pad only the tail.
    return discord.PCMAudio(io.BytesIO(data + bytes(-len(data) % PCM_FRAME_BYTES)))

"""
Minimal Deepgram Aura TTS plugin for livekit-agents 0.8.x.
Uses Deepgram's REST TTS API (same key as STT, free tier included).

Docs: https://developers.deepgram.com/docs/text-to-speech
"""

import asyncio
import uuid
import os

import httpx
from livekit import rtc
from livekit.agents import tts, utils
from livekit.agents.utils import aio
from livekit.agents import APIConnectOptions, DEFAULT_API_CONNECT_OPTIONS


DEEPGRAM_TTS_URL = "https://api.deepgram.com/v1/speak"
SAMPLE_RATE = 24000
NUM_CHANNELS = 1
BYTES_PER_SAMPLE = 2  # 16-bit PCM


class DeepgramTTSStream(tts.ChunkedStream):
    def __init__(self, *, tts_instance: "DeepgramTTS", input_text: str, conn_options: APIConnectOptions):
        super().__init__(tts=tts_instance, input_text=input_text, conn_options=conn_options)
        self._tts_instance = tts_instance

    async def _main_task(self) -> None:
        request_id = str(uuid.uuid4())

        params = {
            "model": self._tts_instance.model,
        }
        headers = {
            "Authorization": f"Token {self._tts_instance.api_key}",
            "Content-Type": "application/json",
            "Accept": "audio/linear16",  # raw PCM 16-bit little-endian
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            async with client.stream(
                "POST",
                DEEPGRAM_TTS_URL,
                params=params,
                headers=headers,
                json={"text": self._input_text},
            ) as resp:
                resp.raise_for_status()

                # Stream PCM chunks and emit them as AudioFrames
                buffer = bytearray()
                chunk_samples = SAMPLE_RATE // 10  # 100ms chunks
                chunk_bytes = chunk_samples * NUM_CHANNELS * BYTES_PER_SAMPLE

                async for raw in resp.aiter_bytes(chunk_size=chunk_bytes):
                    buffer.extend(raw)

                    while len(buffer) >= chunk_bytes:
                        frame_data = bytes(buffer[:chunk_bytes])
                        del buffer[:chunk_bytes]

                        audio_frame = rtc.AudioFrame(
                            data=frame_data,
                            sample_rate=SAMPLE_RATE,
                            num_channels=NUM_CHANNELS,
                            samples_per_channel=chunk_samples,
                        )
                        self._event_ch.send_nowait(
                            tts.SynthesizedAudio(
                                frame=audio_frame,
                                request_id=request_id,
                            )
                        )

                # Flush remaining buffer
                if buffer:
                    remaining_samples = len(buffer) // (NUM_CHANNELS * BYTES_PER_SAMPLE)
                    if remaining_samples > 0:
                        frame_data = bytes(buffer[: remaining_samples * NUM_CHANNELS * BYTES_PER_SAMPLE])
                        audio_frame = rtc.AudioFrame(
                            data=frame_data,
                            sample_rate=SAMPLE_RATE,
                            num_channels=NUM_CHANNELS,
                            samples_per_channel=remaining_samples,
                        )
                        self._event_ch.send_nowait(
                            tts.SynthesizedAudio(
                                frame=audio_frame,
                                request_id=request_id,
                                is_final=True,
                            )
                        )


class DeepgramTTS(tts.TTS):
    """
    Deepgram Aura TTS — uses the same DEEPGRAM_API_KEY as STT.
    Available voices: aura-asteria-en, aura-luna-en, aura-stella-en, aura-athena-en,
                      aura-hera-en, aura-orion-en, aura-arcas-en, aura-perseus-en,
                      aura-angus-en, aura-orpheus-en, aura-helios-en, aura-zeus-en
    """

    def __init__(
        self,
        *,
        model: str = "aura-asteria-en",
        api_key: str | None = None,
    ):
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=SAMPLE_RATE,
            num_channels=NUM_CHANNELS,
        )
        self.model = model
        self.api_key = api_key or os.environ.get("DEEPGRAM_API_KEY", "")
        if not self.api_key:
            raise ValueError("DEEPGRAM_API_KEY is required for DeepgramTTS")

    def synthesize(
        self,
        text: str,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> DeepgramTTSStream:
        return DeepgramTTSStream(
            tts_instance=self,
            input_text=text,
            conn_options=conn_options,
        )

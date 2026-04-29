"""
Evalyn LiveKit Voice Agent  (livekit-agents 1.x)

Run with:
    cd Evalyn/backend
    .venv/Scripts/python -m src.livekit_agent.agent dev

Required env vars:
    LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
    GROQ_API_KEY       — Whisper STT via Groq (free)
    DEEPGRAM_API_KEY   — Deepgram Aura TTS (free tier)
"""

import asyncio
import logging
import os
import uuid

import httpx
from dotenv import load_dotenv

from livekit.agents import (
    Agent,
    AgentSession,
    AutoSubscribe,
    JobContext,
    WorkerOptions,
    cli,
    llm,
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectOptions,
    NOT_GIVEN,
)
from livekit.plugins import openai as lk_openai, silero
from src.livekit_agent.deepgram_tts import DeepgramTTS

load_dotenv()

logger = logging.getLogger("evalyn-agent")

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:2024")


# ---------------------------------------------------------------------------
# Custom LLM: bridges LiveKit audio pipeline → existing LangGraph /chat endpoint
# ---------------------------------------------------------------------------

class InterviewLLMStream(llm.LLMStream):
    """Streams a single AI reply from the interview backend."""

    def __init__(self, interview_token: str, *, llm_instance, chat_ctx, tools, conn_options):
        super().__init__(llm_instance, chat_ctx=chat_ctx, tools=tools, conn_options=conn_options)
        self._token = interview_token

    async def _run(self) -> None:
        # Find the last user message
        user_text = ""
        for item in reversed(self._chat_ctx.items):
            msg = getattr(item, "message", item) if hasattr(item, "message") else item
            role = getattr(msg, "role", None)
            if role == "user":
                content = getattr(msg, "content", "")
                if isinstance(content, list):
                    user_text = " ".join(
                        c if isinstance(c, str) else getattr(c, "text", "")
                        for c in content
                    )
                else:
                    user_text = str(content)
                break

        if not user_text:
            return

        ai_reply = "I'm having trouble processing that. Could you repeat?"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{BACKEND_URL}/api/v1/interviews/{self._token}/chat",
                    json={"message": user_text},
                )
                resp.raise_for_status()
                data = resp.json()
                ai_reply = data.get("reply", ai_reply)

                if data.get("status") in ("CODING", "COMPLETED"):
                    ai_reply += " Please proceed to the coding challenge now."

        except Exception as exc:
            logger.error("Backend call failed: %s", exc)

        self._event_ch.send_nowait(
            llm.ChatChunk(
                id=str(uuid.uuid4()),
                delta=llm.ChoiceDelta(role="assistant", content=ai_reply),
            )
        )


class InterviewBridgeLLM(llm.LLM):
    """Routes voice transcript to the LangGraph-powered interview backend."""

    def __init__(self, interview_token: str):
        super().__init__()
        self._token = interview_token

    def chat(
        self,
        *,
        chat_ctx: llm.ChatContext,
        tools=NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls=NOT_GIVEN,
        tool_choice=NOT_GIVEN,
        extra_kwargs=NOT_GIVEN,
    ) -> llm.LLMStream:
        resolved_tools = [] if tools is NOT_GIVEN else (tools or [])
        return InterviewLLMStream(
            self._token,
            llm_instance=self,
            chat_ctx=chat_ctx,
            tools=resolved_tools,
            conn_options=conn_options,
        )


# ---------------------------------------------------------------------------
# Agent entrypoint
# ---------------------------------------------------------------------------

async def entrypoint(ctx: JobContext):
    """Called by LiveKit for each new interview room."""

    room_name = ctx.room.name
    interview_token = room_name.removeprefix("interview-")
    logger.info("Agent joining room '%s' (token: %s)", room_name, interview_token)

    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

    session = AgentSession(
        vad=silero.VAD.load(),
        stt=lk_openai.STT(
            base_url="https://api.groq.com/openai/v1",
            api_key=os.environ.get("GROQ_API_KEY", ""),
            model="whisper-large-v3-turbo",
        ),
        llm=InterviewBridgeLLM(interview_token),
        tts=DeepgramTTS(model="aura-asteria-en"),
    )

    await session.start(
        agent=Agent(
            instructions=(
                "You are Evalyn, an AI technical interviewer. "
                "Conduct a professional voice interview. "
                "Keep responses concise and clear for voice delivery."
            )
        ),
        room=ctx.room,
    )

    await asyncio.sleep_forever()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name="evalyn-interviewer",
        )
    )

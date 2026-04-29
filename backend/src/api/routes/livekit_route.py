import time
import jwt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.db.session import get_db
from src.api.services.interview_service import InterviewService
from src.api.core.config import settings

router = APIRouter()


def _make_livekit_token(room: str, identity: str, name: str) -> str:
    """Build a LiveKit access token using pyjwt (no livekit-api dependency)."""
    now = int(time.time())
    payload = {
        "iss": settings.LIVEKIT_API_KEY,
        "sub": identity,
        "name": name,
        "nbf": now,
        "exp": now + 6 * 3600,
        "video": {
            "roomJoin": True,
            "room": room,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    return jwt.encode(payload, settings.LIVEKIT_API_SECRET, algorithm="HS256")


@router.post("/{token}/livekit-token")
async def get_livekit_token(token: str, db: AsyncSession = Depends(get_db)):
    """Generate a LiveKit access token for a candidate to join their interview room."""
    service = InterviewService(db)
    session = await service.get_session_by_token(token)
    if not session:
        raise HTTPException(status_code=404, detail="Interview session not found")

    if not settings.LIVEKIT_API_KEY or not settings.LIVEKIT_API_SECRET:
        raise HTTPException(status_code=503, detail="LiveKit is not configured on the server")

    room_name = f"interview-{token}"
    identity = f"candidate-{token}"

    return {
        "token": _make_livekit_token(room_name, identity, "Candidate"),
        "room": room_name,
        "url": settings.LIVEKIT_URL,
    }

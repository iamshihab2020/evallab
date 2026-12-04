from fastapi import APIRouter

from src.config import settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str | bool]:
    # auth_required / public_read let the frontend show a read-only state
    # without holding a key. Neither reveals the key itself.
    return {
        "status": "ok",
        "version": "1.0.0",
        "auth_required": bool(settings.EVALLAB_API_KEY),
        "public_read": settings.EVALLAB_PUBLIC_READ,
    }

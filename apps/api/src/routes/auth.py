"""Lets the frontend test an owner key before storing it for the session."""

from fastapi import APIRouter, Depends, Response, status

from src.deps import verify_api_key

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(verify_api_key)])


@router.post("/check", status_code=status.HTTP_204_NO_CONTENT)
async def check_owner_key() -> Response:
    """204 when the X-API-Key header is the owner key (or no key is configured)."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)

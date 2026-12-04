import secrets

from fastapi import Header, HTTPException, Request, status

from src.config import settings

# Methods that only read. With EVALLAB_PUBLIC_READ on, these need no key.
# No GET route writes data or calls a model, so this one rule covers both.
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def key_matches(candidate: str | None) -> bool:
    """Constant-time check of a presented key against the owner key."""
    if candidate is None:
        return False
    return secrets.compare_digest(candidate.encode(), settings.EVALLAB_API_KEY.encode())


async def verify_api_key(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    if not settings.EVALLAB_API_KEY:
        return
    if settings.EVALLAB_PUBLIC_READ and request.method in READ_METHODS:
        return
    if not key_matches(x_api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This action needs the owner key (X-API-Key header).",
        )


def check_auth_settings() -> None:
    """Refuse to start a public-read API that has no owner key.

    Without a key the check above is a no-op, so public read plus an empty key
    would leave every write open. That is fine on a laptop and never on a host.
    """
    if settings.EVALLAB_PUBLIC_READ and not settings.EVALLAB_API_KEY:
        raise RuntimeError(
            "EVALLAB_PUBLIC_READ is on but EVALLAB_API_KEY is empty. Set an owner key."
        )

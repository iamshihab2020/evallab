"""Endpoint keys held in memory for the length of one run, never stored.

The route puts a run's endpoint here before the run starts; the runner reads it
and drops it in a ``finally``, so the key is gone after success, failure or an
exception. A restart loses every key, and the run's retry asks for it again.

This module is process memory. It breaks if runs move to a separate worker.
"""

from __future__ import annotations

from uuid import UUID

from .endpoints import Endpoint

_held: dict[UUID, Endpoint] = {}


def put(run_id: UUID, endpoint: Endpoint) -> None:
    _held[run_id] = endpoint


def get(run_id: UUID) -> Endpoint | None:
    return _held.get(run_id)


def drop(run_id: UUID) -> None:
    _held.pop(run_id, None)


def held() -> int:
    """How many keys are held now. For tests and the health of the process."""
    return len(_held)

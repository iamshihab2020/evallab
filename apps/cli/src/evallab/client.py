"""HTTP calls to an EvalLab server.

The owner key travels in the ``X-API-Key`` header and nowhere else: it is never
part of a message this module raises, so it cannot reach the terminal or a CI
log. A refused key is reported by the name of the variable that held it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import httpx

KEY_VARIABLE = "EVALLAB_API_KEY"

# Each request may wait this long. A free-tier host waking from sleep can hold
# the first connection for most of a minute.
REQUEST_TIMEOUT = 60.0
WAKE_POLL_SECONDS = 5.0


class EvalLabError(Exception):
    """A server, network or file problem the person running the tool must look at."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _detail(resp: httpx.Response) -> str:
    """The server's own explanation: FastAPI puts it in ``detail``."""
    try:
        body = resp.json()
    except ValueError:
        return resp.text.strip()[:300] or resp.reason_phrase
    detail = body.get("detail", body) if isinstance(body, dict) else body
    if isinstance(detail, list):
        # A validation error: one entry per field.
        return "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail)
    return str(detail)


class Client:
    def __init__(
        self,
        base_url: str,
        api_key: str | None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._has_key = bool(api_key)
        headers = {"X-API-Key": api_key} if api_key else {}
        self._http = httpx.Client(
            base_url=self.base_url + "/api/v1",
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def get(self, path: str) -> Any:
        return self._send("GET", path)

    def post_json(self, path: str, body: Mapping[str, Any] | None = None) -> Any:
        return self._send("POST", path, json=body)

    def post_form(
        self, path: str, data: Mapping[str, str], files: Mapping[str, tuple[str, bytes]]
    ) -> Any:
        return self._send("POST", path, data=data, files=files)

    def _send(self, method: str, path: str, **kwargs: Any) -> Any:
        where = f"{method} {path}"
        try:
            resp = self._http.request(method, path, **kwargs)
        except httpx.TimeoutException as e:
            raise EvalLabError(f"{where}: the server did not answer in time.") from e
        except httpx.HTTPError as e:
            raise EvalLabError(f"{where}: could not reach {self.base_url} ({e}).") from e
        if resp.status_code == 401:
            message = (
                f"The server refused the key in {KEY_VARIABLE}."
                if self._has_key
                else f"The server needs the owner key. Set {KEY_VARIABLE}."
            )
            raise EvalLabError(message, status=401)
        if resp.status_code >= 400:
            raise EvalLabError(
                f"{where} -> {resp.status_code}: {_detail(resp)}", status=resp.status_code
            )
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError as e:
            raise EvalLabError(f"{where}: the answer was not JSON. Is the URL right?") from e

    def wait_until_awake(
        self,
        timeout: float,
        *,
        sleep: Callable[[float], None],
        clock: Callable[[], float],
        notify: Callable[[str], None],
    ) -> dict[str, Any]:
        """Call ``/health`` until it answers.

        Network errors and 5xx mean the host is still waking, so they are
        retried until ``timeout``. A 4xx means the URL is wrong; that fails at once.
        """
        deadline = clock() + timeout
        told = False
        while True:
            try:
                health: dict[str, Any] = self.get("/health")
                return health
            except EvalLabError as e:
                if e.status is not None and e.status < 500:
                    raise EvalLabError(
                        f"{self.base_url} answered /api/v1/health with {e.status}. "
                        "Is it an EvalLab API address?",
                        status=e.status,
                    ) from e
                last = e
            if clock() >= deadline:
                raise EvalLabError(
                    f"{self.base_url} did not answer within {timeout:.0f} seconds. "
                    f"Last error: {last}"
                )
            if not told:
                notify("Waiting for the server to wake up (a free-tier host can take a minute)...")
                told = True
            sleep(WAKE_POLL_SECONDS)

"""ASGI middleware: request IDs, access logs, body-size limit, last-resort errors.

Written as plain ASGI (not BaseHTTPMiddleware) so it can stop a request body
mid-stream and so the request ID set here is the one every handler and log
line sees (edgecase A-07).
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.utils.logging import set_request_id

log = logging.getLogger(__name__)

REQUEST_ID_HEADER = "x-request-id"
# A caller-supplied request ID is reused only if it looks like an ID, so it cannot
# inject text into logs or headers.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class BodyTooLarge(HTTPException):
    """413. An HTTPException, so FastAPI's body parser re-raises it instead of
    turning it into a generic 400, and the app's error handler formats it."""

    def __init__(self, limit: int) -> None:
        super().__init__(413, f"Request body is larger than {limit} bytes.")


def error_body(error: str, message: str, request_id: str, **extra: Any) -> bytes:
    payload = {"error": error, "message": message, "request_id": request_id, **extra}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        supplied = headers.get(REQUEST_ID_HEADER, "")
        request_id = set_request_id(supplied if _VALID_REQUEST_ID.match(supplied) else None)
        scope.setdefault("state", {})["request_id"] = request_id

        started = time.monotonic()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                raw = list(message.get("headers", []))
                raw.append((REQUEST_ID_HEADER.encode(), request_id.encode()))
                message = {**message, "headers": raw}
            await send(message)

        # Body-size limit (A-05): reject on the declared length, and also count the
        # bytes actually received, for chunked bodies with no Content-Length.
        declared = headers.get("content-length", "")
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body_bytes:
                    raise BodyTooLarge(self.max_body_bytes)
            return message

        try:
            if declared.isdigit() and int(declared) > self.max_body_bytes:
                raise BodyTooLarge(self.max_body_bytes)
            await self.app(scope, limited_receive, send_with_id)
        except BodyTooLarge as exc:
            status = 413
            if not response_started:
                await _send_json(
                    send_with_id,
                    413,
                    error_body(
                        "body_too_large",
                        str(exc.detail),
                        request_id,
                    ),
                )
        except Exception:  # A-06: generic 500; the stack trace goes to the log only
            status = 500
            log.exception("unhandled error")
            if not response_started:
                await _send_json(
                    send_with_id,
                    500,
                    error_body(
                        "internal_error",
                        "Something went wrong. Please try again.",
                        request_id,
                    ),
                )
        finally:
            log.info(
                "request finished",
                extra={
                    "fields": {
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status": status,
                        "latency_ms": round((time.monotonic() - started) * 1000),
                    }
                },
            )


async def _send_json(send: Send, status: int, body: bytes) -> None:
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})

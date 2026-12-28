import logging
from time import perf_counter
from uuid import uuid4

from fastapi import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id_var, user_id_var

request_logger = logging.getLogger("app.request")


class _BodyTooLargeError(HTTPException):
    """Raised when a streaming request body exceeds the configured limit."""

    def __init__(self, max_body_bytes: int) -> None:
        super().__init__(
            status_code=413,
            detail=(
                f"Request body exceeds maximum allowed size of "
                f"{max_body_bytes} bytes."
            ),
        )


class RequestBodySizeLimitMiddleware:
    """Pure ASGI middleware rejecting HTTP request bodies above max_body_bytes."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        for header_name, header_value in scope.get("headers", ()):
            if header_name.lower() == b"content-length":
                try:
                    content_length = int(header_value.decode("ascii"))
                except (UnicodeDecodeError, ValueError):
                    await self._send_json(
                        scope, receive, send, 400, "Invalid Content-Length header."
                    )
                    return
                if content_length < 0:
                    await self._send_json(
                        scope, receive, send, 400, "Invalid Content-Length header."
                    )
                    return
                if content_length > self.max_body_bytes:
                    await self._send_too_large(scope, receive, send)
                    return
                break

        bytes_received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal bytes_received
            message = await receive()
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                bytes_received += len(chunk)
                if bytes_received > self.max_body_bytes:
                    raise _BodyTooLargeError(self.max_body_bytes)
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _BodyTooLargeError:
            if not response_started:
                await self._send_too_large(scope, receive, send)

    async def _send_too_large(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._send_json(
            scope,
            receive,
            send,
            413,
            f"Request body exceeds maximum allowed size of {self.max_body_bytes} bytes.",
        )

    @staticmethod
    async def _send_json(
        scope: Scope,
        receive: Receive,
        send: Send,
        status_code: int,
        detail: str,
    ) -> None:
        response = JSONResponse(status_code=status_code, content={"detail": detail})
        await response(scope, receive, send)


class RequestLoggingMiddleware:
    """Log one structured request outcome without logging request contents."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        request_id = self._request_id(scope)
        scope.setdefault("state", {})["request_id"] = request_id
        request_id_token = request_id_var.set(request_id)
        user_id_token = user_id_var.set(None)

        status_code = 500
        response_started = False

        async def tracked_send(message: Message) -> None:
            nonlocal response_started, status_code
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message.get("status", 500))
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            request_logger.exception(
                "Request failed before a response: %s %s",
                scope.get("method", "UNKNOWN"),
                scope.get("path", ""),
                extra={"request_id": request_id},
            )
            raise
        finally:
            duration_ms = (perf_counter() - started) * 1000
            user_id = scope.get("state", {}).get("user_id")
            level = (
                logging.ERROR
                if status_code >= 500
                else logging.WARNING if status_code in (401, 403, 413) else logging.INFO
            )
            request_logger.log(
                level,
                "HTTP request completed: %s %s -> %s (%.2f ms)",
                scope.get("method", "UNKNOWN"),
                scope.get("path", ""),
                status_code,
                duration_ms,
                extra={
                    "request_id": request_id,
                    "user_id": str(user_id) if user_id is not None else None,
                    "response_started": response_started,
                },
            )
            request_id_var.reset(request_id_token)
            user_id_var.reset(user_id_token)

    @staticmethod
    def _request_id(scope: Scope) -> str:
        for name, value in scope.get("headers", ()):
            if name.lower() == b"x-request-id":
                try:
                    candidate = value.decode("ascii").strip()
                except UnicodeDecodeError:
                    break
                if (
                    candidate
                    and len(candidate) <= 128
                    and all(char.isalnum() or char in "-_." for char in candidate)
                ):
                    return candidate
                break
        return str(uuid4())

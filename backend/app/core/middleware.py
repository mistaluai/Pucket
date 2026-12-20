from fastapi import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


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

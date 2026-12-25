"""Rules for every request to the panel and its API: headers of answers and the size of bodies."""

import asyncio
import mimetypes
from collections.abc import Callable
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.fleet.router import logged_in
from app.fleet.service import MAX_FIRMWARE, FleetError

WEB_DIR = Path(__file__).parent / "web"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; form-action 'self'; base-uri 'none'; "
    "frame-ancestors 'none'"
)
MAX_BODY = 64 * 1024
MAX_FIRMWARE_BODY = MAX_FIRMWARE * 4 // 3 + MAX_BODY  # the image in base64 and the other fields
READ_TIMEOUT = 60

mimetypes.add_type("font/woff2", ".woff2")  # Python 3.13 does not know it
panel_files = StaticFiles(directory=WEB_DIR, html=True)


class Guard:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
                headers["Content-Security-Policy"] = CSP
                # The browser asks for files of the panel again, or an update would leave old scripts in it.
                headers.setdefault("Cache-Control", "no-store" if path.startswith("/api/") else "no-cache")
            await send(message)

        async def answer(status: int, code: str) -> None:
            await JSONResponse({"error": code}, status)(scope, receive, send_with_headers)

        try:
            limit = MAX_BODY
            if path == "/api/ota/releases" and scope["method"] == "POST":
                # FastAPI reads the body before it checks the login: a stranger must not make it hold 6 MB.
                try:
                    await logged_in(Request(scope))
                except FleetError as error:
                    await answer(error.status, str(error))
                    return
                limit = MAX_FIRMWARE_BODY
            await self.app(scope, _limited(scope, receive, limit, lambda: started), send_with_headers)
        except ClientDisconnect:
            pass  # A cab lost its signal in the middle of a request: nobody to answer, nothing to repair.
        except Exception:
            # The framework answers outside of this class, so its answer would have no headers.
            if not started:
                await answer(500, "internal_error")
            raise


def _limited(scope: Scope, receive: Receive, limit: int, started: Callable[[], bool]) -> Receive:
    """`receive` that refuses a body that is too large or too slow."""
    length = Headers(scope=scope).get("content-length", "")
    too_large = length.isdecimal() and int(length) > limit
    received, complete, deadline = 0, False, asyncio.get_running_loop().time() + READ_TIMEOUT

    # HTTPException, because FastAPI turns any other one raised while it reads a body into its own answer.
    async def limited() -> Message:
        nonlocal received, complete
        # Nobody needs the body any more: the server only waits here for the client to leave.
        if complete or started():
            return await receive()
        if too_large:
            raise HTTPException(413, "payload_too_large")
        try:
            async with asyncio.timeout_at(deadline):
                message = await receive()
        except TimeoutError:
            if started():
                return await receive()
            raise HTTPException(408, "request_timeout", headers={"Connection": "close"}) from None
        received += len(message.get("body", b""))
        complete = not message.get("more_body", False)
        if received > limit and not started():
            raise HTTPException(413, "payload_too_large")
        return message

    return limited

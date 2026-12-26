"""Serve a bot over HTTP: GET /v1/info, GET /healthz, POST /v1/act.

A bot is either a function `act(obs) -> action` or an object with `choose_trump(obs)` and
`choose_card(obs)` (and optional `name`, `version`, `deterministic` attributes).
"""
from __future__ import annotations

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

from pydantic import ValidationError

from .protocol import ActRequest, ActResponse, InfoResponse

log = logging.getLogger("jass_sdk")

Handler = Callable[[str, str, bytes], "tuple[int, dict[str, Any]]"]


def as_act(bot: Any) -> Callable[[ActRequest], Any]:
    """Normalise a bot (function or object) into one `act(obs)` callable."""
    if hasattr(bot, "choose_trump") and hasattr(bot, "choose_card"):
        return lambda obs: bot.choose_trump(obs) if obs.decision == "trump" else bot.choose_card(obs)
    if hasattr(bot, "act"):
        return bot.act
    if callable(bot):
        return bot
    raise TypeError("a bot is a function act(obs) or an object with choose_trump/choose_card")


def make_handler(bot: Any, name: str | None = None, version: str | None = None,
                 deterministic: bool | None = None, max_concurrency: int | None = None) -> Handler:
    """Pure request handler (method, path, body) -> (status, json body); the HTTP server wraps it.
    `max_concurrency`: requests the bot answers at once at full speed (the runner never sends more)."""
    act = as_act(bot)
    info = InfoResponse(
        name=name or getattr(bot, "name", None) or getattr(bot, "__name__", "bot"),
        version=version or str(getattr(bot, "version", "0")),
        deterministic=bool(deterministic if deterministic is not None else getattr(bot, "deterministic", False)),
        max_concurrency=max_concurrency or getattr(bot, "max_concurrency", None),
    ).model_dump(exclude_none=True)

    def handle(method: str, path: str, body: bytes) -> tuple[int, dict[str, Any]]:
        if method == "GET" and path == "/v1/info":
            return 200, info
        if method == "GET" and path == "/healthz":
            return 200, {"ok": True}
        if method == "POST" and path == "/v1/act":
            try:
                obs = ActRequest.model_validate_json(body)
            except ValidationError as e:
                return 400, {"error": e.errors(include_url=False, include_context=False, include_input=False)}
            try:
                result = act(obs)
                resp = result if isinstance(result, ActResponse) else ActResponse(action=result)
            except Exception as e:  # the bot's own bug: report it, keep serving
                log.exception("bot failed")
                return 500, {"error": f"{type(e).__name__}: {e}"}
            return 200, resp.model_dump(exclude_none=True)
        return 404, {"error": f"no route {method} {path}"}

    return handle


def make_server(bot: Any, host: str = "127.0.0.1", port: int = 8080, **info: Any) -> ThreadingHTTPServer:
    handle = make_handler(bot, **info)

    class _Req(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _reply(self, method: str) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            status, body = handle(method, self.path.split("?")[0], self.rfile.read(n) if n else b"")
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            self._reply("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._reply("POST")

        def log_message(self, *args: Any) -> None:
            pass

    class _Server(ThreadingHTTPServer):
        request_queue_size = 128  # listen backlog (default 5): bursts of new connections are queued, not refused

    return _Server((host, port), _Req)


def serve(bot: Any, host: str = "0.0.0.0", port: int = 8080, **info: Any) -> None:
    """Blocking server; listens on `port` (use $PORT in containers)."""
    server = make_server(bot, host, port, **info)
    log.info("serving on %s:%s", host, server.server_address[1])
    server.serve_forever()

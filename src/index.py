"""Tech Week API — WSGI entry point for Vercel."""

from __future__ import annotations

import json

from .techweek.routes import dispatch
from .mcp import handle_mcp

_SCALAR_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Tech Week API</title>
  </head>
  <body>
    <script id="api-reference" data-url="/openapi.json"></script>
    <script src="https://cdn.jsdelivr.net/npm/@scalar/api-reference"></script>
  </body>
</html>"""

_OPENAPI = {
    "openapi": "3.1.0",
    "info": {"title": "Tech Week API", "version": "1.0.0", "description": "Browse Tech Week events for NYC and Boston."},
    "servers": [{"url": "https://mcp.techweek.shubhthorat.com"}],
    "paths": {
        "/api/techweek/{city}/events": {
            "get": {
                "summary": "List / search events",
                "parameters": [
                    {"name": "city", "in": "path", "required": True, "schema": {"type": "string", "enum": ["nyc", "boston"]}},
                    {"name": "date", "in": "query", "schema": {"type": "string"}},
                    {"name": "keyword", "in": "query", "schema": {"type": "string"}},
                    {"name": "tag", "in": "query", "schema": {"type": "string"}},
                    {"name": "host", "in": "query", "schema": {"type": "string"}},
                    {"name": "time_of_day", "in": "query", "schema": {"type": "string"}},
                    {"name": "invite_only", "in": "query", "schema": {"type": "string"}},
                    {"name": "rsvp_platform", "in": "query", "schema": {"type": "string"}},
                    {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 50}},
                ],
                "responses": {"200": {"description": "Event list"}},
            }
        },
        "/api/techweek/{city}/event": {
            "get": {
                "summary": "Event detail by numeric ID",
                "parameters": [
                    {"name": "city", "in": "path", "required": True, "schema": {"type": "string"}},
                    {"name": "id", "in": "query", "required": True, "schema": {"type": "integer"}},
                ],
                "responses": {"200": {"description": "Event detail"}},
            }
        },
        "/api/techweek/{city}/dates": {
            "get": {
                "summary": "Event dates + count per day",
                "parameters": [
                    {"name": "city", "in": "path", "required": True, "schema": {"type": "string"}},
                ],
                "responses": {"200": {"description": "Dates list"}},
            }
        },
    },
}


def _json(start_response, status: str, body: dict):
    data = json.dumps(body).encode()
    start_response(status, [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(data))),
        ("Access-Control-Allow-Origin", "*"),
    ])
    return [data]


def _html(start_response, html: str):
    raw = html.encode("utf-8")
    start_response("200 OK", [
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(raw))),
        ("Cache-Control", "no-store"),
    ])
    return [raw]


def app(environ, start_response):
    method = environ.get("REQUEST_METHOD", "GET")
    path = environ.get("PATH_INFO", "/")

    if method == "OPTIONS":
        start_response("204 No Content", [
            ("Access-Control-Allow-Origin", "*"),
            ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
            ("Access-Control-Allow-Headers", "Content-Type"),
            ("Content-Length", "0"),
        ])
        return [b""]

    if method == "POST" and path in ("/", "/mcp"):
        try:
            body_len = int(environ.get("CONTENT_LENGTH") or 0)
            body_bytes = environ["wsgi.input"].read(body_len) if body_len else b""
        except Exception:
            body_bytes = b""
        status_code, response = handle_mcp(body_bytes)
        if response is None:
            start_response("202 Accepted", [("Content-Length", "0"), ("Access-Control-Allow-Origin", "*")])
            return [b""]
        data = json.dumps(response).encode()
        start_response(f"{status_code} OK", [
            ("Content-Type", "application/json"),
            ("Content-Length", str(len(data))),
            ("Access-Control-Allow-Origin", "*"),
        ])
        return [data]

    if method == "GET" and path in ("/", "/docs"):
        return _html(start_response, _SCALAR_HTML)

    if method == "GET" and path == "/openapi.json":
        return _json(start_response, "200 OK", _OPENAPI)

    if method == "GET" and path == "/api/health":
        return _json(start_response, "200 OK", {"status": "ok", "service": "tech-week"})

    if path.startswith("/api/techweek"):
        status, body = dispatch(method, path, environ)
        return _json(start_response, status, body)

    return _json(start_response, "404 Not Found", {"error": "not found"})

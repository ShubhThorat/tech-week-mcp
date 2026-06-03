"""MCP Streamable HTTP transport for the Tech Week API."""

from __future__ import annotations

import json
from io import BytesIO
from urllib.parse import urlencode

from .techweek.routes import dispatch

PROTOCOL_VERSION = "2025-03-26"
SERVER_NAME = "tech-week"
SERVER_VERSION = "1.0.0"

TOOLS = [
    {
        "name": "techweek_events",
        "description": (
            "List Tech Week events for a city (nyc or boston). "
            "Filter by date, keyword, topic tag, host name, time of day, invite-only status, or RSVP platform."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "enum": ["nyc", "boston"], "description": "City slug (default: nyc)"},
                "date": {"type": "string", "description": "Filter by date YYYY-MM-DD"},
                "keyword": {"type": "string", "description": "Search in event name, company, or location"},
                "tag": {"type": "string", "description": "Filter by topic tag label (e.g. 'AI', 'Founders', 'GTM')"},
                "host": {"type": "string", "description": "Filter by host/company name (partial match)"},
                "time_of_day": {"type": "string", "enum": ["Morning", "Afternoon", "Evening", "Night"]},
                "invite_only": {"type": "boolean", "description": "Pass false to exclude invite-only events"},
                "rsvp_platform": {"type": "string", "enum": ["partiful", "luma", "eventbrite", "other"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "description": "Max results (default 50)"},
                "timeout": {"type": "integer", "minimum": 5, "maximum": 120},
            },
        },
    },
    {
        "name": "techweek_event_detail",
        "description": "Get full details for a specific Tech Week event by its numeric ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "enum": ["nyc", "boston"], "description": "City slug (default: nyc)"},
                "event_id": {"type": "integer", "description": "Numeric event ID from techweek_events"},
                "timeout": {"type": "integer", "minimum": 5, "maximum": 120},
            },
            "required": ["event_id"],
        },
    },
    {
        "name": "techweek_dates",
        "description": "List all event dates for a city with event count per day.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "enum": ["nyc", "boston"], "description": "City slug (default: nyc)"},
                "timeout": {"type": "integer", "minimum": 5, "maximum": 120},
            },
        },
    },
]


def _call_tool(name: str, args: dict) -> dict:
    timeout = args.get("timeout", 30)
    city = args.get("city", "nyc")

    if name == "techweek_events":
        path = f"/api/techweek/{city}/events"
        params: dict = {"timeout": timeout}
        for k in ("date", "keyword", "tag", "host", "time_of_day", "rsvp_platform", "limit"):
            if args.get(k) is not None:
                params[k] = args[k]
        if args.get("invite_only") is False:
            params["invite_only"] = "false"
        qs = urlencode(params)

    elif name == "techweek_event_detail":
        path = f"/api/techweek/{city}/event"
        qs = urlencode({"id": args.get("event_id", ""), "timeout": timeout})

    elif name == "techweek_dates":
        path = f"/api/techweek/{city}/dates"
        qs = urlencode({"timeout": timeout})

    else:
        return {"error": f"unknown tool: {name}"}

    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": path,
        "QUERY_STRING": qs,
        "wsgi.input": BytesIO(b""),
    }
    _status, body = dispatch("GET", path, environ)
    return body


def handle_mcp(body_bytes: bytes) -> tuple[int, dict | None]:
    try:
        msg = json.loads(body_bytes)
    except (json.JSONDecodeError, ValueError):
        return (400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})

    msg_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    if msg_id is None:
        return (202, None)

    if method == "initialize":
        return (200, {
            "jsonrpc": "2.0", "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        })

    if method == "ping":
        return (200, {"jsonrpc": "2.0", "id": msg_id, "result": {}})

    if method == "tools/list":
        return (200, {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}})

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        result = _call_tool(tool_name, arguments)
        return (200, {
            "jsonrpc": "2.0", "id": msg_id,
            "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]},
        })

    return (200, {
        "jsonrpc": "2.0", "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    })

"""WSGI route dispatcher for /api/techweek/*"""

from __future__ import annotations

from urllib.parse import parse_qs

from .sdk import VALID_CITIES, fetch_dates, fetch_event_detail, fetch_events


def _qs(environ) -> dict:
    return parse_qs(environ.get("QUERY_STRING") or "", keep_blank_values=False)


def _first(qs: dict, key: str, default=None):
    v = qs.get(key)
    return v[0] if v else default


def _int(qs: dict, key: str, default: int, *, min_v=1, max_v=200) -> int:
    raw = _first(qs, key)
    if raw is None:
        return default
    try:
        n = int(raw)
    except ValueError:
        return default
    return max(min_v, min(max_v, n))


def _timeout(qs: dict) -> int:
    return _int(qs, "timeout", 30, min_v=5, max_v=120)


def dispatch(method: str, path: str, environ) -> tuple[str, dict]:
    rest = path[len("/api/techweek"):].strip("/")
    parts = [p for p in rest.split("/") if p]
    qs = _qs(environ)
    timeout = _timeout(qs)

    if method != "GET":
        return ("405 Method Not Allowed", {"error": "only GET is supported"})

    if not parts:
        return (
            "400 Bad Request",
            {
                "error": "missing subpath",
                "hint": "try /api/techweek/events, /api/techweek/{city}/events, /api/techweek/{city}/event?id=..., /api/techweek/{city}/dates",
                "valid_cities": sorted(VALID_CITIES),
            },
        )

    # Resolve city: /api/techweek/{city}/... or /api/techweek/events?city=...
    if parts[0] in VALID_CITIES:
        city = parts[0]
        sub = parts[1] if len(parts) > 1 else "events"
    else:
        city = _first(qs, "city", "nyc")
        sub = parts[0]

    if city not in VALID_CITIES:
        return ("400 Bad Request", {"error": f"invalid city '{city}'", "valid_cities": sorted(VALID_CITIES)})

    try:
        if sub == "events":
            invite_only_raw = _first(qs, "invite_only")
            invite_only = None if invite_only_raw is None else invite_only_raw.lower() != "false"
            data = fetch_events(
                city,
                date=_first(qs, "date"),
                keyword=_first(qs, "keyword"),
                tag=_first(qs, "tag"),
                host=_first(qs, "host"),
                time_of_day=_first(qs, "time_of_day"),
                invite_only=invite_only,
                rsvp_platform=_first(qs, "rsvp_platform"),
                limit=_int(qs, "limit", 50, min_v=1, max_v=200),
                timeout=timeout,
            )
            return ("200 OK", {"ok": True, "data": data})

        if sub == "event":
            raw_id = _first(qs, "id") or ""
            if not raw_id:
                return ("400 Bad Request", {"error": "pass id= (numeric event id)"})
            try:
                event_id = int(raw_id)
            except ValueError:
                return ("400 Bad Request", {"error": "id must be an integer"})
            event = fetch_event_detail(city, event_id, timeout=timeout)
            if event is None:
                return ("404 Not Found", {"ok": False, "error": f"event {event_id} not found in {city}"})
            return ("200 OK", {"ok": True, "data": event})

        if sub == "dates":
            data = fetch_dates(city, timeout=timeout)
            return ("200 OK", {"ok": True, "data": data})

        return ("404 Not Found", {"error": f"unknown subpath '{sub}'"})

    except Exception as exc:  # noqa: BLE001
        return ("500 Internal Server Error", {"ok": False, "error": str(exc)})

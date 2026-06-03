"""Scrapes tech-week.com and returns structured event data."""

from __future__ import annotations

import json
import re
import urllib.request
from typing import Any

VALID_CITIES = {"nyc", "boston"}
_BASE = "https://www.tech-week.com/calendar"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml",
}


def _fetch_html(city: str, timeout: int = 30, day: str | None = None) -> str:
    url = f"{_BASE}/{city}"
    if day:
        url += f"?day={day}"
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _get_event_dates(city: str, timeout: int = 30) -> list[str]:
    """Return all event dates by parsing the base calendar page."""
    html = _fetch_html(city, timeout=timeout)
    dates = set()
    # Dates appear unescaped in the RSC payload (e.g. 2026-06-03)
    for m in re.finditer(r'\b(\d{4}-\d{2}-\d{2})\b', html):
        dates.add(m.group(1))
    return sorted(dates)


def _extract_events(html: str) -> list[dict]:
    """Parse events from Next.js RSC payload embedded in the page HTML.

    The data appears as escaped JSON inside script push calls, e.g.:
        results\":[{\"id\":5363,\"city\":\"New York City\",...}]
    We find the results array, unescape it, and parse each event object.
    """
    events: list[dict] = []
    seen: set[int] = set()

    # Find the React Query dehydrated results array.
    # The HTML has doubly-escaped quotes: \\" for " inside the JSON string.
    for needle in ('results\\":[{\\"id\\":', 'results\\":[{', 'results":[{"id":'):
        idx = html.find(needle)
        if idx >= 0:
            break
    if idx < 0:
        return events

    # Find the opening [ bracket
    bracket_start = html.index("[", idx)
    # Walk to find the matching ]
    depth = 0
    end = bracket_start
    for i in range(bracket_start, min(bracket_start + 5_000_000, len(html))):
        ch = html[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break

    # Instead of walking the escaped array for ] matching (error-prone),
    # just take a large window and parse events directly from the escaped text.
    raw_array = html[bracket_start:min(bracket_start + 3_000_000, len(html))]
    # Unescape: the HTML has \\" representing a JSON quote inside a JS string
    unescaped = raw_array.replace('\\"', '"')

    # Parse each event object from the unescaped array.
    # We search for {"id": openings and walk to the matching } while
    # respecting backslash escapes to avoid misreading \" as a brace.
    pattern = re.compile(r'\{"id":\d+')
    for m in pattern.finditer(unescaped):
        start = m.start()
        raw = unescaped[start:]
        depth2 = 0
        obj_end = 0
        i = 0
        while i < len(raw) and i < 10000:
            ch = raw[i]
            if ch == "\\" and i + 1 < len(raw):
                i += 2  # skip escaped character
                continue
            if ch == "{":
                depth2 += 1
            elif ch == "}":
                depth2 -= 1
                if depth2 == 0:
                    obj_end = i + 1
                    break
            i += 1
        if obj_end == 0:
            continue
        try:
            obj = json.loads(raw[:obj_end])
        except json.JSONDecodeError:
            continue
        if not (obj.get("id") and obj.get("name") and obj.get("date")):
            continue
        if obj["id"] in seen:
            continue
        seen.add(obj["id"])
        events.append(obj)

    return events


def _normalize(e: dict) -> dict[str, Any]:
    sponsor_tier = e.get("sponsorTier")
    if sponsor_tier == "$undefined":
        sponsor_tier = None

    rsvp_url = e.get("externalHref") or None
    if rsvp_url:
        if "partiful" in rsvp_url:
            platform = "partiful"
        elif "lu.ma" in rsvp_url or "luma" in rsvp_url:
            platform = "luma"
        elif "eventbrite" in rsvp_url:
            platform = "eventbrite"
        else:
            platform = "other"
    else:
        platform = None

    facets = e.get("facets") or {}
    return {
        "id": e["id"],
        "name": e["name"],
        "company": e.get("company") or None,
        "date": e["date"],
        "time": e.get("time") or None,
        "city": e.get("city") or None,
        "location": e.get("location") or None,
        "is_invite_only": bool(e.get("isInviteOnly")),
        "sponsor_tier": sponsor_tier,
        "rsvp_url": rsvp_url,
        "rsvp_platform": platform,
        "tags": [t["label"] for t in (facets.get("topics") or [])],
        "neighborhood": ", ".join(l["label"] for l in (facets.get("locations") or [])) or None,
        "time_of_day": (facets.get("time") or {}).get("label") or None,
        "hosts": [
            {"key": h.get("key"), "label": h.get("label"), "role": h.get("role")}
            for h in (facets.get("hosts") or [])
        ],
    }


def fetch_events(
    city: str,
    *,
    date: str | None = None,
    keyword: str | None = None,
    tag: str | None = None,
    host: str | None = None,
    time_of_day: str | None = None,
    invite_only: bool | None = None,
    rsvp_platform: str | None = None,
    limit: int = 50,
    timeout: int = 30,
) -> dict[str, Any]:
    if date:
        # Single day — fetch just that day page (faster)
        html = _fetch_html(city, timeout=timeout, day=date)
        raw = _extract_events(html)
    else:
        # All days — discover dates then fetch each day page
        dates = _get_event_dates(city, timeout=timeout)
        raw = []
        seen_ids: set[int] = set()
        for d in dates:
            day_html = _fetch_html(city, timeout=timeout, day=d)
            for e in _extract_events(day_html):
                if e["id"] not in seen_ids:
                    seen_ids.add(e["id"])
                    raw.append(e)
    events = [_normalize(e) for e in raw]

    if date:
        events = [e for e in events if e["date"] == date]
    if keyword:
        kw = keyword.lower()
        events = [
            e for e in events
            if kw in e["name"].lower()
            or kw in (e["company"] or "").lower()
            or kw in (e["location"] or "").lower()
        ]
    if tag:
        t = tag.lower()
        events = [e for e in events if any(t in tg.lower() for tg in e["tags"])]
    if host:
        h = host.lower()
        events = [
            e for e in events
            if h in (e["company"] or "").lower()
            or any(h in hh["label"].lower() for hh in e["hosts"])
        ]
    if time_of_day:
        events = [e for e in events if e["time_of_day"] == time_of_day]
    if invite_only is False:
        events = [e for e in events if not e["is_invite_only"]]
    if rsvp_platform:
        events = [e for e in events if e["rsvp_platform"] == rsvp_platform]

    events.sort(key=lambda e: f"{e['date']}T{e['time'] or '00:00:00'}")

    total = len(events)
    return {
        "total_matched": total,
        "returned": min(total, limit),
        "city": city,
        "events": events[:limit],
    }


def fetch_event_detail(city: str, event_id: int, *, timeout: int = 30) -> dict[str, Any] | None:
    # Try all day pages to find the event
    dates = _get_event_dates(city, timeout=timeout)
    for d in dates:
        html = _fetch_html(city, timeout=timeout, day=d)
        for e in _extract_events(html):
            if e["id"] == event_id:
                return _normalize(e)
    return None


def fetch_dates(city: str, *, timeout: int = 30) -> dict[str, Any]:
    dates = _get_event_dates(city, timeout=timeout)
    results = []
    for d in dates:
        html = _fetch_html(city, timeout=timeout, day=d)
        count = len(_extract_events(html))
        results.append({"date": d, "event_count": count})
    return {"city": city, "dates": sorted(results, key=lambda x: x["date"])}

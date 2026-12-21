"""Find community pharmacies near a postcode that are open now.

Sources:
  * postcodes.io (free, no key) turns a postcode into latitude/longitude.
  * NHS Directory of Healthcare Services API v3 lists pharmacies with phone
    numbers and opening times (PHARMACY_SOURCE=nhs, needs NHS_API_KEY).
  * data/demo_pharmacies.json: fictional pharmacies for demos and testing.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx

import config
from models import Pharmacy, local_tz

log = logging.getLogger("phoneround.finder")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its request lines would put postcodes in the log

DEMO_FILE = Path(__file__).parent / "data" / "demo_pharmacies.json"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class FinderError(Exception):
    pass


async def postcode_to_latlng(postcode: str) -> tuple[float, float]:
    pc = postcode.replace(" ", "").upper()
    # A full postcode ("E81DY") or just the outward code ("E8")
    url = f"https://api.postcodes.io/postcodes/{pc}" if len(pc) > 4 else f"https://api.postcodes.io/outcodes/{pc}"
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(url)
    if r.status_code != 200:
        raise FinderError(f"I couldn't find the postcode {postcode}. Could you check it?")
    result = r.json()["result"]
    return float(result["latitude"]), float(result["longitude"])


def miles_between(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 3958.8  # Earth radius in miles
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def open_status(opening_times: list[dict[str, Any]], now: Optional[datetime] = None) -> tuple[bool, Optional[str]]:
    """(open_now, closes_at) from NHS-style OpeningTimes entries.

    Entries look like {"Weekday": "Monday", "OpeningTime": "09:00",
    "ClosingTime": "13:00", "IsOpen": true, "OpeningTimeType": "General"}.
    A day can have several sessions (e.g. closed for lunch). "Additional"
    entries are for one date, like a bank holiday, and replace the usual hours.
    """
    now = now or datetime.now(local_tz(config.TIMEZONE))
    today = WEEKDAYS[now.weekday()]
    hhmm = now.strftime("%H:%M")
    date = now.strftime("%b %d %Y")
    slots = [s for s in opening_times or [] if s.get("AdditionalOpeningDate") == date] or [
        s for s in opening_times or []
        if s.get("OpeningTimeType", "General") == "General" and s.get("Weekday") == today]
    if (now.month, now.day) == (12, 25):  # many never report Christmas Day, so don't assume
        slots = [s for s in slots if s.get("AdditionalOpeningDate") == date]
    for slot in slots:
        if not slot.get("IsOpen"):
            continue
        start, end = slot.get("OpeningTime"), slot.get("ClosingTime")
        if start and end and start <= hhmm < end:
            return True, end
    return False, None


def _phone(contacts: list[dict[str, Any]]) -> Optional[str]:
    for c in contacts or []:
        if (c.get("ContactMethodType") or "").lower() == "telephone" and c.get("ContactValue"):
            return c["ContactValue"].replace(" ", "")
    return None


def _to_pharmacy(rec: dict[str, Any], lat: float, lng: float, now: Optional[datetime]) -> Optional[Pharmacy]:
    phone = _phone(rec.get("Contacts", []))
    if not phone or rec.get("Latitude") is None:
        return None
    is_open, closes = open_status(rec.get("OpeningTimes", []), now)
    address = ", ".join(x for x in [rec.get("Address1"), rec.get("Address2"), rec.get("City")] if x)
    return Pharmacy(
        name=rec.get("OrganisationName", "Pharmacy"),
        address=address,
        postcode=rec.get("Postcode", ""),
        phone=phone,
        latitude=float(rec["Latitude"]),
        longitude=float(rec["Longitude"]),
        distance_miles=round(miles_between(lat, lng, float(rec["Latitude"]), float(rec["Longitude"])), 1),
        open_now=is_open,
        closes_at=closes,
        ods_code=rec.get("ODSCode"),
    )


async def _nhs_search(lat: float, lng: float, top: int = 25) -> list[dict[str, Any]]:
    if not config.NHS_API_KEY:
        raise FinderError("PHARMACY_SOURCE=nhs needs NHS_API_KEY in .env")
    params = {
        "api-version": "3",
        "search": "*",
        "searchMode": "all",
        "$top": str(top),
        "$filter": "OrganisationTypeId eq 'PHA' and OrganisationSubType eq 'Community'",
        # NB: POINT(longitude latitude) — longitude first
        "$orderby": f"geo.distance(Geocode, geography'POINT({lng} {lat})')",
    }
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(config.NHS_API_BASE, params=params, headers={"apikey": config.NHS_API_KEY})
    if r.status_code != 200:
        raise FinderError(f"NHS API error {r.status_code}: {r.text[:200]}")
    body = r.json()
    return body.get("value", body) if isinstance(body, dict) else body


def _demo_records() -> list[dict[str, Any]]:
    return json.loads(DEMO_FILE.read_text())


# The demo pharmacies are laid out around this point (Hackney, London) ...
_DEMO_CENTRE = (51.5450, -0.0620)


def _demo_records_near(postcode: str, lat: float, lng: float) -> list[dict[str, Any]]:
    """... and moved to sit around the user's postcode, so the demo works anywhere."""
    district = postcode.strip().upper().split()[0]
    out = []
    for rec in _demo_records():
        rec = dict(rec)
        rec["Latitude"] = lat + (rec["Latitude"] - _DEMO_CENTRE[0])
        rec["Longitude"] = lng + (rec["Longitude"] - _DEMO_CENTRE[1])
        rec["Postcode"] = district
        out.append(rec)
    return out


async def find_pharmacies(postcode: str, limit: Optional[int] = None,
                          now: Optional[datetime] = None) -> list[Pharmacy]:
    """Nearest pharmacies that are open right now, closest first."""
    limit = limit or config.MAX_PHARMACIES
    lat, lng = await postcode_to_latlng(postcode)
    if config.PHARMACY_SOURCE == "nhs":
        records = await _nhs_search(lat, lng)
    else:
        records = _demo_records_near(postcode, lat, lng)
    pharmacies = [p for p in (_to_pharmacy(r, lat, lng, now) for r in records) if p]
    pharmacies.sort(key=lambda p: p.distance_miles)
    open_ones = [p for p in pharmacies if p.open_now]
    log.info("Found %d pharmacies, %d open now", len(pharmacies), len(open_ones))
    return open_ones[:limit]

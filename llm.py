"""Language understanding, using the ASI:One model (OpenAI-compatible API).

Every function has a rule-based fallback, so the project still runs (less
cleverly) without an ASI1_API_KEY.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

import config
from models import MedicineRequest

log = logging.getLogger("phoneround.llm")

_client = None


def _get_client():
    global _client
    if _client is None and config.ASI1_API_KEY:
        from openai import OpenAI

        _client = OpenAI(base_url=config.ASI1_BASE_URL, api_key=config.ASI1_API_KEY,
                         timeout=8, max_retries=0)  # phone calls cannot wait long
    return _client


def _ask_json(system: str, user: str) -> Optional[dict[str, Any]]:
    """Ask ASI:One for a JSON object. Returns None if unavailable or unparsable."""
    client = _get_client()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=config.ASI1_MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0,
            max_tokens=400,
        )
        text = resp.choices[0].message.content or ""
        match = re.search(r"\{.*\}", text, re.S)
        return json.loads(match.group(0)) if match else None
    except Exception as exc:  # network, auth, bad JSON...
        log.warning("ASI:One call failed, using fallback: %s", exc)
        return None


# ---------------------------------------------------------------------------
# 1. Understand the user's request
# ---------------------------------------------------------------------------
UK_POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})?\b", re.I)

REQUEST_PROMPT = """You extract a medicine-finding request from a UK patient's message.
Return ONLY a JSON object with keys:
 "medicine": medicine name without strength, or null
 "strength": e.g. "30mg", or null
 "quantity": integer number of tablets/capsules/items if stated, or null
 "postcode": UK postcode or outward code (e.g. "E8" or "E8 1DY"), or null
 "patient_name": the patient's name if given, or null
Do not guess values that are not in the message."""


def parse_request(text: str, previous: Optional[MedicineRequest] = None) -> MedicineRequest:
    """Merge whatever this message says into the request so far."""
    req = previous or MedicineRequest()
    data = _ask_json(REQUEST_PROMPT, text) or _fallback_request(text)
    for key in ("medicine", "strength", "quantity", "postcode", "patient_name"):
        value = data.get(key)
        if value not in (None, "", "null"):
            if key == "quantity":
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    continue
            setattr(req, key, value)
    if req.postcode:
        req.postcode = req.postcode.upper().strip()
    return req


def _fallback_request(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    pc = None
    for m in UK_POSTCODE.finditer(text):
        # Ignore strength-like tokens ("30mg" doesn't match anyway) and words
        if any(c.isdigit() for c in m.group(1)):
            pc = m
    if pc:
        out["postcode"] = (pc.group(1) + (" " + pc.group(2) if pc.group(2) else "")).upper()
    strength = re.search(r"(\d+(?:\.\d+)?\s?(?:mg|mcg|micrograms|g|ml))", text, re.I)
    if strength:
        out["strength"] = strength.group(1).replace(" ", "").lower()
        before = text[: strength.start()].strip().split()
        if before:
            out["medicine"] = before[-1].strip(",.").capitalize()
    qty = re.search(r"(\d+)\s*(?:x\s*)?(?:capsules|tablets|tabs|caps|pills|patches|items)", text, re.I)
    if qty:
        out["quantity"] = int(qty.group(1))
    name = re.search(r"(?:my name is|name is|name:?|called|for)\s+([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)", text)
    if name:
        out["patient_name"] = name.group(1)
    return out


# ---------------------------------------------------------------------------
# 2. Understand what the pharmacist said on the phone
# ---------------------------------------------------------------------------
STOCK_PROMPT = """A pharmacist was asked on the phone whether they have a medicine in stock.
Return ONLY a JSON object with keys:
 "in_stock": "yes" | "no" | "partial" | "unknown"   (partial = some but not the full amount)
 "quantity": integer they said they have, or null
 "expected": when they expect stock (e.g. "Thursday"), or null
 "can_order": true if they offered to order it in, false if they said they can't, else null
 "notes": a short summary of anything else useful, or ""
"""

HOLD_PROMPT = """A pharmacist was asked on the phone to hold a medicine for a patient.
Return ONLY a JSON object with keys:
 "hold_agreed": true | false | null
 "hold_until": time or period they will hold it until (e.g. "6pm", "end of day"), or null
 "notes": a short summary of anything else useful, or ""
"""


def parse_stock_answer(medicine: str, said: str) -> dict[str, Any]:
    data = _ask_json(STOCK_PROMPT, f"Medicine asked about: {medicine}\nPharmacist said: {said}")
    return data or _fallback_stock(said)


def parse_hold_answer(said: str) -> dict[str, Any]:
    data = _ask_json(HOLD_PROMPT, f"Pharmacist said: {said}")
    return data or _fallback_hold(said)


def parse_delivery_answer(said: str) -> dict[str, Any]:
    """Simple rules are enough here: we only need yes/no and when."""
    s = said.lower().replace("\u2019", "'")
    # Friendly phrases that contain "no"/"not" but don't mean no
    s = re.sub(r"\b(no problem|not a problem|no worries|no bother|no charge|no extra (cost|charge)|not far|no trouble)\b", " ", s)
    delivers = None
    if re.search(r"\b(yes|yeah|yep|yup|sure|of course|certainly|absolutely|we do|we can|can do|that's fine|happy to|"
                 r"we deliver|can deliver|could deliver|will deliver|do deliveries|delivery service|driver|courier)\b", s):
        delivers = True
    flat_no = re.search(r"^\W*(no|nope|nah|sorry)\b", s)
    no_delivery = re.search(r"\b(don't|dont|do not|can't|cant|cannot|won't|wont|unable to|not able to|doesn't|don't do)\b[^.?!]*\b(deliver|delivery|deliveries)"
                            r"|\bno (delivery|deliveries)\b|\bnot deliver|\bonly (do )?collection|collection only|just collection"
                            r"|\b(have|need|has|needs) to (collect|come in|come and|pick)|\bcollect(ion)? only\b", s)
    if no_delivery or (flat_no and delivers is None):
        delivers = False
    # "No, but you can send a courier" answers our next question too
    offered = bool(re.search(r"\b(send|use|book|get|arrange|with)\b[^.?!]*\bcourier", s))
    refused = bool(_REFUSES_COURIER.search(s))
    if flat_no and (offered or refused):
        delivers = False
    when = re.search(r"(this (?:morning|afternoon|evening)|today|tonight|tomorrow(?: morning| afternoon)?|"
                     r"by \d{1,2}(?::\d{2})?\s?(?:am|pm)|monday|tuesday|wednesday|thursday|friday|saturday|sunday)", s)
    return {"delivers": delivers, "delivery_when": when.group(1) if (when and delivers) else None,
            "courier_ok": None if delivers is not False else False if refused and "courier" in s else True if offered else None}


_REFUSES_COURIER = re.compile(
    r"\b(don't|dont|do not|can't|cant|cannot|won't|wont|unable to|not able to|not allowed to)\b(?:(?!\bbut\b)[^.?!,])*\b(courier|hand|give|release|allow|do that)"
    r"|\b(in person|themselves|patient only|only the patient)\b|\bno couriers?\b")


def parse_courier_answer(said: str) -> Optional[bool]:
    """Would the pharmacy hand the medicine to a courier? True, False or None (unclear)."""
    s = said.lower().replace("\u2019", "'")
    s = re.sub(r"\b(no problem|not a problem|no worries|no bother|no trouble|don't mind|don't see why not|can't see why not)\b", " yes ", s)
    if _REFUSES_COURIER.search(s) or re.search(r"^\W*(no|nope|nah|sorry|afraid not|i'm afraid)\b", s):
        return False
    if re.search(r"\b(yes|yeah|yep|yup|sure|ok|okay|of course|certainly|absolutely|fine|we can|we could|can do|happy to|"
                 r"as long as|if they (have|bring|show))\b", s):
        return True
    if re.search(r"\b(no|not|can't|cannot|won't|don't)\b", s):
        return False
    return None


_DAYS = r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|next week)"


def _fallback_stock(said: str) -> dict[str, Any]:
    s = said.lower()
    out: dict[str, Any] = {"in_stock": "unknown", "quantity": None, "expected": None,
                           "can_order": None, "notes": said[:200]}
    negative = re.search(r"\b(no|not|don't|dont|out of stock|none|haven't|can't get)\b", s)
    positive = re.search(r"\b(yes|yeah|yep|we have|we've got|got (some|it)|in stock)\b", s)
    if positive and not re.search(r"out of stock|don't have|dont have|haven't got", s):
        out["in_stock"] = "yes"
    elif negative:
        out["in_stock"] = "no"
    if re.search(r"\b(only (got|have)|not (the )?(full|enough)|just \d+)", s):
        out["in_stock"] = "partial"
    qty = re.search(r"(\d+)\s*(?:left|capsules|tablets|packs|boxes|of them)?", s)
    if qty and out["in_stock"] in {"yes", "partial"}:
        out["quantity"] = int(qty.group(1))
    day = re.search(_DAYS, s)
    if day:
        out["expected"] = day.group(1).capitalize()
    if re.search(r"(can|could) order", s):
        out["can_order"] = True
    return out


def _fallback_hold(said: str) -> dict[str, Any]:
    s = said.lower()
    agreed = None
    if re.search(r"\b(yes|yeah|sure|ok|okay|no problem|of course|will do|can do)\b", s):
        agreed = True
    if re.search(r"\b(no|can't|cannot|won't|don't)\b", s) and not agreed:
        agreed = False
    until = re.search(r"(\d{1,2}(?::\d{2})?\s?(?:am|pm)|end of (?:the )?day|close|tomorrow)", s)
    return {"hold_agreed": agreed, "hold_until": until.group(1) if until else None, "notes": said[:200]}

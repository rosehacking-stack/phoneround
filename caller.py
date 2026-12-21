"""Phones pharmacies and asks whether they have the medicine.

Two modes (CALL_MODE in .env):
  * mock   - simulated pharmacists answer instantly. Free; use while building.
  * twilio - real calls. Twilio rings the number and fetches the conversation
             step by step from voice_server.py (which must be reachable at
             PUBLIC_BASE_URL). Twilio's speech recognition turns the
             pharmacist's words into text; ASI:One works out what they meant.

Both modes push the pharmacist's words through the same parsing code, so the
mock mode exercises the real logic.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import threading
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import config
import llm
from models import CallResult, MedicineRequest, Pharmacy, local_tz

log = logging.getLogger("phoneround.caller")


# ---------------------------------------------------------------------------
# What the AI says on the call
# ---------------------------------------------------------------------------
def spoken(text: str) -> str:
    """Write doses the way a person would say them: 500mg -> 500 milligrams."""
    for short, full in (("mcg", "micrograms"), ("mg", "milligrams"), ("ml", "millilitres")):
        text = re.sub(rf"(\d)\s*{short}\b", rf"\1 {full}", text, flags=re.I)
    return text


def tidy_time(text: Optional[str]) -> Optional[str]:
    """Speech recognition writes "6:00 p.m."; show and say "6pm"."""
    if not isinstance(text, str) or not text.strip():
        return None
    text = re.sub(r"\b([ap])\.\s?m\.?", r"\1m", text.strip(), flags=re.I)
    return re.sub(r"\b(\d{1,2})(?::00)?(:\d{2})?\s*([ap]m)\b",
                  lambda m: m[1] + (m[2] or "") + m[3].lower(), text, flags=re.I)


def intro_and_question(req: MedicineRequest) -> str:
    qty = f", about {req.quantity}" if req.quantity else ""
    return (
        "Hello! I'm an AI assistant, calling for a patient with a quick stock check. "
        f"Do you have {spoken(req.medicine_text)}{qty} in stock today?"
    )


def hold_question(req: MedicineRequest) -> str:
    who = req.patient_name or "the patient"
    return (
        f"Brilliant, thank you. Could you put it aside for {who}? "
        "They have a prescription and can collect it today. How long could you hold it for?"
    )


def delivery_question(req: MedicineRequest) -> str:
    area = (req.postcode or "").split()[0].upper() if req.postcode else ""
    where = f" to the {spoken(area)} area" if area else ""
    return f"Thank you! One more thing: do you deliver? Could you deliver it{where}?"


def courier_question(req: MedicineRequest) -> str:
    """Asked only when the pharmacy doesn't deliver."""
    return "No problem. If a courier came to collect it for them, could you hand it over?"


STILL_LOOKING = re.compile(
    r"\b(let me|i'?ll (just )?(check|look|see)|one (sec|second|moment|minute)|just a (sec|second|moment|minute)|"
    r"hold on|hang on|bear with|two (secs|seconds|minutes)|give me a|checking|have a look)\b", re.I)


def closing(result: CallResult) -> str:
    """Say back what we understood, so the pharmacist can hear it was right."""
    if result.hold_agreed:
        until = f" until {result.hold_until}" if result.hold_until else ""
        if result.delivers:
            when = f" {result.delivery_when}" if result.delivery_when else ""
            return f"Perfect, so that's on hold{until}, and you can deliver it{when}. I'll let them know. Thank you, goodbye!"
        if result.courier_ok:
            return f"Perfect, so that's on hold{until}, and a courier can collect it. I'll let them know. Thank you, goodbye!"
        if result.delivers is False:
            return f"Perfect, so that's on hold{until} for them to collect. I'll let them know. Thank you, goodbye!"
        return f"Perfect, so that's on hold{until}. I'll let them know. Thank you for your help, goodbye!"
    if result.hold_agreed is False:
        return "No problem, I'll tell them to come in soon. Thank you for your help, goodbye!"
    if result.in_stock == "no" and result.expected:
        day = ("on " if result.expected.lower().endswith("day") else "") + result.expected
        return f"Okay, I'll let them know you're expecting more {day}. Thank you for your help, goodbye!"
    if result.in_stock == "no" and result.can_order:
        return "Okay, I'll let them know you can order it in. Thank you for your help, goodbye!"
    return "Okay, I'll let them know. Thank you for your help, goodbye!"


# ---------------------------------------------------------------------------
# A call in progress, shared with voice_server.py
# ---------------------------------------------------------------------------
class HoldClaim:
    """Only ONE pharmacy per request is asked to hold the medicine: the first
    one (of the parallel calls) that says it has it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.taken = False

    def take(self) -> bool:
        with self._lock:
            if self.taken:
                return False
            self.taken = True
            return True


@dataclass
class CallSession:
    request: MedicineRequest
    result: CallResult
    hold_claim: HoldClaim = field(default_factory=HoldClaim)
    # Unguessable: it is part of the webhook URL Twilio calls back.
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    call_sid: str = ""  # Twilio's id for the call, once placed
    attempts: int = 0
    asked_again: bool = False  # we only repeat an unclear question once
    asked_delivery_again: bool = False
    asked_courier_again: bool = False
    done: threading.Event = field(default_factory=threading.Event)

    def wants_hold(self) -> bool:
        return self.result.in_stock in {"yes", "partial"} and self.hold_claim.take()

    def record_stock_answer(self, said: str) -> None:
        self.result.transcript.append(f"Pharmacist: {said}")
        data = llm.parse_stock_answer(self.request.medicine_text, said)
        self.result.in_stock = data.get("in_stock") or "unknown"
        self.result.quantity = data.get("quantity")
        self.result.expected = data.get("expected")
        self.result.can_order = data.get("can_order")
        self.result.notes = data.get("notes") or ""
        log.info("Heard %r -> in stock: %s", said, self.result.in_stock)

    def record_hold_answer(self, said: str) -> None:
        self.result.transcript.append(f"Pharmacist: {said}")
        data = llm.parse_hold_answer(said)
        self.result.hold_agreed = data.get("hold_agreed")
        self.result.hold_until = tidy_time(data.get("hold_until"))
        log.info("Heard %r -> hold: %s until %s", said, self.result.hold_agreed, self.result.hold_until)

    def record_delivery_answer(self, said: str) -> None:
        self.result.transcript.append(f"Pharmacist: {said}")
        data = llm.parse_delivery_answer(said)
        self.result.delivers = data.get("delivers")
        self.result.delivery_when = data.get("delivery_when")
        self.result.courier_ok = data.get("courier_ok")
        log.info("Heard %r -> delivers: %s %s", said, self.result.delivers, self.result.delivery_when or "")

    def wants_courier(self) -> bool:
        return self.result.delivers is False and self.result.courier_ok is None

    def record_courier_answer(self, said: str) -> None:
        self.result.transcript.append(f"Pharmacist: {said}")
        self.result.courier_ok = llm.parse_courier_answer(said)
        log.info("Heard %r -> courier: %s", said, self.result.courier_ok)

    def finish(self, status: str = "completed") -> None:
        if not self.done.is_set():
            self.result.status = status
            self.done.set()


SESSIONS: dict[str, CallSession] = {}


# ---------------------------------------------------------------------------
# Mock calls
# ---------------------------------------------------------------------------
_MOCK_SCRIPTS = [
    # (answer to stock question, answer to hold question, answer to delivery question)
    ("Sorry, no, we're completely out of that. We're hoping for a delivery on Thursday.", None, None),
    ("Let me check... yes, we've got 12 left.", "Yes no problem, we can hold it until {later}.",
     "Yes, we can deliver it today."),
    ("No, we haven't had it for weeks. We could order it in but it might take a few days.", None, None),
    ("We've only got 10, not the full amount.", "Sure, I'll put it aside until {later}.",
     "Sorry, we don't deliver, they'll need to collect."),
    ("No answer", None, None),  # simulates nobody picking up
    ("Yes, we have plenty in stock.", "Of course, we'll hold it until {later}.", "Yes, we can deliver tomorrow morning."),
]


async def _mock_call(session: CallSession) -> CallResult:
    p = session.result.pharmacy
    # Same pharmacy -> same answer every run, so demos are repeatable
    idx = int(hashlib.md5(p.name.encode()).hexdigest(), 16) % len(_MOCK_SCRIPTS)
    stock_reply, hold_reply, delivery_reply = _MOCK_SCRIPTS[idx]
    await asyncio.sleep(1.0 + idx * 0.4)  # calls finish at different times
    if stock_reply == "No answer":
        session.finish("no-answer")
        return session.result
    session.result.transcript.append(f"Agent: {intro_and_question(session.request)}")
    session.record_stock_answer(stock_reply)
    if session.wants_hold() and hold_reply:
        session.result.transcript.append(f"Agent: {hold_question(session.request)}")
        later = (datetime.now(local_tz(config.TIMEZONE)) + timedelta(hours=2)).strftime("%-I%p").lower()
        session.record_hold_answer(hold_reply.format(later=later))
        if session.result.hold_agreed and delivery_reply:
            session.result.transcript.append(f"Agent: {delivery_question(session.request)}")
            session.record_delivery_answer(delivery_reply)
            if session.wants_courier():
                session.result.transcript.append(f"Agent: {courier_question(session.request)}")
                session.record_courier_answer("Yes, that's fine, as long as they have the patient's details.")
    session.finish("completed")
    return session.result


# ---------------------------------------------------------------------------
# Real calls with Twilio
# ---------------------------------------------------------------------------
def choose_number(pharmacy: Pharmacy, index: int) -> str:
    """The number we will actually dial. Defaults to SAFE demo numbers."""
    if config.DEMO_CALL_NUMBERS:
        return config.DEMO_CALL_NUMBERS[index]
    if config.ALLOW_REAL_PHARMACY_CALLS:
        number = pharmacy.phone
        return "+44" + number[1:] if number.startswith("0") else number
    raise RuntimeError(
        "Refusing to phone real pharmacies. Set DEMO_CALL_NUMBERS (your own/teammates' "
        "phones) or, only if you mean it, ALLOW_REAL_PHARMACY_CALLS=true."
    )


async def _twilio_call(session: CallSession, index: int) -> CallResult:
    from twilio.rest import Client

    if not (config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN and config.TWILIO_FROM_NUMBER):
        raise RuntimeError("CALL_MODE=twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER")
    if not config.PUBLIC_BASE_URL:
        raise RuntimeError("CALL_MODE=twilio needs PUBLIC_BASE_URL (your ngrok/cloudflared https URL)")

    to_number = choose_number(session.result.pharmacy, index)
    client = Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
    base = f"{config.PUBLIC_BASE_URL}/voice/{session.id}"

    def place():
        from twilio.base.exceptions import TwilioRestException

        basic = dict(to=to_number, from_=config.TWILIO_FROM_NUMBER, url=f"{base}/start")
        try:
            return client.calls.create(
                **basic,
                status_callback=f"{base}/status",
                status_callback_event=["completed"],
                timeout=25,                       # seconds to ring before giving up
                time_limit=config.CALL_TIMEOUT_SECONDS,
            )
        except TwilioRestException as exc:
            if "trial" not in str(exc).lower():
                raise
            # Trial accounts reject some optional settings: try with less.
            log.warning("Twilio trial account: retrying call with fewer options")
            try:
                return client.calls.create(**basic, status_callback=f"{base}/status")
            except TwilioRestException as exc2:
                if "trial" not in str(exc2).lower():
                    raise
                return client.calls.create(**basic)

    call = await asyncio.to_thread(place)
    session.call_sid = call.sid
    log.info("Calling %s (%s) as Twilio call %s", session.result.pharmacy.name, to_number, call.sid)

    waited = 0.0
    while not session.done.is_set() and waited < config.CALL_TIMEOUT_SECONDS + 30:
        await asyncio.sleep(0.5)
        waited += 0.5
    session.finish("timeout")
    return session.result


def _real_call_allowed(index: int) -> bool:
    """With N demo phones, only the N nearest pharmacies get real calls, so one
    phone is never rung several times at once."""
    if config.ALLOW_REAL_PHARMACY_CALLS and not config.DEMO_CALL_NUMBERS:
        return True
    return index < len(config.DEMO_CALL_NUMBERS)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
async def call_pharmacies(req: MedicineRequest, pharmacies: list[Pharmacy],
                          on_result=None) -> list[CallResult]:
    """Call every pharmacy at the same time. `on_result(result)` is awaited as
    each call finishes, so the coordinator can post live progress."""

    claim = HoldClaim()

    async def one(index: int, pharmacy: Pharmacy) -> CallResult:
        session = CallSession(request=req, result=CallResult(pharmacy=pharmacy), hold_claim=claim)
        SESSIONS[session.id] = session
        try:
            if config.CALL_MODE == "twilio" and _real_call_allowed(index):
                result = await _twilio_call(session, index)
            else:
                if config.CALL_MODE == "twilio":
                    # Mixed demo: real calls go to the demo phones only. The rest
                    # are simulated, and they never take the hold, so the real
                    # call gets the chance to.
                    session.hold_claim = HoldClaim()
                    session.hold_claim.taken = True
                result = await _mock_call(session)
        except Exception as exc:
            log.exception("Call to %s failed", pharmacy.name)
            session.result.notes = str(exc)
            session.finish("failed")
            result = session.result
        finally:
            SESSIONS.pop(session.id, None)
        if on_result:
            await on_result(result)
        return result

    return list(await asyncio.gather(*(one(i, p) for i, p in enumerate(pharmacies))))

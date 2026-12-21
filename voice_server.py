"""Webhook server Twilio talks to during a real call (CALL_MODE=twilio).

Flow of one call:
  /start  -> AI introduces itself, asks about stock, listens   (Gather speech)
  /stock  -> works out the answer; if in stock + patient name, asks to hold it
  /hold   -> records the hold answer, says goodbye
  /status -> Twilio reports the call ended (or no-answer / busy / failed)

The coordinator starts this server in a background thread. Twilio must be
able to reach it, so expose VOICE_SERVER_PORT with ngrok or cloudflared and
put the https URL in PUBLIC_BASE_URL.
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading

from fastapi import FastAPI, HTTPException, Request, Response
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse

import config
from caller import (SESSIONS, STILL_LOOKING, CallSession, closing, courier_question, delivery_question, hold_question,
                    intro_and_question, spoken)

log = logging.getLogger("phoneround.voice")
app = FastAPI(title="PhoneRound voice webhooks")

# The website's live-call button talks to /api (see web_api.py)
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

import web_api  # noqa: E402

app.include_router(web_api.router)
app.add_middleware(CORSMiddleware, allow_origins=config.WEB_ORIGINS,
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

VOICE = {"voice": config.TWILIO_VOICE, "language": "en-GB"}
SID_WAIT_SECONDS = 8


@app.middleware("http")
async def log_requests(request: Request, call_next):
    log.info("Twilio -> %s %s (arrived)", request.method, request.url.path)
    response = await call_next(request)
    log.info("Twilio -> %s %s -> %s", request.method, request.url.path, response.status_code)
    return response


def _twiml(vr: VoiceResponse) -> Response:
    return Response(content=str(vr), media_type="application/xml")


async def _session(request: Request, call_id: str) -> tuple[CallSession, dict]:
    """Only accept webhook requests for a call we placed ourselves.

    If Twilio's signature header is there, it must be valid. Some setups (we saw
    it with a trial account behind a cloudflared quick tunnel) deliver the
    request with no signature at all; then the request must name a live call:
    its URL holds the call's unguessable id (192 random bits), and its CallSid
    and AccountSid must match the call we created.
    """
    form = {k: str(v) for k, v in (await request.form()).items()}
    session = SESSIONS.get(call_id)
    sig = request.headers.get("X-Twilio-Signature")
    # Twilio can ask for the script before its API has told us the call's id.
    # Wait for the id (Twilio allows 15s in all), then check it as usual.
    if sig is None and session is not None:
        for _ in range(int(SID_WAIT_SECONDS / 0.1)):
            if session.call_sid:
                break
            await asyncio.sleep(0.1)
    if sig is not None and config.TWILIO_AUTH_TOKEN:
        url = f"{config.PUBLIC_BASE_URL}{request.url.path}"
        if not RequestValidator(config.TWILIO_AUTH_TOKEN).validate(url, form, sig):
            log.warning("Rejected: bad Twilio signature for %s", request.url.path)
            raise HTTPException(status_code=403, detail="Bad Twilio signature")
    elif session is None or not session.call_sid or form.get("CallSid") != session.call_sid \
            or form.get("AccountSid") != config.TWILIO_ACCOUNT_SID:
        log.warning("Rejected: unsigned request that doesn't match a live call (%s)", request.url.path)
        raise HTTPException(status_code=403, detail="Unknown call")
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown call")
    return session, form


async def _in_time(record, said: str) -> None:
    """Run the model call off the event loop. llm gives the model a short time
    limit and falls back to quick rules, so Twilio (15s limit) never waits too long."""
    await asyncio.to_thread(record, said)


def _listen(vr: VoiceResponse, say: str, action: str, silence: str, wait: int = 10) -> None:
    g = Gather(input="speech", action=action, method="POST", speech_timeout="auto",
               language="en-GB", timeout=wait, action_on_empty_result=False,
               hints="yes, no, in stock, out of stock, only, we've got, not the full amount, "
                     "Thursday, tomorrow, order it in, hold it, until, 6pm, end of the day, "
                     "we deliver, we don't deliver, collect, collection only, this afternoon, delivery, courier")
    g.say(say, **VOICE)
    vr.append(g)
    # Reached only if the pharmacist said nothing
    vr.redirect(silence, method="POST")


@app.post("/voice/{call_id}/start")
async def start(call_id: str, request: Request):
    session, _ = await _session(request, call_id)
    question = intro_and_question(session.request)
    session.result.transcript.append(f"Agent: {question}")
    vr = VoiceResponse()
    vr.pause(length=1)
    _listen(vr, question, f"{config.PUBLIC_BASE_URL}/voice/{call_id}/stock", f"{config.PUBLIC_BASE_URL}/voice/{call_id}/silence")
    return _twiml(vr)


@app.post("/voice/{call_id}/silence")
async def silence(call_id: str, request: Request):
    session, _ = await _session(request, call_id)
    session.attempts += 1
    vr = VoiceResponse()
    if session.attempts > 1:
        vr.say("Sorry, I can't hear anything. I'll try another time. Goodbye.", **VOICE)
        vr.hangup()
        session.result.notes = "No spoken answer"
        session.finish("completed")
    else:
        _listen(vr, f"Sorry, I didn't catch that. Do you have {spoken(session.request.medicine_text)} in stock?",
                f"{config.PUBLIC_BASE_URL}/voice/{call_id}/stock", f"{config.PUBLIC_BASE_URL}/voice/{call_id}/silence")
    return _twiml(vr)


@app.post("/voice/{call_id}/stock")
async def stock(call_id: str, request: Request):
    session, form = await _session(request, call_id)
    said = form.get("SpeechResult", "")
    await _in_time(session.record_stock_answer, said)
    vr = VoiceResponse()
    if session.result.in_stock == "unknown" and not session.asked_again:
        session.asked_again = True
        looking = bool(STILL_LOOKING.search(said))  # "let me have a look": give them time
        q = ("Of course, take your time." if looking else
             f"Sorry, I didn't quite catch that. Do you have {spoken(session.request.medicine_text)} in stock?")
        session.result.transcript.append(f"Agent: {q}")
        _listen(vr, q, f"{config.PUBLIC_BASE_URL}/voice/{call_id}/stock",
                f"{config.PUBLIC_BASE_URL}/voice/{call_id}/silence", wait=30 if looking else 10)
    elif session.wants_hold():
        q = hold_question(session.request)
        session.result.transcript.append(f"Agent: {q}")
        _listen(vr, q, f"{config.PUBLIC_BASE_URL}/voice/{call_id}/hold", f"{config.PUBLIC_BASE_URL}/voice/{call_id}/hold")
    else:
        vr.say(closing(session.result), **VOICE)
        vr.hangup()
        session.finish("completed")
    return _twiml(vr)


@app.post("/voice/{call_id}/hold")
async def hold(call_id: str, request: Request):
    session, form = await _session(request, call_id)
    await _in_time(session.record_hold_answer, form.get("SpeechResult", ""))
    vr = VoiceResponse()
    if session.result.hold_agreed:
        q = delivery_question(session.request)
        session.result.transcript.append(f"Agent: {q}")
        _listen(vr, q, f"{config.PUBLIC_BASE_URL}/voice/{call_id}/delivery",
                f"{config.PUBLIC_BASE_URL}/voice/{call_id}/delivery")
        return _twiml(vr)
    vr.say(closing(session.result), **VOICE)
    vr.hangup()
    session.finish("completed")
    return _twiml(vr)


@app.post("/voice/{call_id}/delivery")
async def delivery(call_id: str, request: Request):
    session, form = await _session(request, call_id)
    said = form.get("SpeechResult", "")
    if said:
        await _in_time(session.record_delivery_answer, said)
    vr = VoiceResponse()
    # Unclear, still checking, or asking where to: ask once more, simply
    if session.result.delivers is None and not session.asked_delivery_again:
        session.asked_delivery_again = True
        area = (session.request.postcode or "").split()[0].upper()
        where = f"They live in the {spoken(area)} area. " if area else ""
        asking = said and re.search(r"\b(where|address|postcode|which area|how far)\b", said, re.I)
        lead = "No rush. " if said and STILL_LOOKING.search(said) else "" if asking or not said else "Sorry, I didn't catch that. "
        q = f"{lead}{where}Do you deliver there, yes or no?"
        session.result.transcript.append(f"Agent: {q}")
        url = f"{config.PUBLIC_BASE_URL}/voice/{call_id}/delivery"
        _listen(vr, q, url, url)
        return _twiml(vr)
    if session.wants_courier():
        q = courier_question(session.request)
        session.result.transcript.append(f"Agent: {q}")
        url = f"{config.PUBLIC_BASE_URL}/voice/{call_id}/courier"
        _listen(vr, q, url, url)
        return _twiml(vr)
    vr.say(closing(session.result), **VOICE)
    vr.hangup()
    session.finish("completed")
    return _twiml(vr)


@app.post("/voice/{call_id}/courier")
async def courier(call_id: str, request: Request):
    session, form = await _session(request, call_id)
    said = form.get("SpeechResult", "")
    if said:
        await _in_time(session.record_courier_answer, said)
    vr = VoiceResponse()
    if session.result.courier_ok is None and not session.asked_courier_again:
        session.asked_courier_again = True
        lead = "No rush. " if said and STILL_LOOKING.search(said) else "Sorry, I didn't catch that. " if said else ""
        q = f"{lead}Could a courier collect it for them, yes or no?"
        session.result.transcript.append(f"Agent: {q}")
        url = f"{config.PUBLIC_BASE_URL}/voice/{call_id}/courier"
        _listen(vr, q, url, url)
        return _twiml(vr)
    vr.say(closing(session.result), **VOICE)
    vr.hangup()
    session.finish("completed")
    return _twiml(vr)


@app.post("/voice/{call_id}/status")
async def status(call_id: str, request: Request):
    try:
        session, form = await _session(request, call_id)
    except HTTPException:
        return Response(status_code=204)
    call_status = form.get("CallStatus", "completed")
    # no-answer | busy | failed | canceled | completed
    session.finish(call_status if call_status != "completed" else "completed")
    return Response(status_code=204)


def start_in_background() -> None:
    import uvicorn

    def run():
        uvicorn.run(app, host="0.0.0.0", port=config.VOICE_SERVER_PORT, log_level="warning")

    threading.Thread(target=run, daemon=True, name="voice-server").start()
    log.info("Voice webhook server on port %s (public: %s)", config.VOICE_SERVER_PORT, config.PUBLIC_BASE_URL)

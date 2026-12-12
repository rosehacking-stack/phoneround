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

import logging
import threading

from fastapi import FastAPI, HTTPException, Request, Response
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse

import config
from caller import GOODBYE, SESSIONS, CallSession, hold_question, intro_and_question

log = logging.getLogger("phoneround.voice")
app = FastAPI(title="PhoneRound voice webhooks")

VOICE = {"voice": "Polly.Amy", "language": "en-GB"}


def _twiml(vr: VoiceResponse) -> Response:
    return Response(content=str(vr), media_type="application/xml")


async def _session(request: Request, call_id: str) -> tuple[CallSession, dict]:
    form = dict(await request.form())
    # Reject requests that don't really come from Twilio
    if config.TWILIO_AUTH_TOKEN:
        validator = RequestValidator(config.TWILIO_AUTH_TOKEN)
        url = f"{config.PUBLIC_BASE_URL}{request.url.path}"
        if not validator.validate(url, form, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(status_code=403, detail="Bad Twilio signature")
    session = SESSIONS.get(call_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Unknown call")
    return session, form


def _listen(vr: VoiceResponse, say: str, action: str, silence: str) -> None:
    g = Gather(input="speech", action=action, method="POST", speech_timeout="auto",
               language="en-GB", timeout=8)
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
    _listen(vr, question, f"/voice/{call_id}/stock", f"/voice/{call_id}/silence")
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
        _listen(vr, f"Sorry, I didn't catch that. Do you have {session.request.medicine_text} in stock?",
                f"/voice/{call_id}/stock", f"/voice/{call_id}/silence")
    return _twiml(vr)


@app.post("/voice/{call_id}/stock")
async def stock(call_id: str, request: Request):
    session, form = await _session(request, call_id)
    said = form.get("SpeechResult", "")
    session.record_stock_answer(said)
    vr = VoiceResponse()
    if session.wants_hold():
        q = hold_question(session.request)
        session.result.transcript.append(f"Agent: {q}")
        _listen(vr, q, f"/voice/{call_id}/hold", f"/voice/{call_id}/hold")
    else:
        vr.say(GOODBYE, **VOICE)
        vr.hangup()
        session.finish("completed")
    return _twiml(vr)


@app.post("/voice/{call_id}/hold")
async def hold(call_id: str, request: Request):
    session, form = await _session(request, call_id)
    session.record_hold_answer(form.get("SpeechResult", ""))
    vr = VoiceResponse()
    vr.say(GOODBYE, **VOICE)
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

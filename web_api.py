"""Live-call API for the PhoneRound website.

The website (GitHub Pages) can ask this Mac to run one real PhoneRound job.
The nearest pharmacy's call goes to the owner's own phone (DEMO_CALL_NUMBERS);
the number is fixed here and never comes from the website. The other
pharmacies are simulated, exactly as in the ASI:One version.

Guard rails, because the button is public:
  * one job at a time
  * a cool-down between jobs (WEB_CALL_COOLDOWN_SECONDS)
  * a daily cap (WEB_CALLS_PER_DAY)
  * short, validated inputs only
"""
from __future__ import annotations

import asyncio
import re
import secrets
import time
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import config
import workflow
from models import MedicineRequest

router = APIRouter(prefix="/api")

POSTCODE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", re.I)
TEXT = re.compile(r"^[\w .,'%()/+-]{2,60}$")

JOBS: dict[str, dict] = {}
_state = {"running": None, "last_start": 0.0, "day": None, "count": 0}


class CallIn(BaseModel):
    medicine: str
    postcode: str
    name: str


def _enabled() -> bool:
    return config.CALL_MODE == "twilio" and bool(config.DEMO_CALL_NUMBERS)


def _wait_seconds() -> int:
    return max(0, int(_state["last_start"] + config.WEB_CALL_COOLDOWN_SECONDS - time.time()))


@router.get("/status")
async def status():
    busy = _state["running"] is not None and not JOBS[_state["running"]]["done"]
    if _state["day"] != date.today():
        left = config.WEB_CALLS_PER_DAY
    else:
        left = max(0, config.WEB_CALLS_PER_DAY - _state["count"])
    return {"live": _enabled() and left > 0, "busy": busy, "wait": _wait_seconds(), "calls_left_today": left}


@router.post("/call")
async def start_call(body: CallIn):
    if not _enabled():
        raise HTTPException(503, "Live calling is switched off right now.")
    med, pc, name = body.medicine.strip(), body.postcode.strip().upper(), body.name.strip()
    if not TEXT.match(med) or not TEXT.match(name):
        raise HTTPException(400, "Please use a short medicine name and name (letters and numbers only).")
    if not POSTCODE.match(pc):
        raise HTTPException(400, "Please enter a full UK postcode, like W12 0BZ.")
    if _state["running"] and not JOBS[_state["running"]]["done"]:
        raise HTTPException(429, "A live call is already in progress. Please try again in a couple of minutes.")
    if _wait_seconds():
        raise HTTPException(429, f"Live calls are spaced out. Please try again in {_wait_seconds()} seconds.")
    if _state["day"] != date.today():
        _state["day"], _state["count"] = date.today(), 0
    if _state["count"] >= config.WEB_CALLS_PER_DAY:
        raise HTTPException(429, "Today's live calls are used up. Try the simulated demo or watch the recording.")

    job_id = secrets.token_urlsafe(16)
    job = {"messages": [], "done": False, "report": None}
    JOBS[job_id] = job
    _state.update(running=job_id, last_start=time.time(), count=_state["count"] + 1)

    async def say(text: str) -> None:
        job["messages"].append(text)

    async def go() -> None:
        try:
            req = MedicineRequest(medicine=med, postcode=pc, patient_name=name)
            job["report"] = await workflow.run(req, say)
        except Exception as exc:  # keep the website informed whatever happens
            job["report"] = f"Sorry, something went wrong: {exc}"
        finally:
            job["done"] = True

    asyncio.get_running_loop().create_task(go())
    return {"job": job_id}


@router.get("/call/{job_id}")
async def poll(job_id: str):
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown job")
    return job

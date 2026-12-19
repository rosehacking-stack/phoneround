"""The PhoneRound plan, independent of uAgents so it can be tested on its own.

understand request -> find open pharmacies -> call them in parallel
-> rank answers -> report (with live progress along the way)
"""
from __future__ import annotations

from typing import Awaitable, Callable, Optional

import caller
import llm
from models import CallResult, MedicineRequest, Pharmacy
from pharmacy_finder import FinderError, find_pharmacies

Say = Callable[[str], Awaitable[None]]

DISCLAIMER = ("_PhoneRound checks stock by phone. It doesn't give medical advice. "
              "Stock can change, so bring your prescription and ID._")


def _maps_link(p: Pharmacy) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={p.latitude:.5f},{p.longitude:.5f}"


def rank(results: list[CallResult]) -> list[CallResult]:
    """Best first: has it & holding it > has it > partial > can order/expected > rest."""
    def score(r: CallResult) -> tuple:
        tier = 5
        if r.in_stock == "yes" and r.hold_agreed:
            tier = 0
        elif r.in_stock == "yes":
            tier = 1
        elif r.in_stock == "partial":
            tier = 2
        elif r.can_order or r.expected:
            tier = 3
        elif r.status == "completed":
            tier = 4
        return (tier, r.pharmacy.distance_miles)
    return sorted(results, key=score)


def describe(r: CallResult) -> str:
    p = r.pharmacy
    head = f"**{p.name}** ({p.distance_miles} mi"
    if p.closes_at == "24:00":
        head += ", open 24 hours)"
    else:
        head += f", open till {p.closes_at})" if p.closes_at else ")"
    if r.status in {"no-answer", "busy"}:
        return f"📵 {head}: no answer"
    if r.status in {"failed", "timeout"}:
        return f"⚠️ {head}: call didn't go through"
    if r.in_stock in {"yes", "partial"}:
        line = f"✅ {head}: **in stock**"
        if r.in_stock == "partial":
            line = f"🟡 {head}: **some in stock**"
        if r.quantity:
            line += f" ({r.quantity} available)"
        if r.hold_agreed:
            line += f". **Holding it for you**" + (f" until {r.hold_until}" if r.hold_until else "")
        elif r.hold_agreed is False:
            line += ". They wouldn't hold it, so go soon"
        return line + f". {p.address}, {p.postcode} · [map]({_maps_link(p)}) · {p.phone}"
    extras = []
    if r.expected:
        extras.append(f"expected {r.expected}")
    if r.can_order:
        extras.append("can order it in")
    return f"❌ {head}: out of stock" + (f" ({', '.join(extras)})" if extras else "")


def final_report(req: MedicineRequest, results: list[CallResult]) -> str:
    ranked = rank(results)
    best = ranked[0] if ranked else None
    if best and best.success:
        p = best.pharmacy
        top = f"### 🎉 Found it: {req.medicine_text} at {p.name}\n"
        if best.hold_agreed:
            top += f"They're holding it under **{req.patient_name}**" if req.patient_name else "They're holding it for you"
            top += f" until **{best.hold_until}**.\n" if best.hold_until else ".\n"
        else:
            top += "They have it now. Go soon, as it's not on hold.\n"
    else:
        top = f"### No pharmacy nearby has {req.medicine_text} right now\n"
        later = [r for r in ranked if r.can_order or r.expected]
        if later:
            top += "But some can get it soon, see below. Ask your prescriber about alternatives if it's urgent.\n"
        else:
            top += "Try a wider area, or ask your prescriber whether a different strength or brand would do.\n"
    lines = "\n".join(f"- {describe(r)}" for r in ranked)
    return f"{top}\n**I called {len(results)} pharmacies:**\n{lines}\n\n{DISCLAIMER}"


async def run(req: MedicineRequest, say: Say) -> str:
    """Do the whole job. `say` posts progress messages back to the user."""
    try:
        pharmacies = await find_pharmacies(req.postcode)
    except FinderError as exc:
        return str(exc)
    if not pharmacies:
        return f"I couldn't find any pharmacies open right now near {req.postcode}. Try again in the morning, or call NHS 111."

    names = ", ".join(p.name for p in pharmacies)
    await say(f"📞 Calling {len(pharmacies)} open pharmacies near {req.postcode} now: {names}. "
              "This usually takes 1–3 minutes…")

    async def progress(r: CallResult) -> None:
        await say(describe(r))

    results = await caller.call_pharmacies(req, pharmacies, on_result=progress)
    return final_report(req, results)


def next_question(req: MedicineRequest) -> Optional[str]:
    """Ask for anything still missing before calling."""
    missing = req.missing()
    if missing:
        return "To phone pharmacies for you I need " + " and ".join(missing) + "."
    return None


def update_request(text: str, previous: Optional[MedicineRequest]) -> MedicineRequest:
    return llm.parse_request(text, previous)

"""The PhoneRound plan, independent of uAgents so it can be tested on its own.

understand request -> find open pharmacies -> call them in parallel
-> rank answers -> report (with live progress along the way)
"""
from __future__ import annotations

from typing import Awaitable, Callable, Optional

import caller
import config
import llm
from models import CallResult, MedicineRequest, Pharmacy
from pharmacy_finder import FinderError, find_pharmacies

Say = Callable[[str], Awaitable[None]]

DISCLAIMER = "_Stock can change, so bring your prescription and ID. PhoneRound doesn't give medical advice._"


def _is_demo() -> bool:
    return config.PHARMACY_SOURCE == "demo"


def status_line() -> str:
    """Say plainly what is real, so nobody mistakes a demo for live stock."""
    who = "the pharmacies are made up" if _is_demo() else "pharmacy details come from the NHS"
    if config.CALL_MODE != "twilio":
        return f"_Status: demo. Calls are simulated and {who}._"
    if config.ALLOW_REAL_PHARMACY_CALLS:
        return f"_Status: live. Calls are real and {who}._"
    return f"_Status: test. Real calls go to our own test numbers only, and {who}._"


def _name(p: Pharmacy) -> str:
    """Demo pharmacies are labelled once per message, not on every line."""
    return p.name.replace(" (demo)", "")


def _medicine(req: MedicineRequest) -> str:
    m = req.medicine_text
    return m[:1].upper() + m[1:]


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
    """One short line per pharmacy."""
    p = r.pharmacy
    tail = f" · {p.distance_miles} mi"
    if r.status in {"no-answer", "busy"}:
        return f"📵 **{_name(p)}**: no answer{tail}"
    if r.status in {"failed", "timeout"}:
        return f"⚠️ **{_name(p)}**: call didn't go through{tail}"
    if r.in_stock in {"yes", "partial"}:
        line = "✅" if r.in_stock == "yes" else "🟡"
        line += f" **{_name(p)}**: " + ("in stock" if r.in_stock == "yes" else "some in stock")
        if r.quantity:
            line += f" ({r.quantity})"
        if r.hold_agreed:
            line += ", on hold for you" + (f" until {r.hold_until}" if r.hold_until else "")
            if r.delivers:
                line += ", can deliver" + (f" {r.delivery_when}" if r.delivery_when else "")
            elif r.courier_ok:
                line += ", a courier can collect it"
        elif r.hold_agreed is False:
            line += ", can't hold it"
        return line + tail
    extras = []
    if r.expected:
        extras.append(f"expected {r.expected}")
    if r.can_order:
        extras.append("can order it in")
    if r.in_stock != "no" and not extras:
        return f"❔ **{_name(p)}**: no clear answer{tail}"
    return f"❌ **{_name(p)}**: out of stock" + (f", {', '.join(extras)}" if extras else "") + tail


def final_report(req: MedicineRequest, results: list[CallResult]) -> str:
    ranked = rank(results)
    best = ranked[0] if ranked else None
    if best and best.success:
        p = best.pharmacy
        top = "### 🎉 Found it, and it's on hold for you\n" if best.hold_agreed else "### 🎉 Found it\n"
        top += f"**{_medicine(req)}** at **{_name(p)}**\n\n"
        if best.hold_agreed:
            held = " · ".join(x for x in [req.patient_name and f"for {req.patient_name}",
                                          best.hold_until and f"until {best.hold_until}"] if x)
            if held:
                top += f"- **On hold:** {held}\n"
        else:
            top += "- **Go soon:** it isn't on hold\n"
        if best.delivers:
            top += "- **Delivery:** they can deliver it" + (f" {best.delivery_when}" if best.delivery_when else "") + \
                   ". Ring them to arrange it\n"
        elif best.courier_ok:
            top += "- **Delivery:** they don't deliver, but they'll hand it to a courier. PhoneRound can't book one yet, so ring them first to arrange it\n"
        elif best.delivers is False:
            top += "- **Delivery:** they don't deliver, so you'll need to collect\n"
        if best.quantity:
            top += f"- **In stock:** {best.quantity}\n"
        hours = "open 24 hours" if p.closes_at == "24:00" else f"open till {p.closes_at}" if p.closes_at else ""
        top += f"- **Where:** {p.address}, {p.postcode} · {p.distance_miles} mi" + (f" · {hours}" if hours else "") + "\n"
        top += f"- **Phone:** {p.phone}\n"
        if not _is_demo():  # a map of a made-up address would only mislead
            top += f"- [Open in Google Maps]({_maps_link(p)})\n"
        others, title = ranked[1:], "Other pharmacies I called"
    else:
        top = f"### No pharmacy nearby has {req.medicine_text} right now\n"
        if any(r.can_order or r.expected for r in ranked):
            top += "Some can get it soon, see below. Ask your prescriber about alternatives if it's urgent.\n"
        else:
            top += "Try a wider area, or ask your prescriber whether a different strength or brand would do.\n"
        others, title = ranked, "Pharmacies I called"
    lines = "\n".join(f"- {describe(r)}" for r in others)
    body = f"\n**{title}**\n{lines}\n" if lines else ""
    return f"{top}{body}\n{DISCLAIMER}\n\n{status_line()}"


def real_pharmacy_list(req: MedicineRequest, pharmacies: list[Pharmacy]) -> str:
    lines = "\n".join(f"- **{p.name}** · {p.distance_miles} mi · "
                      + (f"open till {p.closes_at} · " if p.closes_at else "")
                      + f"{p.phone} · [map]({_maps_link(p)})" for p in pharmacies)
    return (f"### Real pharmacies open now near {req.postcode}\n{lines}\n\n"
            f"I haven't rung them, so I don't know if they have **{_medicine(req)}**. "
            "Details come from the NHS.\n\n"
            "_Status: lookup only. Calls to real pharmacies are switched off until they agree to take part._")


async def run(req: MedicineRequest, say: Say, on_call=None) -> str:
    """Do the whole job. `say` posts progress messages back to the user."""
    try:
        pharmacies = await find_pharmacies(req.postcode)
    except FinderError as exc:
        return str(exc)
    if not pharmacies:
        return f"I couldn't find any pharmacies open right now near {req.postcode}. Try again in the morning, or call NHS 111."

    if not _is_demo() and not (config.CALL_MODE == "twilio" and config.ALLOW_REAL_PHARMACY_CALLS):
        # Real pharmacies, but we aren't ringing them: never show simulated stock against a real name
        return real_pharmacy_list(req, pharmacies)

    n = len(pharmacies)
    await say(f"### 📞 Calling {n} {'pharmacy' if n == 1 else 'pharmacies'} near {req.postcode}\n"
              f"Asking for **{_medicine(req)}**. This takes about a minute."
              f"\n\n{status_line()}")

    async def progress(r: CallResult) -> None:
        if on_call:
            on_call(r)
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

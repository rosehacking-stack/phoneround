"""Try PhoneRound in the terminal without uAgents or ASI:One.

    python try_local.py "I need Elvanse 30mg, 30 capsules, I'm in E8 1DY, name Emma Clarke"

Uses whatever PHARMACY_SOURCE / CALL_MODE your .env sets (defaults: demo + mock).
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pharmacy_finder
import workflow


async def main(text: str) -> None:
    req = workflow.update_request(text, None)
    print(f"Understood: {req}\n")
    q = workflow.next_question(req)
    if q:
        print("Agent would ask:", q)
        return

    async def say(line: str) -> None:
        print(">>", line, "\n")

    print(await workflow.run(req, say))


if __name__ == "__main__":
    message = " ".join(sys.argv[1:]) or "I need Elvanse 30mg, 30 capsules, I'm in E8 1DY, name Emma Clarke"
    if "--daytime" in sys.argv:  # pretend it's 2pm on a Tuesday so demo pharmacies are open
        message = message.replace("--daytime", "")
        fixed = datetime(2026, 12, 15, 14, 0, tzinfo=ZoneInfo("Europe/London"))
        real = pharmacy_finder.find_pharmacies
        workflow.find_pharmacies = lambda pc: real(pc, now=fixed)
    asyncio.run(main(message))

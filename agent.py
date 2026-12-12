"""PhoneRound: the uAgent ASI:One talks to (Chat Protocol).

Run:  python agent.py
Then open the inspector link it prints, Connect -> Mailbox, and chat with it
from its Agentverse profile ("Chat with Agent") or at https://asi1.ai.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from uuid import uuid4

import config  # noqa: E402  (first: sets up HTTPS certificates before uAgents loads)
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)

import workflow
from models import MedicineRequest

logging.basicConfig(level=logging.INFO)
logging.getLogger("twilio").setLevel(logging.WARNING)  # its request dumps are noisy
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)

if not config.AGENT_SEED:
    raise SystemExit("Set AGENT_SEED in .env to a long random phrase (it is your agent's identity).")

# Python 3.14+ no longer creates an event loop automatically; uAgents expects one.
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

agent = Agent(
    name=config.AGENT_NAME,
    loop=loop,
    seed=config.AGENT_SEED,
    port=config.AGENT_PORT,
    mailbox=True,
    publish_agent_details=True,
)
chat = Protocol(spec=chat_protocol_spec)

# Half-finished requests, per person, while we ask for missing details
pending: dict[str, MedicineRequest] = {}
busy: set[str] = set()


def text_message(text: str, end: bool = False) -> ChatMessage:
    content = [TextContent(type="text", text=text)]
    if end:
        content.append(EndSessionContent(type="end-session"))
    return ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(), content=content)


@agent.on_event("startup")
async def startup(ctx: Context):
    ctx.logger.info(f"PhoneRound address: {agent.address}")
    ctx.logger.info(f"Pharmacy source: {config.PHARMACY_SOURCE} · call mode: {config.CALL_MODE}")
    if config.CALL_MODE == "twilio":
        import voice_server

        voice_server.start_in_background()


@chat.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(timestamp=datetime.now(timezone.utc),
                                               acknowledged_msg_id=msg.msg_id))
    if any(isinstance(c, StartSessionContent) for c in msg.content):
        pending.pop(sender, None)
    text = " ".join(c.text for c in msg.content if isinstance(c, TextContent)).strip()
    if not text:
        return

    if sender in busy:
        await ctx.send(sender, text_message("I'm still on the phone to pharmacies for you. Results soon!"))
        return

    req = workflow.update_request(text, pending.get(sender))
    question = workflow.next_question(req)
    if question:
        pending[sender] = req
        await ctx.send(sender, text_message(question))
        return
    pending.pop(sender, None)

    busy.add(sender)
    try:
        async def say(line: str) -> None:
            await ctx.send(sender, text_message(line))

        if not req.patient_name:
            await say("Tip: tell me the patient's name next time and I'll ask the pharmacy to hold it.")
        report = await workflow.run(req, say)
        await ctx.send(sender, text_message(report, end=True))
    except Exception:
        ctx.logger.exception("PhoneRound failed")
        await ctx.send(sender, text_message("Sorry, something went wrong while calling. Please try again.", end=True))
    finally:
        busy.discard(sender)


@chat.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


agent.include(chat, publish_manifest=True)

if __name__ == "__main__":
    agent.run()

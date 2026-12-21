# PhoneRound 📞💊

**An AI agent that rings pharmacies for you, finds one that has your medicine, and gets it held under your name.**

[![A real PhoneRound call. Click to watch](docs/demo.jpg)](https://rosehacking-stack.github.io/phoneround/demo.mp4#t=71)

**[▶ Watch it make a real phone call](https://rosehacking-stack.github.io/phoneround/demo.mp4#t=71)** · **[Try it](https://rosehacking-stack.github.io/phoneround/)** · **[Chat to the agent](https://agentverse.ai/agents/details/agent1qwwq4ywmnwwnzyn6a8yrq4z4338mragmrsqe4jpl2pdvguaj4aw8wg3u4kk/profile)** · **[Business plan](https://rosehacking-stack.github.io/phoneround/plan.html)**

Built by a GP who sees patients ring pharmacy after pharmacy during the HRT and ADHD
medication shortages.

## Judges: try it in a minute

No sign-up, no install.

<a href="https://rosehacking-stack.github.io/phoneround/call.html"><img src="docs/qr-call.svg" alt="QR code: get the PhoneRound call on your phone" width="180"></a>

1. **[Get the call on your phone](https://rosehacking-stack.github.io/phoneround/call.html).** Scan the code and tap "Ring me". You're the pharmacist:
   PhoneRound talks, and you talk back. It happens in your browser, so we don't need your number.
2. **[Find a medicine](https://rosehacking-stack.github.io/phoneround/#app).** Search Evorel 50 near N1 7DG and watch five practice calls happen at once.
3. **[Hear a real call](https://rosehacking-stack.github.io/phoneround/demo.mp4#t=71).** It rings Rose's phone and gets the medicine held.

Prefer chat? Ask the [ASI:One agent](https://agentverse.ai/agents/details/agent1qwwq4ywmnwwnzyn6a8yrq4z4338mragmrsqe4jpl2pdvguaj4aw8wg3u4kk/profile): *"Find Elvanse 30mg near E8 1DY, my name is Emma Clarke"*.
Agent address: `agent1qwwq4ywmnwwnzyn6a8yrq4z4338mragmrsqe4jpl2pdvguaj4aw8wg3u4kk`

## Users so far

- **Jaden, our first user.** He has ADHD, and it took him a month to find his medication. We showed
  him PhoneRound and [filmed what he thought](https://rosehacking-stack.github.io/phoneround/#patient).
- **Hackathon testers.** Other people at the hackathon tried it and sent feedback, and we've shipped
  fixes from it all week.
- **Waitlist.** [Open now](https://rosehacking-stack.github.io/phoneround/#join) for patients. Clinics can [get in touch](https://rosehacking-stack.github.io/phoneround/plan.html#interest) too.
  No paying customers yet.

## What works today

| | | How we know |
|---|---|---|
| Rings a real phone, talks and listens | ✅ | Real calls to our own phones. [Watch one](https://rosehacking-stack.github.io/phoneround/demo.mp4#t=71) |
| Understands the spoken answer and gets it held | ✅ | Same call: "three boxes left", held until 6 |
| Rings five pharmacies at once, and asks only one to hold it | ✅ | One real call and four simulated ones |
| Asks about delivery, or if a courier can collect | ✅ | Automated tests of the call. The courier question is new |
| Finds real pharmacies open near you | ✅ | NHS pharmacy data, through the NHS's test service |
| Chat to it in ASI:One | ✅ | [Live on Agentverse, 24/7](https://agentverse.ai/agents/details/agent1qwwq4ywmnwwnzyn6a8yrq4z4338mragmrsqe4jpl2pdvguaj4aw8wg3u4kk/profile) |
| Rings real pharmacies | 🔒 | Built, but switched off until pharmacies agree to take part |

In our calls we play the pharmacist, because we won't test an AI on busy pharmacies without
asking them first. The public website and the 24/7 agent are practice versions: they show the
whole journey with simulated calls and made-up pharmacies, so anyone can try them at any time.
In the video the call is real. The app screen beside it was filmed separately and lined up.

## Who does what

![A patient asks for a medicine. PhoneRound rings five pharmacies. A pharmacist has it and puts it aside. A courier drops it round, or the patient collects it.](docs/user-flow.svg)

## Why phone calls?

Pharmacies are separate businesses, from big chains to single local shops, and each
keeps track of its own stock. No shared system shows the public which of them has a
medicine right now, so during shortages people ring one after another, and some won't
be open at that time or on that day. PhoneRound checks who is open, then makes those
calls at once.

## How it works

```
You (ASI:One) ─Chat Protocol─▶ PhoneRound agent
                                  │ 1. understand request (ASI:One model)
                                  │ 2. postcode → nearest OPEN pharmacies (postcodes.io + NHS API)
                                  │ 3. phone 5 at once (Twilio voice + speech recognition)
                                  │ 4. understand each answer (ASI:One model)
                                  │ 5. ask ONE pharmacy to hold it, and whether it delivers or a courier can collect
                                  ▼ 6. ranked results + live progress back in the chat
```

## More languages, more countries

Medicine shortages aren't only a UK problem, and almost every pharmacy has a phone. We're starting in
the UK, but PhoneRound isn't tied to it.

**Languages: the understanding already works.** We tested the ASI:One model that PhoneRound uses:

| Test | Languages it understood |
|---|---|
| A patient asking for a medicine | Spanish, Polish, French, Arabic, Urdu, Chinese |
| A pharmacist saying if it's in stock | Spanish, French, German, Polish, Italian |
| A pharmacist saying if they'll hold it | Spanish, French, German |

So someone could ask in Urdu while PhoneRound speaks English to the pharmacy. These were written tests.
Today PhoneRound still speaks and replies in English, so the next step is translating its lines.

**Countries: what stays and what changes**

| Stays the same | Changes for each country |
|---|---|
| Calling several pharmacies at once | Where the list of pharmacies comes from |
| Understanding the answers | Postcode or zip code lookup |
| Asking one pharmacy to hold it | The language and voice on the call |
| Ranking and reporting back | Medicine names, and local rules on calls, privacy and prescriptions |

## Under the hood

![PhoneRound system diagram: the website and ASI:One reach one Python engine, which understands, finds, calls, holds and reports, using the ASI:One model, pharmacy data, a voice server and Twilio.](docs/architecture.svg)

| Part | What it does |
|---|---|
| **ASI:One** | Where people meet the agent. It speaks the Agent Chat Protocol, so you can ask for it in plain English |
| **Agentverse** | Hosts the agent 24/7 with a public profile and example prompts |
| **uAgents** | Fetch.ai's framework: the agent's identity, messages and handlers |
| **ASI:One model** (`asi1`) | Understands requests and the pharmacist's spoken answers |
| **Twilio voice** | Places the real calls, speaks with a natural British voice, and turns speech into text |
| **NHS data** | Real pharmacy names, phone numbers and opening hours, including bank holidays. Tested, not used in the public demo |

Real calls have been tested with our own phones. PhoneRound won't ring real pharmacies
until they agree to take part: that needs a setting switched on deliberately.

## Files

| File | What it does |
|---|---|
| `agent.py` | The uAgent. Speaks the Chat Protocol so ASI:One can find and use it |
| `workflow.py` | The plan: understand → find → call → rank → report |
| `pharmacy_finder.py` | Postcode → nearest pharmacies **open now** (NHS API v3 or demo data) |
| `caller.py` | Places the calls (mock or Twilio), only one hold per request |
| `voice_server.py` | What the AI says and hears during a real call (Twilio webhooks) |
| `llm.py` | ASI:One model for understanding, with simple fallbacks |
| `try_local.py` | Test everything in the terminal without uAgents |
| `docs/map/` | Stock heat map of London, with an ADHD look and an HRT look. Example data for now. The plan: every call that finds out what a pharmacy has updates the map, with no patient details |
| `make_voice.py` → `docs/voice/` | Records the website's lines in a natural voice with Kokoro, a free open-source voice model |
| `build_hosted.py` → `hosted/` | Builds the single-file Agentverse-hosted version (deploy with `avctl hosting deploy`) |
| `data/demo_pharmacies.json` | Fictional Hackney pharmacies, open 24/7 so the demo works any time (Ofcom drama phone numbers) |

## Business plan

Free for patients and pharmacies. Clinics get 20 free searches a month, then pay per
search. Sponsors could cover free patient searches, and apps could pay later. This is a plan: there
are no customers or partners yet.

- **First use case:** HRT and ADHD medication.
- **First customers:** private menopause and ADHD clinics.
- **Price to test:** £1.50 a search. It costs us about 50p: 30p in calls at Twilio's list
  prices and an estimated 20p for the AI and its voice.
- **Month 1:** prove it works with one clinic and 10 pharmacies that agree to take calls.
- **Month 3:** 3 paying clinics.
- **Month 6:** 10 paying clinics and GP practices.
- **Month 12:** 50 paying, about £6,000 a month. Then pharmacy apps and more medicines.
- **Later:** a live stock map built from recent calls, so each search needs fewer of them.

Targets, risks and sources are on the [website](https://rosehacking-stack.github.io/phoneround/plan.html).

## Built for

The Fetch.ai London hackathon. PhoneRound is built on the Fetch.ai stack:
uAgents, the Agent Chat Protocol, an Agentverse mailbox, discovery through
ASI:One, and the ASI:One model (`asi1`) for language understanding. The voice
idea grew out of *Sidekick*, an earlier hackathon project of ours (a phone
assistant for older people). PhoneRound itself was written from scratch for
this hackathon.

## Run it yourself

<details>
<summary>Set-up steps: terminal, Agentverse, real phone calls and NHS data</summary>

### 1. Set up (Python 3.10+ required, tested on 3.15)

```bash
cd phoneround
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`: set `AGENT_SEED` to a long random phrase. Add `ASI1_API_KEY` from
https://asi1.ai/dashboard/api-keys.

### 2. Try it in the terminal (mock calls, demo pharmacies)

```bash
python try_local.py "I need Elvanse 30mg, 30 capsules, I'm in E8 1DY, name Emma Clarke"
```

The demo pharmacies are open 24/7, so this works at any hour. Real NHS data
uses each pharmacy's real opening times.

### 3. Put it on Agentverse and chat in ASI:One

```bash
python agent.py
```

1. Open the **inspector link** it prints, then click **Connect → Mailbox**.
2. Wait for: `Successfully registered as mailbox agent in Agentverse` and
   `Manifest published successfully: AgentChatProtocol`.
3. On https://agentverse.ai, open the agent and fill in its profile with the
   **Agentverse README** below. This is what gets ASI:One to pick it.
4. Click **Chat with Agent**, or ask at https://asi1.ai.

Keep `agent.py` running while you demo.

### 4. Real phone calls (Twilio)

1. Make a Twilio account, buy a UK number (trial credit covers it), and copy
   the Account SID and Auth Token.
   - A **trial account can only call verified numbers**. Verify your
     teammates' phones in the Twilio console.
   - Calls begin with a short trial message until you upgrade.
2. Expose the voice server: `ngrok http 8080` (or `cloudflared tunnel --url http://localhost:8080`).
3. In `.env`:
   ```
   CALL_MODE=twilio
   TWILIO_ACCOUNT_SID=...
   TWILIO_AUTH_TOKEN=...
   TWILIO_FROM_NUMBER=+44...
   PUBLIC_BASE_URL=https://xxxx.ngrok-free.app
   DEMO_CALL_NUMBERS=+447700000001,+447700000002
   ```
4. Run `python agent.py`. Teammates' phones ring, and they play pharmacists.
   With N demo phones, the N nearest pharmacies get real calls and the rest are
   simulated, so one phone is never rung several times at once.

**Safety default:** PhoneRound refuses to ring real pharmacy numbers unless
`ALLOW_REAL_PHARMACY_CALLS=true`. Leave it off for the hackathon. With
`DEMO_CALL_NUMBERS` set, calls go to those numbers even when the pharmacy
names come from the real NHS data.

### 5. Real NHS pharmacy data

1. Make a developer account at https://onboarding.prod.api.platform.nhs.uk/
2. **Environment access → Add new application → Integration test → Add APIs
   → "Service search - REST API (Integration Testing Environment)"**. Copy the API key.
3. In `.env`: `PHARMACY_SOURCE=nhs` and `NHS_API_KEY=...`

The finder asks for community pharmacies sorted by distance, then keeps only
those **open right now**, using each pharmacy's NHS opening times (Europe/London).
Bank holiday hours replace the usual ones.

`python set_nhs_key.py` saves the key in `.env` for you without showing it.

Unless calls to real pharmacies are switched on, PhoneRound only lists the real
pharmacies. It never shows a simulated answer against a real pharmacy's name.

### Agentverse README (paste into the agent's profile)

> **PhoneRound: finds a pharmacy that actually has your medicine in stock**
>
> Can't find your prescription because of a shortage? PhoneRound phones the
> nearest open pharmacies for you at the same time, asks if they have it, and
> gets the first one that does to hold it under your name. Works in the UK.
>
> **Try asking:**
> - "Find Elvanse 30mg near E8 1DY, my name is Emma Clarke"
> - "Which pharmacy near SW9 has estradiol gel in stock?"
> - "I need amoxicillin 500mg, 21 capsules, I'm in M1 1AE"
> - "Call pharmacies near me for Concerta 36mg, postcode N7 6AA"
>
> **You get:** live call progress, then ranked results: who has it, how many,
> who is holding it and until when, who expects stock and when, with maps and
> phone numbers.
>
> Tags: pharmacy, medicine shortage, NHS, prescription, UK, healthcare, phone calls

</details>

## Privacy and data protection

A medicine search says something about someone's health, so PhoneRound is built to need very
little and keep almost nothing.

| Data | Why we need it | Who handles it | How long we keep it |
|---|---|---|---|
| **Medicine** | To ask the pharmacy | Twilio, the ASI:One model, the pharmacist | Website searches: deleted 10 minutes after they finish |
| **Postcode** | To find pharmacies nearby | postcodes.io. The pharmacist never hears it | Same |
| **Name** (any name works in the demo) | Only to hold the medicine | Twilio, and one pharmacist at a time, only if they have stock | Same |
| **What the pharmacist says** | To understand the answer | Twilio turns it into text, the ASI:One model reads it | Same |
| **Waitlist email** | To tell you when it launches | Formspree, then our inbox | Until you ask us to delete it |

**In the code today**

- **No recordings.** PhoneRound never asks Twilio to record a call.
- **No patient database.** Website searches live in memory, then get deleted (`web_api.py`).
- **Private details stay out of the call logs.** No names, postcodes or spoken words, and only the last two digits of a number.
- **No tracking.** The website has no adverts, analytics or accounts. The stock map loads its street map from OpenStreetMap.
- **Encrypted on the way.** The website, call server and outside services talk over HTTPS. The phone call itself is an ordinary call.
- **Calls are protected.** Each has a long random ID. Twilio's signature is checked when it's there. If it's missing, the
  request must match a call we placed (`voice_server.py`).
- **Secret keys stay out of GitHub.** They live in a private `.env` file.

**Worth knowing:** Twilio keeps its own log of each call, such as the number and time. If you ask through ASI:One, your
message also passes through ASI:One and Agentverse. If you speak in the browser demo, your browser may use its own speech service.

**Before real patients use it**, we still need to:

- do a data protection impact assessment and register with the ICO
- agree data processing terms with Twilio, ASI:One and our other suppliers
- publish a privacy notice, ask for clear consent, and make deletion easy to request
- meet the NHS standards (DTAC and the Data Security and Protection Toolkit) before working with NHS services

Until then, please use a made-up name in the demo.

## Ethics and limits

- The AI **says it's an AI** at the start of every call.
- It shares the **minimum**: the medicine and, only for a hold, a name.
- It asks **one** pharmacy to hold stock, not all of them.
- It doesn't give medical advice. It checks stock.
- It **never rings a real pharmacy** unless that's deliberately switched on.

## Ideas for next steps

- Split the finder and the caller into separate Agentverse agents, so other
  agents (like Sidekick) can reuse them.
- Watch mode: "nobody has it, so I'll call again tomorrow at 9am".
- Book and pay for the courier too. Today PhoneRound only asks if the pharmacy would hand it to one.
- Dentist mode: the same caller, asking "are you taking NHS patients?"

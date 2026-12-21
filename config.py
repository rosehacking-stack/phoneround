"""All settings come from environment variables (see .env.example)."""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# python.org builds of Python on macOS ship without trusted certificates, which
# breaks HTTPS to Agentverse. Use certifi's bundle unless one is already set.
try:
    import certifi

    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except ImportError:
    pass


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]


# --- Agent -----------------------------------------------------------------
AGENT_NAME = os.getenv("AGENT_NAME", "phoneround")
AGENT_SEED = os.getenv("AGENT_SEED", "")  # REQUIRED: a long random secret phrase
AGENT_PORT = int(os.getenv("AGENT_PORT", "8001"))

# --- ASI:One (the LLM that understands requests and call answers) -----------
ASI1_API_KEY = os.getenv("ASI1_API_KEY", "")
ASI1_BASE_URL = os.getenv("ASI1_BASE_URL", "https://api.asi1.ai/v1")
ASI1_MODEL = os.getenv("ASI1_MODEL", "asi1")

# --- Finding pharmacies ----------------------------------------------------
# "demo"  -> data/demo_pharmacies.json (fictional pharmacies, no keys needed)
# "nhs"   -> NHS Directory of Healthcare Services API v3 (needs NHS_API_KEY)
PHARMACY_SOURCE = os.getenv("PHARMACY_SOURCE", "demo")
NHS_API_KEY = os.getenv("NHS_API_KEY", "")
NHS_API_BASE = os.getenv("NHS_API_BASE", "https://int.api.service.nhs.uk/service-search-api")
MAX_PHARMACIES = int(os.getenv("MAX_PHARMACIES", "5"))

# --- Calling ---------------------------------------------------------------
# "mock"   -> simulated pharmacist answers (no Twilio, free, instant demo)
# "twilio" -> real phone calls through Twilio
CALL_MODE = os.getenv("CALL_MODE", "mock")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")
# Public https URL that reaches voice_server.py (e.g. from ngrok / cloudflared)
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
VOICE_SERVER_PORT = int(os.getenv("VOICE_SERVER_PORT", "8080"))

# SAFETY: calls go to these numbers (teammates playing pharmacists) instead of
# the real pharmacy numbers. Pharmacy i is redirected to number i % len(list).
DEMO_CALL_NUMBERS = _list("DEMO_CALL_NUMBERS")
# Only set this to true when you really mean to phone real pharmacies.
ALLOW_REAL_PHARMACY_CALLS = _bool("ALLOW_REAL_PHARMACY_CALLS", False)

# The voice on real calls. "Polly.Amy-Generative" or "Polly.Amy-Neural" are fallbacks.
TWILIO_VOICE = os.getenv("TWILIO_VOICE", "Google.en-GB-Chirp3-HD-Aoede")

# Live-call button on the website (rings DEMO_CALL_NUMBERS only)
WEB_ORIGINS = [o.strip() for o in os.getenv(
    "WEB_ORIGINS", "https://rosehacking-stack.github.io,http://localhost:8765").split(",") if o.strip()]
WEB_CALL_COOLDOWN_SECONDS = int(os.getenv("WEB_CALL_COOLDOWN_SECONDS", "120"))
WEB_CALLS_PER_DAY = int(os.getenv("WEB_CALLS_PER_DAY", "15"))

CALL_TIMEOUT_SECONDS = int(os.getenv("CALL_TIMEOUT_SECONDS", "150"))
TIMEZONE = "Europe/London"

"""Save your NHS API key in .env without showing it on screen, then check it works."""
import getpass
import re
import subprocess
import sys
from pathlib import Path

import httpx

ENV = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / ".env"

def copied_key() -> str:
    """Wait for Enter, then take the key from the clipboard. It is never printed."""
    while True:
        getpass.getpass("\nOn the NHS page click 'Copy key'. Then click here and press Enter: ")
        key = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
            return key
        print("What you copied doesn't look like a key. Click 'Copy key' again, then press Enter.")


key = copied_key()

text = ENV.read_text()
line = f"NHS_API_KEY={key}"
text = re.sub(r"(?m)^NHS_API_KEY=.*$", line, text) if re.search(r"(?m)^NHS_API_KEY=", text) \
    else text.rstrip("\n") + f"\n{line}\n"
ENV.write_text(text)
print("Saved.")

base = re.search(r"(?m)^NHS_API_BASE=(.+)$", text)
url = base[1].strip() if base else "https://int.api.service.nhs.uk/service-search-api"
r = httpx.get(url, params={"api-version": "3", "search": "*", "$top": "1"}, headers={"apikey": key}, timeout=20)
print("The NHS accepted the key." if r.status_code == 200 else
      f"Saved, but the NHS answered {r.status_code}. Tell Claude this number.")

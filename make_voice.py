"""Records PhoneRound's website lines in a natural voice (docs/voice/).

Uses Kokoro, a free open-source voice model that runs on your own computer.
Needs Python 3.10-3.13, `pip install kokoro-onnx soundfile`, macOS (afconvert),
and kokoro-v1.0.onnx + voices-v1.0.bin from
https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0

Run:  python make_voice.py <folder with the two model files>
Change a line on the website? Change it here too, then run this again.
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

VOICE, SPEED = "bm_george", 1.05
OUT = Path(__file__).parent / "docs" / "voice"
MEDICINES = ["Elvanse 20mg", "Elvanse 30mg", "Elvanse 40mg", "Elvanse 50mg", "Elvanse 60mg", "Elvanse 70mg",
             "Concerta 18mg", "Concerta 36mg", "Concerta 54mg", "Evorel 50 patches", "Evorel 100 patches",
             "Estradot 50 patches", "Estradiol gel 0.06%", "Oestrogel", "Utrogestan 100mg", "Amoxicillin 500mg"]
LINES = [f"Hi there! I'm an AI assistant, ringing for a patient. Just a quick one: have you got any {m} in stock today?"
         for m in MEDICINES] + [
    f"Oh, brilliant, thanks. Could you pop it aside for {who}? They've got a prescription and can come in today. "
    "How long could you keep it for?" for who in ("Emma Clarke", "the patient")] + [
    "That's great, thank you. And do you deliver at all?",
    "No worries. If they sent a courier to pick it up, would you be happy to hand it over?",
    "Sorry, I missed that. Have you got it in stock?",
    "Sorry, I missed that. Could you keep it for them?",
    "Sorry, I missed that. Do you deliver?",
    "Sorry, I missed that. Could a courier collect it, yes or no?",
    "That's really helpful. Thanks so much, bye!",
    "Perfect, so it's on hold, and you can deliver it. I'll let them know. Thanks so much, bye!",
    "Perfect, so it's on hold, and a courier can collect it. I'll let them know. Thanks so much, bye!",
    "Perfect, so it's on hold for them to collect. I'll let them know. Thanks so much, bye!",
    "No worries, I'll tell them to come in soon. Thanks for your help, bye!",
    "Okay, I'll let them know you've got more on the way. Thanks for your help, bye!",
    "Okay, I'll let them know. Thanks for your help, bye!",
]


def spoken(text: str) -> str:
    text = re.sub(r"(\d)\s*mg\b", r"\1 milligrams", text)
    return text.replace("0.06%", "nought point nought six percent")


def main(models: Path) -> None:
    import soundfile as sf
    from kokoro_onnx import Kokoro

    k = Kokoro(str(models / "kokoro-v1.0.onnx"), str(models / "voices-v1.0.bin"))
    OUT.mkdir(exist_ok=True)
    index = {}
    with tempfile.TemporaryDirectory() as tmp:
        for text in LINES:
            name = hashlib.sha256(f"{VOICE}{SPEED}{text}".encode()).hexdigest()[:10] + ".m4a"
            index[text.lower()] = name
            if (OUT / name).exists():
                continue
            audio, rate = k.create(spoken(text), voice=VOICE, speed=SPEED, lang="en-gb")
            wav = Path(tmp) / "line.wav"
            sf.write(wav, audio, rate)
            subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "48000", str(wav), str(OUT / name)], check=True)
            print(f"{len(audio) / rate:4.1f}s  {text[:70]}", flush=True)
    (OUT / "lines.js").write_text("// Made by make_voice.py: which recording goes with which line.\nconst VOICE_LINES = "
                                  + json.dumps(index, indent=1) + ";\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))

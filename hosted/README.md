# PhoneRound: find a pharmacy that actually has your medicine

Can't get your prescription because of a medicine shortage? PhoneRound does the
pharmacy phone-around for you.

## What it does

Tell it the medicine and your postcode. PhoneRound:

1. finds the nearest pharmacies that are **open right now**
2. **phones five of them at the same time** and asks if they have it
3. asks the **first one that has it to hold it** under your name (only one, to be fair to other patients)
4. reports back live as each call finishes, then gives a ranked list: who has it and how many, who is holding it and until when, who expects stock and when, with map links and phone numbers

## What to include in your message

- the medicine and strength, e.g. *Elvanse 30mg*
- your UK postcode, e.g. *E8 1DY*
- optionally your name, so a pharmacy can hold it for you

## Limitations

- This hosted demo uses **fictional pharmacies placed around whatever postcode
  you give**, and the pharmacists' answers are **simulated**. The full version phones real numbers
  through Twilio voice and uses NHS pharmacy data:
  https://github.com/rosehacking-stack/phoneround
- PhoneRound checks stock only. It doesn't give medical advice.

Website: https://rosehacking-stack.github.io/phoneround/

Tags: pharmacy, medicine shortage, NHS, prescription, UK, healthcare, phone calls

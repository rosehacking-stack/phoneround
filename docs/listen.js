// How PhoneRound understands a pharmacist's answer in the browser (simple rules), and picks a voice.
// Used by index.html and call.html. Real calls use caller.py and llm.py.
const WORDS = {two:2,three:3,four:4,five:5,six:6,seven:7,eight:8,nine:9,ten:10,twelve:12,fourteen:14,fifteen:15,twenty:20,thirty:30};
const norm = t => t.toLowerCase().replace(/[\u2018\u2019]/g, "'");
function readStock(said) {
  const t = norm(said).replace(/\bno (problem|worries)\b/g, "").replace(/\bno more (until|till|before)\b/g, "more").replace(/\d+(\.\d+)?\s*(mg|mcg|ml|g|%)/g, "");
  const o = {stock: "unknown", qty: null, expected: null, order: null};
  const no = /\b(no|nope|none|nothing|out of (it|that|stock)|sold out|run out|ran out|(don't|do not|haven't|have not|hasn't|can't|cannot)\b.*\b(have|had|got|get|any|stock)|(don't|haven't)$|not in stock)\b/.test(t);
  const yes = /\b(yes|yeah|yep|yup|we have|we've got|we do|i have|i've got|got (some|it|plenty|loads)|in stock|plenty)\b/.test(t);
  const some = /\b(only|just|half|part of|some but)\b|not (the )?(full|enough|all)/.test(t) && /\b(got|have|has|left|half|\d+)\b/.test(t) && !/\b(none|out of stock|sold out)\b/.test(t);
  if (some && !/^\s*(no|sorry,? no)\b(?!.*\b(only|just)\b.*\b(got|have|left|\d+)\b)/.test(t)) o.stock = "partial";
  else if (no) o.stock = "no";
  else if (yes) o.stock = "yes";
  const day = /\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|next week)\b/.exec(t);
  if (day) o.expected = day[1] === "tomorrow" || day[1] === "next week" ? day[1] : day[1][0].toUpperCase() + day[1].slice(1);
  if (o.stock === "yes" || o.stock === "partial") {
    const n = /\b(\d{1,3})\b(?!\s*(am|pm|:|o'clock))/.exec(t), w = new RegExp("\\b(" + Object.keys(WORDS).join("|") + ")\\b").exec(t);
    o.qty = n ? +n[1] : w ? WORDS[w[1]] : null;
  }
  if (/(can't|cannot|can not|couldn't|unable to) (order|get)/.test(t)) o.order = false;
  else if (/\b(can|could|will|we'll|i'll|happy to)\b.{0,12}\border\b/.test(t)) o.order = true;
  return o;
}
function readHold(said) {
  const t = norm(said).replace(/\bno (problem|worries)\b/g, "yes");
  const no = /\b(no|nope|can't|cannot|can not|won't|don't|unable|not able|not allowed)\b/.test(t);
  const until = /\b(\d{1,2}(?:[:.]\d{2})?\s?(?:am|pm|o'clock)|end of (?:the )?day|closing(?: time)?|we close|tonight|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b/.exec(t);
  const yes = /\b(yes|yeah|yep|yup|sure|ok|okay|of course|certainly|will do|can do|i can|we can|i'll|we'll)\b/.test(t);
  return {agreed: no ? false : yes || until ? true : null, until: no || !until ? null : until[1]};
}

// Browsers start with their oldest voice. Use the most natural British one this device has.
if ("speechSynthesis" in window) speechSynthesis.getVoices();
const bestVoice = () => {
  const score = v => (/natural|neural|premium|enhanced|siri/i.test(v.name) ? 8 : 0) + (/google uk english female/i.test(v.name) ? 6 : /martha|serena|kate|stephanie|sonia|libby/i.test(v.name) ? 4 : /arthur|google/i.test(v.name) ? 3 : 0);
  return speechSynthesis.getVoices().filter(v => /^en[-_]GB/i.test(v.lang)).sort((a, b) => score(b) - score(a))[0];
};
function readDeliver(t) {
  const s = t.toLowerCase();
  let yes = /\b(yes|yeah|yep|sure|of course|we do|we can|can do|no problem|happy to)\b/.test(s) ? true : null;
  if (/\b(no|not|don't|dont|can't|cannot|won't|collect\w*)\b/.test(s) && !/no problem/.test(s)) yes = false;
  const w = s.match(/(this (?:morning|afternoon|evening)|today|tonight|tomorrow(?: morning| afternoon)?|by \d{1,2}(?::\d{2})?\s?(?:am|pm)|monday|tuesday|wednesday|thursday|friday|saturday|sunday)/);
  return {yes, when: yes && w ? w[1] : null};
}
function readCourier(t) {
  const s = t.toLowerCase().replace(/\u2019/g, "'").replace(/\b(no problem|not a problem|no worries|don't mind)\b/g, "yes");
  if (/^\W*(no|nope|sorry|afraid)\b|\bin person\b|\b(can't|cannot|won't|don't|not)\b/.test(s)) return false;
  return /\b(yes|yeah|yep|sure|ok|okay|of course|fine|we can|can do|happy to|as long as|if they)\b/.test(s) ? true : null;
}

// Recorded lines (docs/voice/), so everyone hears the same natural voice on any device.
// One player for every line: phones only let a page keep talking through a player the visitor's tap started.
const linePlayer = new Audio();
function playLine(text, done) {  // false = no recording, so use the device's own voice
  const file = VOICE_LINES[text.toLowerCase()];
  if (!file) return false;
  let over = false;
  const end = ok => { if (!over) { over = true; done(ok); } };
  linePlayer.onended = () => end(true);
  linePlayer.onerror = () => end(false);
  linePlayer.src = "voice/" + file;
  linePlayer.play().catch(e => { if (e.name !== "AbortError") end(false); });
  return true;
}
const stopLine = () => { linePlayer.onended = linePlayer.onerror = null; linePlayer.pause(); };
// Listen in the visitor's own kind of English (American, Irish, Indian...).
const EAR = /^en-/i.test(navigator.language) ? navigator.language : "en-GB";

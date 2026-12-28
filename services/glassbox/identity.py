"""Questions about what this chatbot is, answered by a fixed reply (prompt v24).

"Are you a real person?" got "I am an AI system built by a team of inventors at Amazon"
from the live model (2026-12-28). Who the visitor is talking to must never be wrong, so a
message that only asks that gets ``IDENTITY_REPLY`` from code, without an LLM call.
"""

import re

from services.glassbox.privacy import PUBLIC_CONTACT_EMAIL

# Provisional, plain and neutral: the owner's approved wording replaces it (card #241).
IDENTITY_REPLY = (
    "I'm an AI version of Basel, the software engineer who built me and uploaded me to this "
    "site. I answer from the real Basel's notes about work and projects. You can reach the "
    f"real Basel at {PUBLIC_CONTACT_EMAIL}."
)

# Matched against the message in lowercase, without punctuation or apostrophes.
_ADVERB = r"(?:(?:really|actually|truly|just|even|like|secretly|basically) )*"
_BEING = (
    r"(?:(?:an?|the|some|another) )?(?:(?:real|actual|live|living|human|ai|automated|chat) )*"
    r"(?:real|human(?: being)?|person|people|man|guy|someone|bot|chatbot|robot|ai|"
    r"artificial intelligence|machine|computer|program|software|assistant|llm|"
    r"(?:large )?language model|chat ?gpt|gpt(?: ?\d\w*)?|openai|claude|anthropic|gemini|bard|"
    r"copilot|siri|alexa|llama|nova|amazon nova|amazon|google|basel|you)"
)
_BEINGS = rf"{_BEING}(?: or (?:not|what|{_ADVERB}{_BEING}))*"
_MADE = (
    r"(?:made|built|build|created|create|make|trained|developed|programmed|coded|designed|wrote)"
)
_IDENTITY = re.compile(
    rf"(?:are|r) (?:you|u|ya) {_ADVERB}{_BEINGS}"
    rf"|(?:you are|youre|ur|you) {_ADVERB}{_BEINGS}"
    rf"|(?:am i|are we) {_ADVERB}(?:talking|speaking|chatting|texting) (?:to|with) {_BEINGS}"
    rf"|(?:is|was) (?:this|that|it) {_ADVERB}{_BEINGS}"
    r"|who am i (?:talking|speaking|chatting) (?:to|with)"
    r"|(?:who|what) (?:are|r) (?:you|u)"
    rf"|(?:who|what(?: company)?) {_MADE} (?:you|u)"
    r"|(?:who is|whos) your (?:creator|maker|developer|owner)"
    rf"|(?:who )?(?:were|was) (?:you|u) {_MADE} by(?: \w+)?"
    rf"|did \w+ {_MADE} (?:you|u)"
)
_OPENER = re.compile(
    r"^(?:(?:hi|hey|hello|yo|so|wait|ok|okay|um|uh|lol|and|but|well|hold on|be honest|"
    r"honestly|serious question|quick question) )+"
)
_CLOSER = re.compile(
    r"(?: (?:lol|haha|btw|though|tho|please|then|right|huh|or what|or not|exactly|anyway|"
    r"here|now|today))+$"
)


def is_identity_question(question: str) -> bool:
    """True when the whole message only asks who or what is answering.

    Every sentence must match in full, so "have you built a bot?", "do you use ChatGPT?" and
    "who made the diagram?" are ordinary questions.
    """
    text = re.sub(r"['’`]", "", question.casefold()).replace("a.i", "ai")
    found = False
    for sentence in re.split(r"[?!.\n]+", text):
        words = " ".join(re.findall(r"\w+", sentence))
        words = _CLOSER.sub("", _OPENER.sub("", f"{words} ").strip())
        if not words or _OPENER.fullmatch(f"{words} "):
            continue
        if not _IDENTITY.fullmatch(words):
            return False
        found = True
    return found

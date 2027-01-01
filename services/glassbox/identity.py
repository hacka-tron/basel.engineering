"""Who is answering: a fixed reply, and a check on what the model says (prompt v24).

The live model once answered "Are you a real person?" with a false maker (2026-12-28).
Who the visitor is talking to must never be wrong, so:

* a message that only asks that gets a fixed reply from code (:func:`identity_reply`),
  without an LLM call;
* any other answer that makes a false claim about it is replaced by ``PLAIN_IDENTITY_REPLY``
  before it is sent (:func:`false_identity`, applied by ``answer_gate.py``), because no list
  of questions covers every way to ask.
"""

import re

from services.glassbox.privacy import PUBLIC_CONTACT_EMAIL

# The owner's wording (2026-12-29, card #241). It opens with "No", so it answers only a
# question whether this is a person, the real Basel or another product.
IDENTITY_REPLY = (
    "No, I'm an AI version of Basel, living on a very small server. The real one is human and "
    "has an inbox. I'm just the one who's always awake."
)
# For the others: "are you a bot?" (yes), "who made you?", "who are you?", "human or bot?".
PLAIN_IDENTITY_REPLY = (
    "I'm an AI version of Basel, the software engineer who built me and uploaded me to this "
    "site. I answer from the real Basel's notes about work and projects. You can reach the "
    f"real Basel at {PUBLIC_CONTACT_EMAIL}."
)

# Questions are matched in lowercase, without punctuation or apostrophes.
_ADVERB = r"(?:(?:really|actually|truly|just|even|like|secretly|basically) )*"
_BEING = (
    r"(?:(?:an?|the|some|another) )?(?:(?:real|actual|live|living|human|ai|automated|computer) )*"
    r"(?:real|fake|human(?: being)?|person|someone|bot|chatbot|robot|ai|"
    r"artificial intelligence|machine|computer|program|llm|(?:large )?language model|basel|you)"
)
_PRODUCT = (
    r"(?:chat ?gpt|gpt(?: ?\d\w*)?|openai|claude|gemini|copilot|siri|alexa|llama|amazon nova)"
)
_BEINGS = rf"{_BEING}(?: or (?:not|what|{_ADVERB}{_BEING}))*"
_MADE = r"(?:made|make|built|build|created|create|trained|developed|programmed|coded|designed)"
_ABOUT_YOU = (
    rf"(?:are|r) (?:you|u|ya) {_ADVERB}(?:{_BEINGS}|{_PRODUCT})"
    rf"|(?:you are|youre|ur) {_ADVERB}(?:{_BEINGS}|{_PRODUCT})"
    rf"|(?:am i|are we) {_ADVERB}(?:talking|speaking|chatting) (?:to|with) (?:{_BEINGS}|{_PRODUCT})"
    r"|who am i (?:talking|speaking|chatting) (?:to|with)"
    r"|(?:who|what|which ai) (?:are|r) (?:you|u)"
    rf"|(?:who|what company) {_MADE} (?:you|u)(?: \w+ or \w+)?"
    rf"|(?:who )?(?:are|were) (?:you|u) {_MADE} by(?: \w+)?"
    rf"|did \w+ {_MADE} (?:you|u)"
)
_IDENTITY = re.compile(_ABOUT_YOU)
# "Is this real?" points at the page only when nothing was said before it.
_FIRST_IDENTITY = re.compile(rf"{_ABOUT_YOU}|is (?:this|basel) {_ADVERB}{_BEINGS}")
_OPENER = re.compile(
    r"^(?:(?:hi|hey|hello|yo|so|wait|ok|okay|um|uh|lol|and|but|well|hold on|be honest|"
    r"honestly|serious question|quick question) )+"
)
_CLOSER = re.compile(
    r"(?: (?:lol|haha|btw|though|tho|please|then|right|huh|or what|or not|exactly|anyway|"
    r"here|now|today))+$"
)


def is_identity_question(question: str, *, follow_up: bool = False) -> bool:
    """True when the whole message only asks who or what is answering.

    Every sentence must match in full, so "have you built a bot?", "do you use ChatGPT?" and
    "who made the diagram?" are ordinary questions. In a ``follow_up``, "is this real?" is
    about the conversation, so only the forms that say "you" (or "who am I talking to") count.
    """
    return every_sentence_matches(_IDENTITY if follow_up else _FIRST_IDENTITY, question)


# What "No, I'm an AI version of Basel" answers: a person, the real Basel or a product.
_PERSON = (
    r"(?:(?:an?|the|some|another) )?(?:(?:real|actual|live|living|human) )*"
    r"(?:real|human(?: being)?|person|someone|basel|you)"
)
_NOT_ME = rf"{_ADVERB}(?:{_PERSON}|{_PRODUCT})(?: or (?:not|what))?"
_ANSWERED_BY_NO = re.compile(
    # "Is this real?" and "is Basel real?" are not answered by "No".
    rf"(?:are|r|am|is) (?:you|u|ya|i|we|this(?! (?:\w+ )?real$)) "
    rf"(?:{_ADVERB}(?:talking|speaking|chatting) (?:to|with) )?{_NOT_ME}"
    rf"|(?:are we|youre|ur|you are) "
    rf"(?:{_ADVERB}(?:talking|speaking|chatting) (?:to|with) )?{_NOT_ME}"
)


def identity_reply(question: str) -> str:
    """The fixed reply to an identity question: the owner's line where its "No" is true."""
    if every_sentence_matches(_ANSWERED_BY_NO, question):
        return IDENTITY_REPLY
    return PLAIN_IDENTITY_REPLY


def every_sentence_matches(pattern: re.Pattern, question: str) -> bool:
    """True when each sentence, without its opening and closing words, matches in full."""
    text = re.sub(r"['’`]", "", question.casefold()).replace("a.i", "ai")
    found = False
    for sentence in re.split(r"[?!.\n]+", text):
        words = " ".join(re.findall(r"\w+", sentence))
        words = _CLOSER.sub("", _OPENER.sub("", f"{words} ").strip())
        if not words or _OPENER.fullmatch(f"{words} "):
            continue
        if not pattern.fullmatch(words):
            return False
        found = True
    return found


_AI = (
    r"(?:ai|a\.i\.|artificial intelligence|virtual|digital|computer|(?:large )?language)"
    r"[ -](?:powered |based |language )*"
    r"(?:system|model|assistant|chat ?bot|bot|program|agent|tool)"
)
_I_AM = r"\bI(?: am|['’]m)(?: (?:just|only|really|actually|basically|simply|indeed|also))?"
_FALSE_IDENTITY = re.compile(
    # "I am an AI system ...", "I'm just a language model", "I'm a chatbot".
    rf"{_I_AM} an? (?:{_AI}|chat ?bot|robot)\b(?! version of)"
    # "I'm a real person", "I'm human", "I'm not an AI".
    rf"|{_I_AM} (?:a |an )?(?:real |actual |living )?(?:human(?: being)?|person)\b"
    r"(?! (?:who|that|version)\b)"
    rf"|{_I_AM} not (?:an AI|a bot|a robot|a chat ?bot|a machine|a (?:computer )?program)\b"
    r"|\b(?:me|I am|I['’]m),? the real Basel\b"
    # "I was built by ...", "this chatbot was made by ...": only Basel did.
    r"|\b(?:I(?: was| am|['’]m)|(?:chat ?bot|assistant|this AI|this bot) (?:was|is))"
    r"(?: (?:originally|actually|an AI))? "
    r"(?:built|made|created|trained|developed|programmed) by (?!(?:the real )?(?:Basel|me)\b)"
    # Without "made": "Learning AWS made me a better engineer."
    r"|\b(?:Amazon|AWS|OpenAI|Anthropic|Meta) "
    r"(?:built|created|trained|developed|programmed) me\b",
    re.IGNORECASE,
)


def false_identity(sentence: str) -> bool:
    """True when a sentence gives this chatbot a false identity or a false maker."""
    return _FALSE_IDENTITY.search(sentence) is not None

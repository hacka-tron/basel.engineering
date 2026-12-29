"""What happens to a visitor's messages: a fixed, true reply (prompt v27, card #240).

The model answered "Do you store what I type here?" with "I don't store what you type",
which is false (``answer_log.py`` keeps questions and answers). On About Basel no source
covers it at all, so neither the prompt nor the docs can make that answer certain. A
message that only asks this gets ``PRIVACY_REPLY`` from code, without an LLM call. In any
other answer, a sentence that claims the opposite becomes the same reply
(:func:`false_privacy`, applied by ``answer_gate.py``).
"""

import re

from services.glassbox.answer_log import DEFAULT_RETENTION_DAYS
from services.glassbox.identity import every_sentence_matches

# Seven days in the browser: EXPIRY_MS in frontend/src/lib/conversation.ts.
PRIVACY_REPLY = (
    f"Questions and answers on this site are logged and kept for {DEFAULT_RETENTION_DAYS} days. "
    "Emails, phone numbers and government IDs are masked before they are saved, and the log "
    "holds no IP address. The chat itself is kept in your browser for up to 7 days, or until "
    "you start a new chat."
)

_CHAT = (
    r"(?:(?:what|anything|everything|whatever|the (?:questions|messages|things|stuff)) (?:i|we) "
    r"(?:am |have |just )?(?:type|typed|write|wrote|say|said|ask|asked|send|sent|enter|typing|"
    r"writing|asking|sending)"
    r"|(?:any of |all )?(?:my|our) (?:chats?|messages|questions|conversations?|data|info|"
    r"information|inputs?|(?:chat |search )?history|chat logs?)"
    r"|(?:this|the) (?:chat|conversation))"
)
_KEEP = r"(?:store|save|keep|log|record|collect|retain|track)"
_KEPT = r"(?:stored|saved|kept|logged|recorded|collected|retained|tracked)"
_STATE = rf"(?:{_KEPT}|private|public|confidential|anonymous|secret|visible|monitored)"
_YOU = r"(?:you(?: guys)?|(?:this|the|your) (?:site|website|page|chat|chatbot|bot))"
_WHERE = (
    r"(?: (?:here|you|anywhere|somewhere|in|into|to|on|this|the|your|chat|box|site|page|bot|"
    r"server|servers|database|private|for|long|or not|afterwards?|when i (?:close|leave) "
    r"(?:the|this|your) (?:tab|page|site|browser)))*"
)
_PRIVACY = re.compile(
    rf"(?:(?:do|does|are|is|will) {_YOU} (?:{_KEEP}|storing|saving|keeping|logging|recording)"
    rf"(?: (?:an?|any) (?:record|log|copy|history) of)? {_CHAT}"
    rf"|(?:is|are|will|does|do) {_CHAT}{_WHERE} (?:(?:be|being|get|stay) )?{_STATE}"
    rf"|what (?:happens to|do you do with) {_CHAT}"
    rf"|(?:how long|where) (?:do|does|will|is|are) (?:{_YOU} {_KEEP} )?{_CHAT}"
    rf"(?: (?:be )?(?:{_KEPT}|go))?"
    rf"|(?:who|(?:can|could|does|will) (?:anyone|anybody|someone|somebody|people|other people|"
    rf"basel|you))(?: else)? (?:can |could )?(?:read|reads|see|sees|view|access) {_CHAT})"
    rf"{_WHERE}"
)


def is_privacy_question(question: str) -> bool:
    """True when the whole message only asks what happens to the visitor's own messages."""
    return every_sentence_matches(_PRIVACY, question)


_YOURS = (
    r"(?:your (?:\w+ )?(?:chats?|messages?|questions?|conversations?|data|info|information|inputs?)"
    r"|what you (?:type|write|say|ask|send|enter)"
    r"|(?:any )?(?:personal|visitor|user) (?:data|info\w*)"
    r"|(?:our|this|the|about) (?:chats?|conversations?))"
)
_FALSE_CLAIM = re.compile(
    rf"\b(?:do not|don['’]?t|does not|doesn['’]?t|never|not|nor) "
    rf"(?:\w+ )?(?:{_KEEP}|share|{_KEPT}|shared)\b[^.!?\n]{{0,40}}?\b{_YOURS}\b"
    rf"|\b{_YOURS}\b[^.!?\n]{{0,30}}? (?:not|never) (?:\w+ )?(?:{_KEPT}|shared)\b"
    rf"|\bnothing (?:about )?[^.!?\n]{{0,40}}? (?:is|gets) {_KEPT}\b"
    rf"|\b(?:this|your|our|the) (?:chat|conversation) is (?:\w+ )?private\b"
    rf"|\b(?:are|is) not (?:stored|saved|kept) (?:server-side|on (?:the|a|my) server)\b"
    rf"|\bonly you can (?:read|see|view|access)\b",
    re.IGNORECASE,
)


def false_privacy(sentence: str) -> bool:
    """True when a sentence says the visitor's messages are not kept, not shared or private."""
    return bool(_FALSE_CLAIM.search(sentence))

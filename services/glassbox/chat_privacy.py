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
from services.glassbox.limits import RATE_WINDOW_MS

# Seven days from the last message, per topic: EXPIRY_MS in frontend/src/lib/conversation.ts.
# "AI models on Amazon Web Services" covers any model Bedrock serves (configmap-app.yaml).
PRIVACY_REPLY = (
    f"Questions and answers are logged for {DEFAULT_RETENTION_DAYS} days, with emails, phone "
    "numbers and government IDs masked and no IP address. Basel can read that log. Your IP "
    "address is used only to limit how many questions you can ask, and a scrambled form of it "
    f"is kept until {RATE_WINDOW_MS // 60_000} minutes after your last one. Questions also go to "
    "AI models on Amazon Web Services to write the answer. Each topic's chat is saved in your "
    "browser, and expires 7 days after its last message or when you press New chat there."
)

_CHAT = (
    r"(?:(?:what|anything|everything|whatever|the (?:questions|messages|things|stuff)) (?:i|we) "
    r"(?:am |have |just )?(?:type|typed|write|wrote|say|said|ask|asked|send|sent|enter|typing|"
    r"writing|asking|sending)"
    r"|(?:any of |all )?(?:my|our) (?:chats?|messages|questions|conversations?|data|info|"
    r"information|inputs?|(?:chat |search )?history|chat logs?)"
    r"|(?:my|our) (?:ip(?: address)?|email|(?:personal|private) (?:data|info|information))"
    r"|(?:any |personal |private )*(?:data|info|information) (?:about|on|from) (?:me|us|visitors)"
    r"|(?:this|the) (?:chat|conversation))"
)
_KEEP = r"(?:store|save|keep|log|record|collect|retain|track)"
_KEPT = r"(?:stored|saved|kept|logged|recorded|collected|retained|tracked)"
_SEND = r"(?:share|send|sell|use|train(?: \w+){0,3} (?:on|with))"
_SENT = r"(?:shared|sent|sold|used)"
_STATE = (
    rf"(?:{_KEPT}|{_SENT}|going|private|public|confidential|anonymous|secret|visible|monitored)"
)
_YOU = r"(?:you(?: guys)?|(?:this|the|your) (?:site|website|page|chat|chatbot|bot))"
_WHERE = (
    r"(?: (?:here|you|anywhere|somewhere|in|into|to|on|this|the|your|chat|box|site|page|bot|"
    r"server|servers|database|private|for|long|or not|afterwards?|with|by|a|an|any|anyone|anybody|"
    r"else|other|others|third|part(?:y|ies)|compan(?:y|ies)|openai|chatgpt|amazon|aws|google|"
    r"microsoft|train|training|used|ai|llm|models?|it|and|or|when i (?:close|leave) "
    r"(?:the|this|your) (?:tab|page|site|browser)))*"
)
_PRIVACY = re.compile(
    rf"(?:(?:do|does|are|is|will) {_YOU} (?:{_KEEP}|{_SEND}|storing|saving|keeping|logging|"
    rf"recording|collecting|sharing|sending|selling|using|training on)"
    rf"(?: (?:an?|any) (?:record|log|copy|history) of)? {_CHAT}"
    rf"|(?:is|are|will|does|do) {_CHAT}{_WHERE} (?:(?:be|being|get|stay) )?{_STATE}"
    rf"|what (?:happens to|do you do with) {_CHAT}"
    rf"|what(?: (?:kind of |sort of |personal |private )*(?:data|info|information))? (?:do|does) "
    rf"{_YOU} {_KEEP} (?:about|on|from) (?:me|us|visitors)"
    rf"|(?:how long|where) (?:do|does|will|is|are) (?:{_YOU} {_KEEP} )?{_CHAT}"
    rf"(?: (?:be )?(?:{_KEPT}|go))?"
    rf"|(?:who|(?:can|could|does|will) (?:anyone|anybody|someone|somebody|people|other people|"
    rf"basel|you|openai|amazon|aws|google|microsoft))(?: else)? (?:can |could )?"
    rf"(?:read|reads|see|sees|view|access|get|gets) {_CHAT})"
    rf"{_WHERE}"
)


def is_privacy_question(question: str) -> bool:
    """True when the whole message only asks what happens to the visitor's own messages."""
    return every_sentence_matches(_PRIVACY, question)


_YOURS = (
    r"(?:your (?:\w+ )?(?:chats?|messages?|questions?|conversations?|data|info|information|inputs?)"
    r"|what you (?:type|write|say|ask|send|enter)"
    r"|(?:our|this|the|about) (?:chats?|conversations?))"
)
# "User data" alone may be about a project of mine, so it counts only after this subject.
_SITE = r"\b(?:I|we|(?:this|the) (?:site|website|chat|chatbot))"
_NOT = r"(?: not| never|n['’]?t)"
# "is not stored in your chat" is about where, not whether.
_GAP = r"(?:(?!\bin your\b)[^.!?\n]){0,40}?"
_FALSE_CLAIM = re.compile(
    rf"\b(?:do not|don['’]?t|does not|doesn['’]?t|never|not|nor) "
    rf"(?:\w+ )?(?:{_KEEP}|share|sell|use|{_KEPT}|{_SENT})\b{_GAP}\b{_YOURS}\b"
    rf"|\b{_YOURS}\b[^.!?\n]{{0,30}}?{_NOT} (?:\w+ )?(?:{_KEPT}|{_SENT}|go|leave)\b"
    rf"|\b{_YOURS}(?: itself)? (?:only )?(?:stays?|(?:is|are) (?:stored|saved|kept) only)\b"
    rf"|{_SITE}(?: do| does)?{_NOT} (?:\w+ )?(?:{_KEEP}|share|sell) (?:any )?"
    rf"(?:personal |visitor |user )(?:data|info\w*)\b"
    rf"|{_SITE} (?:{_KEEP}|share|sell)s? no (?:\w+ )?(?:data|info\w*)\b"
    rf"|\b(?:save|store|keep)s? (?:the|your|this) (?:chat|conversation|messages)[^.!?\n]{{0,60}}?"
    rf",? not (?:in|on)\b"
    rf"|\bnothing (?:you |about (?:you|conversations?|this chat)\b)[^.!?\n]{{0,40}}? (?:is|gets) "
    rf"(?:{_KEPT}|{_SENT})\b"
    rf"|\b(?:this|your|our|the) (?:chat|conversation) is (?:\w+ )?private\b"
    rf"|\b(?:are|is) not (?:stored|saved|kept) (?:server-side|on (?:the|a|my) server)\b"
    rf"|\bonly you can (?:read|see|view|access)\b",
    re.IGNORECASE,
)


def false_privacy(sentence: str) -> bool:
    """True when a sentence says the visitor's messages are not kept, not shared or private."""
    return bool(_FALSE_CLAIM.search(sentence))

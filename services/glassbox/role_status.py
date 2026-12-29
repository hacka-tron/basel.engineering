"""My latest job, worded so that it stays true over time (prompt v27, card #241).

The notes say what I did and when I started, and nobody updates them daily, so an answer
gives the most recent job and never today's status. The notes, the hints (``answer_shape.py``)
and the approved answers say "most recently", but Nova Lite still wrote "I'm currently on the
team at <Company>" for one question in eight about work. :func:`timeless` rewords such a
sentence before it is sent (``answer_gate.py``).
"""

import re

_LATEST = r"(?:Microsoft|Azure)"
_NOW = r"(?:(?:still|currently|now|presently|also) )*"
_PAST = {
    "work": "worked",
    "own": "owned",
    "lead": "led",
    "build": "built",
    "maintain": "maintained",
    "operate": "operated",
    "manage": "managed",
    "design": "designed",
    "use": "used",
    "write": "wrote",
    "run": "ran",
    "is": "was",
    "are": "were",
    "include": "included",
    "includes": "included",
}
_VERB = "(?:work|own|lead|build|maintain|operate|manage|design|use|write|run)"
# "At <Company>, I use ...", "my stack at <Company> includes ...": only the tense changes.
_PRESENT = re.compile(
    rf"(?P<before>\bat {_LATEST}(?: \w+)?,? I ){_NOW}(?P<verbs>{_VERB}(?: and {_VERB})?)\b"
    rf"|(?P<my>\bmy (?:[\w#+./-]+ ){{1,5}}at {_LATEST} ){_NOW}(?P<be>is|are|includes?)\b",
    re.IGNORECASE,
)
# "I'm (currently) a <title> at <Company>", "I work at <Company>". "I'm an engineer with six
# years at <Company>" and "... who worked at <Company>" are history.
_HISTORY = r"(?:years?|who|worked|was|were|been|built|used|previously|formerly|experience|with)"
_TODAY = re.compile(
    rf"(?:\bYes,? )?\bI(?:(?P<am> am|['’]m) {_NOW}"
    r"(?=(?:an?|the|on|at|in|part|employed|working|based)\b)"
    rf"| {_NOW}work (?=(?:at|for|on|in|with)\b))"
    rf"(?=(?:(?!\b{_HISTORY}\b)[^.!?\n])*?\b{_LATEST}\b)",
    re.IGNORECASE,
)
# "I've been there since <month year>".
_SINCE = re.compile(
    r"\bI(?:['’]ve| have) been (?P<what>(?:[^.!?,\n]{1,60} )?)since (?P<when>(?:\w+ )?20\d\d)\b",
    re.IGNORECASE,
)
_CURRENT = re.compile(r"\bmy current (?=(?:job|role|position|employer|company|team)\b)", re.I)


def _past(match: re.Match) -> str:
    words = (match["verbs"] or match["be"]).lower().split()
    return (match["before"] or match["my"]) + " ".join(_PAST.get(word, word) for word in words)


def _started(match: re.Match) -> str:
    title = "as " if re.match(r"an? ", match["what"]) else ""
    return f"I started {title}{match['what']}in {match['when']}"


def _recently(match: re.Match) -> str:
    most = "most" if match.string[: match.start()].strip() else "Most"
    return f"{most} recently I've {'been' if match['am'] else 'worked'} "


def timeless(sentence: str) -> str:
    """``sentence`` without a claim that my latest job is my job today."""
    sentence = _TODAY.sub(_recently, sentence)
    sentence = _SINCE.sub(_started, sentence)
    return _PRESENT.sub(_past, _CURRENT.sub("my most recent ", sentence))

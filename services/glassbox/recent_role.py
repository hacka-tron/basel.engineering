"""Whether the latest role on the resume is still on: a fixed line, and a check (card #301).

The notes give roles and when they started. They are not a status page, so no answer may
read one out of them, in either direction:

* a message that only asks that gets the owner's approved line from code, without an LLM
  call. The line lives in the private examples file (``fewshot.py``, ``RECENT_ROLE_ID``);
  without it nothing here applies;
* in any other answer, a sentence that claims it becomes the same line (:func:`checked_role`,
  applied by ``answer_gate.py``), because a visitor's own words can lead the model there.

"What's your current role?" and "why ...?" are ordinary questions, and so is any question
about an earlier employer.
"""

import re

from services.glassbox.fewshot import get_examples
from services.glassbox.identity import every_sentence_matches

_LATEST = r"(?:microsoft|msft|(?:the )?(?:core )?azure(?: team)?)"
_EMPLOYER = re.compile(
    rf"\b(?:(?P<latest>{_LATEST})|google|youtube|fitbit|nationwide)\b", re.IGNORECASE
)

# Questions are matched in lowercase, without punctuation or apostrophes.
_WHO = r"(?:you|u|ya|he|(?:the )?(?:real )?basel)"
_WHOSE = r"(?:your|ur|his|basels|the|that|this)"
_NOW = r"(?:still|currently|presently|now|actually|really|even|already|officially|just|both)"
_JOB = r"(?:job|role|position|company|employer|team|gig|work)"
_NAMED = rf"(?:(?:a |the )?{_JOB} (?:at|with) )?{_LATEST}"
_OLD = r"(?:current|present|last|latest|most recent|recent|day)"
_THERE = rf"(?:there|{_WHOSE} (?:{_OLD} )?{_JOB}(?: (?:at|with) (?:{_LATEST}|there))?)"
_PLACE = rf"(?:{_WHOSE} )?(?:{_NAMED}|{_THERE})"
_AT = rf"(?:(?:at|for|with|on|in) {_PLACE}|there)"
_WORKING = (
    r"(?:work|works|working|employed|(?:an? )?(?:full time )?(?:employee|(?:software )?engineer))"
)
_GO = r"(?:leave|left|leaving|quit|quitting|resign|resigned|depart|departed|finish|finished|exit)"
_OUT = r"(?:laid off|let go|fired|terminated|made redundant)"
_STOP = r"(?:stop|stopped|finish|finished|end|quit) (?:working|being)"
_TAIL = (
    r"(?: (?:any ?more|any longer|still|yet|currently|already|right now|at (?:the|this) moment|"
    r"these days|as of (?:now|today)|now|today|this (?:week|month|year)|recently|or (?:not|no|"
    r"did you leave|have you left|are you gone)))*"
)
_STATUS = re.compile(
    rf"(?:(?:(?:do|does|are|is|r) )?{_WHO} (?:{_NOW} )*{_WORKING}(?: {_AT})?"
    rf"|(?:(?:are|is|r) )?{_WHO} (?:{_NOW} )*(?:{_AT}|unemployed|jobless|between jobs|gone)"
    rf"|(?:{_NOW} )+(?:{_WORKING} )?{_AT}"
    rf"|(?:(?:when|since when|what date) )?(?:did|do|does|have|has|are|is|will|had|were|was) "
    rf"{_WHO} (?:{_NOW} )*(?:(?:be|been|get|got|gotten|being|going to) )?"
    rf"(?:{_GO}|{_STOP}|{_OUT})(?: (?:from |{_AT}|{_PLACE}|{_WHOSE})*)?(?: ?{_PLACE}| {_AT})?"
    rf"|{_WHO} (?:{_NOW} )*(?:left|quit|resigned)(?: (?:from )?{_PLACE})?"
    rf"|(?:when|what|whats|when is|when was|what is|what was)(?: (?:is|was))? {_WHOSE} "
    rf"(?:last day|end date|leave date|leaving date|final day)(?: (?:at|with|in) {_PLACE})?"
    rf"|(?:when )?(?:did|does|has|is|will) {_WHOSE} (?:{_OLD} )?(?:{_JOB}|time|stint|contract)"
    rf"(?: (?:at|with) (?:{_LATEST}|there))? (?:{_NOW} )*(?:end|ended|ending|over|ongoing|finish|"
    rf"finished|active|stop)"
    rf"|do {_WHO} (?:{_NOW} )*have a job"
    rf"|(?:is|are) (?:{_LATEST}|that|this|it) (?:{_NOW} )*(?:{_WHOSE} )?(?:{_OLD} )?"
    rf"(?:{_JOB}|where {_WHO} (?:{_NOW} )*work)"
    rf"|(?:until|till) when (?:did|do|were|are) {_WHO} (?:work |working )?{_AT})"
    rf"{_TAIL}"
)

# "Are you still there?" alone asks whether the chat works.
_ON_A_JOB = re.compile(
    r"\b(?:work\w*|jobs?|role|company|employ\w*|unemployed|jobless|leav\w+|left|quit\w*|resign\w*|"
    r"laid|fired|let go|last day|end date)\b",
    re.IGNORECASE,
)

# What an answer may not say. "There" counts only when the talk is about the latest role.
_I = r"\b(?:I|he|Basel)"
_BE = r"(?:['’]m| am|['’]s| is)"
_ADV = r"(?:still|currently|presently|now|actually|indeed|also|officially|no longer|not)"
_TITLE = r"(?:an? |the )?(?:[\w-]+ ){0,4}(?:engineer|developer|swe|lead|employee)"
_ASIDE = r"(?:,? (?:in|based in) [A-Z]\w+(?:, WA)?,?| \([^)]*\)|,)?"
_PRESENTLY = r"(?:currently|still|presently|now|right now|at the moment|these days|today)"
# "I'm a <title> at <latest>" and "I work on" only need another tense, so they keep their content.
_TITLED = re.compile(
    rf"\bI(?:['’]m| am)(?: (?:still|currently|presently|now))?(?= (?:an? )(?:[\w-]+ ){{0,4}}"
    rf"(?:engineer|developer){_ASIDE}(?: working)? (?:at|with|for|on) (?:the )?{_LATEST}\b)",
    re.IGNORECASE,
)


# "I left there", not "there is ...".
_THERE_AT = r"there\b(?!['’]s| (?:is|are|was|were)\b)"


_GONE = (
    r"(?:left|leaving|quit|quitting|resigned from|departed(?: from)?|parted ways with|"
    r"moved on from|moving on from|(?:was |been |got )?(?:laid off|let go|fired)(?: from| by)?|"
    r"stopped working|finished(?: up)?)"
)
_SINCE = re.compile(r"(?:,? where I['’]ve been)?,? since ((?:\w+ )?\d{4})\b")
_WORK_ON = re.compile(r"\bI(?: currently| still)? work on\b(?=[^.!?]*\bazure\b)", re.IGNORECASE)
# "At <latest> I use C#" says the same of today, one verb at a time.
_DONE = {
    "use": "used",
    "using": "used",
    "build": "built",
    "building": "built",
    "lead": "led",
    "leading": "led",
    "own": "owned",
    "work": "worked",
    "working": "worked",
    "operate": "operated",
    "maintain": "maintained",
    "manage": "managed",
    "design": "designed",
    "write": "written",
}
_DOING = re.compile(
    rf"\bI(?:['’]m| am)?(?: (?:currently|still|now|also|mainly))* "
    rf"({'|'.join(_DONE)})\b(?: and ({'|'.join(_DONE)})\b)?"
)
_CURRENT = re.compile(
    r"\b(my) (?:current|present) (job|role|position|employer|company|team)\b", re.IGNORECASE
)
_HELD = {
    "is": "has been",
    "are": "have been",
    "includes": "has included",
    "include": "have included",
}
_MY_STACK = re.compile(
    rf"\b(my (?:[\w#+./-]+ ){{1,5}}at {_LATEST}) ({'|'.join(_HELD)})\b", re.IGNORECASE
)
_IS_MY = re.compile(r"(?<=\S)(?: is|['’]s) (?=my (?:primary|main)\b)")


def _claims(there: bool) -> re.Pattern:
    place = rf"(?:{_LATEST}|{_THERE_AT})" if there else _LATEST
    at = rf"(?:at|for|with|on|in) {_LATEST}"
    at = rf"(?:{at}|{_THERE_AT})" if there else rf"(?:{at})"
    near = r"[^.!?,;]{0,60}?"
    return re.compile(
        # Still on.
        rf"{_I}{_BE}(?: {_ADV})* (?:{_TITLE}{_ASIDE} )?(?:(?:working|employed|based) )?"
        rf"(?:as {_TITLE} )?{at}\b"
        rf"|{_I}(?:{_BE})? (?:still|currently|presently|now) {near}\b{at}\b"
        rf"|\b(?:currently|right now|at the moment|these days|today|at present),? "
        rf"{_I}{near} {at}\b"
        rf"|{_I} (?:also )?works? (?:as {_TITLE} )?{at}\b"
        rf"|{_I} (?!worked|was|started|joined){near} {at}\b{near} (?:right now|at the moment|"
        r"these days|to this day|as of today|currently)\b"
        rf"|{_I}(?:['’]ve| have|['’]s| has) (?:been|worked) {near}\b{at}\b[^.!?;]{{0,40}}?\bsince\b"
        rf"|\bsince (?:\w+ )?\d{{4}},? {_I}(?:['’]ve| have) [^.!?;]{{0,60}}?\b{at}\b"
        # Over.
        rf"|{_I}(?:['’]ve| have|['’]m| am|['’]s| has| is| had)?"
        rf"(?: (?:already|just|recently|now|since))* {_GONE}"
        rf"(?: (?:my|the) (?:[\w-]+ ){{0,3}}{_JOB})? (?:{at}|{place})\b"
        rf"|{_I} (?:no longer|do not|don['’]t|does not|doesn['’]t|used to) (?:currently |still )?"
        rf"works? {at}\b"
        rf"|{_I} (?:worked|was) {near}\b{at}\b{near} (?:until|till|up to)\b"
        rf"|\bmy (?:last day|final day|departure|time|job|role|stint|tenure)(?: was| is)? "
        rf"(?:at|with|from) {place}\b{near} "
        r"(?:was in|was on|ended|came to an end|is over|is ongoing|continues)\b"
        rf"|\bafter (?:leaving|I left) {place}\b"
        # A date range with an end.
        rf"|\b{place}\b[^.!?;\d]{{0,25}}(?:\w+ )?2024 ?(?:to|until|through|–|—|-) ?"
        r"(?:the )?(?:present|now|today|(?:\w+ )?\d{4})\b",
        re.IGNORECASE,
    )


_CLAIM = _claims(there=False)
_CLAIM_THERE = _claims(there=True)
# Said without a place, when the talk is about it: "I left in ...", "Yes, I still do."
_BARE = re.compile(
    rf"{_I}(?:['’]ve| have)? (?:already |just |recently )?(?:left|quit|resigned)"
    r"(?: (?:in|on|last|this|at the end)\b|[.!]?\s*$)"
    r"|^\W*(?:yes|no|yep|nope|yeah)\b(?:\W+(?:I|he) (?:still )?(?:do|am|did|have|does|is|has)"
    r"(?:n['’]t| not)?(?: still)?)?\W*$",
    re.IGNORECASE,
)
_MY_JOB = re.compile(
    rf"{_I}(?:['’]m| am| is|['’]s) (?:leaving|quitting|(?:still|currently) "
    rf"(?:at|in|with|on)) my (?:[\w-]+ ){{0,2}}{_JOB}\b"
    rf"|{_I}(?:['’]ve| have)? (?:already |just |recently )?(?:left|quit|resigned from) "
    rf"my (?:current|present|last|latest|most recent) {_JOB}\b",
    re.IGNORECASE,
)


def recent_role_reply() -> str:
    """The owner's approved line, or "" without the private file."""
    return get_examples().recent_role


def _about_latest(texts: list[str], default: bool) -> bool:
    """Whether the employer named last, in the newest text that names one, is the latest."""
    for text in reversed(texts):
        if named := list(_EMPLOYER.finditer(text)):
            return named[-1]["latest"] is not None
    return default


def is_role_status_question(question: str, said: list[str] | None = None) -> bool:
    """True when the whole message only asks whether the latest role is still on.

    ``said`` is the conversation before it: "do you still work there?" after a question on an
    earlier employer is about that one.
    """
    return every_sentence_matches(_STATUS, question) and _about_latest(
        [*(said or []), question], _ON_A_JOB.search(question) is not None
    )


def checked_role(question: str, sent: str, sentence: str) -> str:
    """``sentence``, or what may be said instead when it claims the role is still on or over."""
    reply = recent_role_reply()
    if not reply:
        return sentence
    worded = _CURRENT.sub(r"\1 most recent \2", sentence)
    worded = _MY_STACK.sub(lambda mine: f"{mine[1]} {_HELD[mine[2].lower()]}", worded)
    worded = _TITLED.sub("Most recently I've been", worded)
    if "Most recently" in worded:
        worded = _SINCE.sub(r", where I started in \1", worded)
    if _EMPLOYER.search(sentence):
        worded = _WORK_ON.sub("I've worked on", worded)
    there = _about_latest([question, sent, sentence], False)
    asked = there and _STATUS.search(" ".join(re.findall(r"\w+", question.casefold())))
    if (
        (_CLAIM_THERE if there else _CLAIM).search(worded)
        or _MY_JOB.search(worded)
        or (asked and _BARE.search(worded))
    ):
        return reply
    if not any(name["latest"] for name in _EMPLOYER.finditer(worded)):
        return worded
    worded = _IS_MY.sub(" has been ", worded)
    return _DOING.sub(
        lambda verbs: "I've " + " and ".join(_DONE[verb] for verb in verbs.groups() if verb), worded
    )

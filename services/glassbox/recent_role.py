"""Whether the latest role on the resume is still on: a fixed line, and a check (card #301).

The notes say when a role started. They are not a status page, so no answer may read that out
of them, in either direction. A message that only asks that gets the owner's approved line
from code. In any other answer a sentence that claims it becomes the same line
(:func:`checked_role`, applied by ``answer_gate.py``). The line is in the private examples file
(``fewshot.py``, ``RECENT_ROLE_ID``); without it nothing here applies.
"""

import re

from services.glassbox.fewshot import get_examples
from services.glassbox.identity import every_sentence_matches

_LATEST = r"(?:microsoft|msft|(?:the )?(?:core )?azure team|core azure)"
_EMPLOYER = re.compile(
    rf"\b(?:(?P<latest>{_LATEST})|google|youtube|fitbit|nationwide)\b", re.IGNORECASE
)

# Questions are matched in lowercase, without punctuation or apostrophes.
_WHO = r"(?:you|u|he|basel)"
_WHOSE = r"(?:your|ur|his|basels|the|that|this)"
_NOW = r"(?:still|currently|presently|now|actually|really|already|just)"
_JOB = r"(?:job|role|position|company|employer|team|gig|work)"
_OLD = r"(?:current|present|last|latest|most recent|recent|day)"
_THERE = rf"(?:there|{_WHOSE} (?:{_OLD} )?{_JOB}(?: (?:at|with) (?:{_LATEST}|there))?)"
_PLACE = rf"(?:{_WHOSE} )?(?:(?:(?:a |the )?{_JOB} (?:at|with) )?{_LATEST}|{_THERE})"
# "With Azure" and "on Azure" are about the technology.
_AT = rf"(?:(?:at|for|with|on|in) {_PLACE}|(?:at|for) azure|there)"
_WORKING = (
    r"(?:work|works|working|employed|(?:an? )?(?:full time )?(?:employee|(?:software )?engineer))"
)
_GO = (
    r"(?:leave|left|leaving|quit|quitting|resign|resigned|finish|finished|"
    r"laid off|let go|fired|"
    r"(?:stop|stopped|finish|finished|end|quit) (?:working|being))"
)
_TAIL = (
    r"(?: (?:any ?more|any longer|still|yet|currently|already|right now|at (?:the|this) moment|"
    r"these days|as of (?:now|today)|now|today|this (?:week|month|year)|recently|or (?:not|no|"
    r"did you leave|have you left)))*"
)
_STATUS = re.compile(
    rf"(?:(?:(?:do|does|are|is|r) )?{_WHO} (?:{_NOW} )*{_WORKING}(?: {_AT})?"
    rf"|(?:(?:are|is|r) )?{_WHO} (?:{_NOW} )*(?:{_AT}|unemployed|jobless|between jobs|gone)"
    rf"|(?:{_NOW} )+(?:{_WORKING} )?{_AT}"
    rf"|(?:when )?(?:(?:did|do|does|have|has|are|is|will|had|were|was) )?"
    rf"{_WHO} (?:{_NOW} )*(?:(?:be|been|get|got|gotten|being|going to) )?{_GO}"
    rf"(?: (?:from |{_AT}|{_PLACE}|{_WHOSE})*)?(?: ?{_PLACE}| {_AT})?"
    rf"|(?:(?:when|what|whats) )?(?:(?:is|was) )?{_WHOSE} (?:last day|end date|final day)"
    rf"(?: (?:at|with|in) {_PLACE})?"
    rf"|(?:when )?(?:did|does|has|is|will) {_THERE} (?:{_NOW} )*(?:end|ended|ending|over|ongoing|"
    rf"finish|finished|active|stop)"
    rf"|do {_WHO} (?:{_NOW} )*have a job"
    rf"|(?:is|are) (?:{_LATEST}|that|this|it) (?:{_NOW} )*(?:{_WHOSE} )?(?:{_OLD} )?"
    rf"(?:{_JOB}|where {_WHO} (?:{_NOW} )*work))"
    rf"{_TAIL}"
)

# "Are you still there?" alone asks whether the chat works.
_ON_A_JOB = re.compile(
    r"\b(?:work|job|role|company|employ|unemploy|leav|left|quit|resign|laid|fired|last day|end date"
    r")",
    re.IGNORECASE,
)
# These point back to an employer named before.
_POINTS_BACK = re.compile(r"\bthere\b|\b(?:leave|left|leaving|quit)\W*$", re.IGNORECASE)

# What an answer may not say. "There" counts only when the talk is about the latest role.
_I = r"\b(?:I|he|Basel)"
_BE = r"(?:['’]m| am|['’]s| is)"
_HAVE = r"(?:['’]ve| have|['’]s| has)"
_STILL = r"(?:still|currently|presently|(?:right )?now|at the moment|these days|(?:as of )?today)"
_ADV = rf"(?:{_STILL}|also|officially|no longer|not)"
_TITLE = r"(?:an? |the )?(?:[\w-]+ ){0,4}(?:engineer|developer|swe|lead|employee)"
_ASIDE = r"(?:,? (?:in|based in) [A-Z]\w+(?:, WA)?,?| \([^)]*\)|,)?"
_NEAR = r"[^.!?,;]{0,60}?"
_AWAY = (
    r"(?:leav(?:e|ing)|left|quit(?:ting)?|resign(?:ed|ing)?|depart(?:ed|ing)|parted ways|"
    r"ended|concluded|wrapped up|"
    r"mov(?:ed|ing) on|laid off|let go|fired|stopped working|finished(?: up)?|"
    r"(?:no longer|not|do(?:es)?n['’]t|used to)(?: currently| still)? works?)"
)
_YEARS = r"(?:\d[\d.]*\+?|two|three|several|few|couple of|half) years?"
_DATE = (
    r"(?:(?:early|mid|late)[ -])?"
    r"(?:(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
    r"|(?:the )?(?:spring|summer|fall|autumn|winter))(?: of)? |\d{1,2}/)?\d{4}"
)
_TODAY = r"(?:the )?(?:present|now|today|date|ongoing|current)"

# "I'm a <title> at <latest>" only needs another tense, so it keeps its content.
_TITLED = re.compile(
    rf"\b(?:{_STILL},? )?I(?:['’]m| am)(?: {_STILL})?"
    rf"(?= an? (?:[\w-]+ ){{0,4}}(?:engineer|developer){_ASIDE}(?: working)? "
    rf"(?:at|with|for|on) {_LATEST}\b)",
    re.IGNORECASE,
)
_SINCE = re.compile(rf"(?:,? where I['’]ve been)?,? since ({_DATE})\b", re.IGNORECASE)
# Only the start is certain.
_BEEN = rf"(?:(?:{_I}{_HAVE}? |have )(?:been|was|worked)(?: working)?(?: as)? ?(?:{_TITLE},? )?)"
_STARTED = re.compile(
    rf"since {_DATE},? {_BEEN}(?:at|with|for) microsoft"
    rf"|(?:{_BEEN}|(?:^|(?<=, )|(?<=; )|(?<=and )))(?:at|with|for) microsoft,? {_BEEN}?"
    rf"since {_DATE}",
    re.IGNORECASE,
)
# Any other start: "starting in" is true whatever came later, but not after a "not".
_START = re.compile(
    rf"(?<!\bthere )(?<!\bever )\bsince ({_DATE})\b|\bfrom ({_DATE}) onwards?\b"
    rf"|(?:\bfrom )?\b({_DATE}) ?(?:to|until|through|–|—|-) ?{_TODAY}\b",
    re.IGNORECASE,
)
_HELD = re.compile(rf"\bI['’]ve held since (?={_DATE}\b)", re.IGNORECASE)
_SINCE_THEN = re.compile(
    r", since then,|(?<!\bthere)(?<!\bever),? (?:(?<!\bthere )ever )?since(?: then)?(?=\W*$|[,;)])",
    re.IGNORECASE,
)
_FOR = rf"(?:for|(?:over|in) the (?:past|last)) (?:[a-z]+ ){{0,3}}{_YEARS}(?: now)?\b(?! of\b)"
_FOR_YEARS = re.compile(
    rf"(\b{_LATEST},(?:(?!\b(?:I|he|Basel|google|youtube|fitbit|nationwide)\b)[^.!?;])"
    rf"{{0,200}}?),? {_FOR}",
    re.IGNORECASE,
)
_FOR_YEARS_FIRST = re.compile(rf"^(\W*){_FOR},? (\w)", re.IGNORECASE)
_NOT = re.compile(r"n['’]t\b|\b(?:not(?! only\b)|never)\b", re.IGNORECASE)
# Where a "not" before a date stops counting: at a clause with its own subject ("while on call"
# has none), and after an aside closed by a comma that says nothing about me.
_SUBJECT = (
    r"(?:(?:at|for) (?:microsoft|google|youtube|fitbit|nationwide),? )?(?:I|he|Basel|have|has)\b"
)
_NEXT_CLAUSE = re.compile(
    rf"\b(?:and|but|while)\b(?= {_SUBJECT})|[,;](?= I(?:['’]ve| have| was| worked)\b)",
    re.IGNORECASE,
)
_ASIDE_CLOSED = re.compile(r", (?:not|which|who|that)\b(?:(?!\b(?:I|he|Basel)\b)[^,])*(?=,)", re.I)
_OPENS_CLAUSE = re.compile(r"\b(?:and|but|while) $", re.IGNORECASE)
_THEN_I = re.compile(r",? (?:I|he|Basel)\b", re.IGNORECASE)
# ... and where one after it does.
_CLAUSE_END = re.compile(r"\b(?:and|but)\b|;|, (?=not\b)", re.IGNORECASE)
_YES_NO = re.compile(r"^\W*(?:yes|no|yep|nope|yeah|ja|nein)\b\W*", re.IGNORECASE)
# "At <latest> I use C#" says the same of today, one verb at a time.
_DONE = dict(
    pair.split(":")
    for pair in "use:used using:used build:built building:built lead:led leading:led own:owned "
    "work:worked working:worked operate:operated maintain:maintained manage:managed "
    "design:designed write:written serve:served".split()
)
_DOING = re.compile(rf"\bI(?:['’]m| am)?(?: (?:{_STILL}|also|mainly))* ({'|'.join(_DONE)})\b")
_ALSO = re.compile(rf"(\bI(?:['’]ve)? \w+ and )({'|'.join(_DONE)})\b")  # "I built and operate"
_CLAUSE = re.compile(r"((?:,|;)? (?:and|but|while) (?=(?:I|at|on|now|then)\b)|; )")
_ELSEWHERE = re.compile(
    r"\b(?:this|own) (?:web ?)?site\b|\bprojects?\b|\bgoogle\b|\.engineering\b", re.IGNORECASE
)
_CURRENT = re.compile(rf"\b(my) (?:current|present) (?={_JOB}\b)", re.IGNORECASE)


def _claims(there: bool) -> re.Pattern:
    # "I left there", not "there is ...".
    here = r"|there\b(?!['’]s| (?:is|are|was|were)\b)" if there else ""
    place = rf"(?:{_LATEST}{here})"
    at = rf"(?:(?:at|for|with|on|in|of) {_LATEST}{here})"
    return re.compile(
        # Still on.
        rf"{_I}{_BE}(?: {_ADV})*(?: {_TITLE})?{_ASIDE}(?: {_ADV})*"
        rf"(?: (?:working|employed|based|part))?(?: as {_TITLE})? {at}\b"
        rf"|{_I}(?:{_BE})? {_STILL} {_NEAR}\b{at}\b"
        rf"|\b{_STILL}(?: {_TITLE}| works?)? (?:at|for|with|on|in) {_LATEST}\b"
        rf"|\b{_STILL}(?:,? {_I}{_NEAR}| works?) {at}\b"
        rf"|\ban? {_LATEST} (?:software )?(?:engineer|developer|employee)\b"
        rf"|{_I} (?:also )?(?:works?(?! on core)|holds?|remains?) (?:(?:as )?{_TITLE} )?{at}\b"
        rf"|{_I} (?!worked|was|started|joined){_NEAR} {at}\b{_NEAR} {_STILL}\b"
        rf"|\b{_LATEST} is (?:my employer|where I (?:{_STILL} )?work)|\bmy employer is {_LATEST}\b"
        # For how long.
        rf"|{_I}{_HAVE}? (?:been|was|worked|spent)\b{_NEAR}\b"
        rf"(?:{at}\b{_NEAR}\b(?:since|{_YEARS})|{_YEARS} {at})\b"
        rf"|\bat {_LATEST},? {_I}{_HAVE}? (?:been|was)\b{_NEAR}\b(?:since|{_YEARS})\b"
        rf"|\bsince {_DATE},? {_I}{_HAVE} {_NEAR}\b{at}\b"
        rf"|\bbeen in (?:this|that|the|my) (?:{_OLD} )?{_JOB} {_FOR}"
        # Over, or not.
        rf"|\b{_AWAY}(?: (?:from|by|with))?(?: (?:my|the) (?:[\w-]+ ){{0,3}}{_JOB})? "
        rf"(?:{at}|{place})\b"
        rf"|{_I} (?:worked|was) {_NEAR}\b{at}\b{_NEAR} (?:until|till|up to)\b"
        rf"|\b(?:last day|final day|end date|departure) (?:at|with|from) {place}\b"
        rf"|\bmy (?:time|job|role|tenure|employment) (?:at|with) {place}\b{_NEAR} "
        r"(?:was (?:in|on)|ended|continues|has been|is)\b"
        rf"|\b(?:ex-|(?:former|previous)(?:ly)?\b{_NEAR}\b){_LATEST}\b"
        rf"|\b{place}\b[^.!?;\d]{{0,25}}(?:\w+ )?2024 ?(?:to|until|through|–|—|-) ?"
        rf"(?:{_TODAY}|{_DATE})\b"
        # Of a job without a name.
        rf"|{_I}(?: {_STILL})? have a job\b"
        rf"|{_I}{_BE}(?: {_ADV})* (?:employed|unemployed|jobless|between jobs)\b(?! (?:at|by))"
        rf"|\b(?:{_AWAY}|{_STILL} (?:at|in|with|on)) my {_OLD} {_JOB}\b",
        re.IGNORECASE,
    )


_CLAIM = _claims(there=False)
_CLAIM_THERE = _claims(there=True)
# Without a place: "I left in ...", "Yes, I still do."
_BARE = re.compile(
    rf"{_I}{_HAVE}?(?: (?:already|just|recently))? (?:left|quit|resigned)"
    r"(?: (?:in|on|last|this|at the end)\b|\W*$)"
    r"|^\W*(?:yes|no|yep|nope|yeah)\b(?:\W+(?:I|he) (?:still )?(?:do|am|did|have|does|is|has)"
    r"(?:n['’]t| not)?(?: still)?|\W+still there)?\W*$",
    re.IGNORECASE,
)
# "... and have worked there since", of the employer named last before it.
_THERE_SINCE = re.compile(
    r"\b(?:been (?:\w+ )?(?:working |employed )?|worked )there (?:ever )?since\b", re.IGNORECASE
)
# "Do you still work at <another>?": the line would read as if it were the latest.
_OTHER = re.compile(
    rf"\b(?:work|working|still) (?:at|for) (?!(?:{_LATEST}|the|your|my|a)\b)\w", re.I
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


def is_role_status_question(
    question: str, said: list[str] | None = None, corpus: str = "about_me"
) -> bool:
    """True when the whole message only asks whether the latest role is still on.

    ``said`` is the conversation before it. "There" may be another employer named in it, and on
    the system's topic "the job" is a program.
    """
    unnamed = corpus == "about_me" and not (said and _POINTS_BACK.search(question))
    return every_sentence_matches(_STATUS, question) and _about_latest(
        [*(said or []), question], unnamed and _ON_A_JOB.search(question) is not None
    )


def _unless_denied(pattern: re.Pattern, new, sentence: str) -> str:
    """``pattern.sub``, except where a "not" belongs to the date ("I haven't used X since ...")."""

    def reworded(said: re.Match) -> str:
        # Group 1 of _FOR_YEARS is the text before the period.
        start = said.end(1) if pattern is _FOR_YEARS else said.start()
        before = sentence[:start] + ("," if sentence.startswith(",", start) else "")
        clause = _NEXT_CLAUSE.split(_ASIDE_CLOSED.sub("", before))[-1]
        opens = _OPENS_CLAUSE.search(before) and _THEN_I.match(sentence, said.end())
        if opens or not re.search(r"\w", clause):
            clause = _CLAUSE_END.split(sentence[said.end() :])[0]
        return said[0] if _NOT.search(clause) else new(said)

    return pattern.sub(reworded, sentence)


def _in_the_past(sentence: str, named: bool) -> str:
    """Another tense, unless ``named`` from the clause that names the latest employer on."""
    clauses = _CLAUSE.split(sentence)
    for i, clause in enumerate(clauses):
        here = any(name["latest"] for name in _EMPLOYER.finditer(clause))
        named = named or here
        # "I use X at <latest> and in my project Foo" names both.
        if here or (named and not _ELSEWHERE.search(clause)):
            clause = _DOING.sub(lambda verb: f"I've {_DONE[verb[1]]}", clause)
            clauses[i] = _ALSO.sub(lambda verb: verb[1] + _DONE[verb[2]], clause)
    return "".join(clauses)


def _starting(said: re.Match) -> str:
    first = not re.search(r"\w", said.string[: said.start()])
    return f"{'Starting' if first else 'starting'} in {said[1] or said[2] or said[3]}"


def checked_role(question: str, sent: str, sentence: str) -> str:
    """``sentence``, or what is said instead when it claims the role is still on or over."""
    reply = recent_role_reply()
    if not reply:
        return sentence
    there = _about_latest([question, sent, sentence], False)
    worded = _CURRENT.sub(r"\1 most recent ", sentence)
    if _TITLED.search(worded):
        worded = _TITLED.sub("most recently I've been", _YES_NO.sub("", worded))
        worded = re.sub(r"(?:^|[.!?] )m(?=ost recently I)", lambda m: m[0].upper(), worded)
        worded = _SINCE.sub(r", where I started in \1", worded)
    elif _STARTED.search(worded):
        worded = _STARTED.sub(
            lambda said: f"I started at Microsoft in {re.search(_DATE, said[0], re.I)[0]}",
            _YES_NO.sub("", worded),
        )
    named = {name["latest"] is not None for name in _EMPLOYER.finditer(worded)}
    if True in named or (there and not _ELSEWHERE.search(worded)):
        worded = _unless_denied(_START, _starting, _HELD.sub("I started in ", worded))
        worded = _unless_denied(_SINCE_THEN, lambda said: "", worded)
        worded = _unless_denied(_FOR_YEARS, lambda said: said[1], worded)
        if named == {True}:
            worded = _unless_denied(
                _FOR_YEARS_FIRST, lambda said: said[1] + said[2].upper(), worded
            )
    asked = there and _STATUS.search(" ".join(re.findall(r"\w+", question.casefold())))
    there_since = any(
        _about_latest([question, sent, worded[: said.start()]], False)
        for said in _THERE_SINCE.finditer(worded)
    )
    claim = (_CLAIM_THERE if there else _CLAIM).search(worded) or there_since
    if claim or (asked and _BARE.search(worded)):
        return "" if _OTHER.search(question) else reply
    return _in_the_past(worded, _about_latest([question], False))

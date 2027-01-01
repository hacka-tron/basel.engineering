"""How long and how technical an answer is, decided from the question (prompt v27, card #240).

The long answers were source paragraphs copied whole. Rules in the middle of the prompt did
not stop that, and a word count alone made it worse (prompt v16). A line at the end, where
Nova Lite reads it last, that says what kind of answer this question wants does.

The kind is read from the form of the question, not from its topic, so there is no list of
subjects to keep up to date. Anything not recognized is plain.
"""

import re

from services.glassbox.identity import every_sentence_matches
from services.glassbox.question_parts import asks_for_intro
from services.glassbox.retrieval.search import named_technologies, tech_question_terms
from services.glassbox.tech_facts import listed_skills, used_at, used_for

PLAIN = "plain"
TECH = "tech"
LIST = "list"
SYSTEM = "system"
BROAD = "broad"
DEEP = "deep"

_DEEP = re.compile(
    r"\b(?:in (?:more |full |great )?(?:detail|depth)|(?:more|full|technical) details?"
    r"|deeper|go deep|deep dive"
    r"|step[- ]by[- ]step|walk me through|elaborate|tell me more)\b",
    re.IGNORECASE,
)
# "Which databases have you used?", "What technologies did you use?", "your tech stack".
_LIST = re.compile(
    r"\b(?:which|what)(?: (?:kinds?|types?|sorts?) of)?(?: [\w-]+){0,2}? "
    r"(?:tools|technologies|languages|databases|frameworks|skills)\b"
    r"|\b(?:tech(?:nology)? |full )?stack\b(?! overflow)|^\W*list\b",
    re.IGNORECASE,
)

# "Would you take a <kind of> role?": the model said yes to any kind. Where and on what terms
# ("remote", "contract") are other questions.
_ROLE = re.compile(
    r"\b(?:take|consider|open to|interested in|join|want)(?: (?!remote|hybrid|on-?site|contract"
    r"|freelance|part-time|relocat|leav|your\b)[\w-]+){0,5} (?:roles?|positions?|jobs?)\b",
    re.IGNORECASE,
)
# "Did you take a lead role at <Company>?" asks about the past, not about what I want.
_PAST = re.compile(r"\b(?:did|took|why)\b", re.IGNORECASE)
_WANTED = re.compile(r"\b(?:looking for|open to)\b.*\broles\b|\broles work for me\b", re.IGNORECASE)
# "What's your favorite <thing>?", "your strongest <thing>?"
_FAVORITE = re.compile(r"\b(favou?rite|strongest) (\w{3,})", re.IGNORECASE)
# "What did you do at <employer>?" as the whole message: the overview section was copied, a list
# of areas (prompt v30). In lowercase without punctuation. A title, a technology, a reason or
# two employers is another question. Fitbit is left out: its answers named one result already,
# and with this line one of them was a source paragraph copied whole.
_I = r"(?:you|u|he|basel)"
_MY = r"(?:your|ur|his|basels)"
_DONE = (
    r"(?:do|did|done|doing|build|built|building|work on|worked on|working on|"
    r"accomplish|accomplished|achieve|achieved)"
)
_AT_EMPLOYER = (
    r"(?: (?:while|during your time|(?:while|when) you (?:were|worked)))?(?: working)? "
    r"(?:at|for|with) "
    r"(?:google|microsoft|msft|youtube|nationwide(?: insurance)?)"
)
_WORK_AT = re.compile(
    r"(?:(?:(?:can|could) you )?tell (?:me|us) )?what (?:kind of work )?(?:(?:did|have|were) )?"
    rf"{_I} (?:actually |really )?{_DONE}{_AT_EMPLOYER}"
    rf"|(?:what|how) was it (?:like )?working{_AT_EMPLOYER}"
    rf"|(?:(?:(?:can|could) you )?tell (?:me|us) (?:a (?:little |bit |little bit ))?about|describe|"
    rf"what was|how was) {_MY} (?:time|work|experience){_AT_EMPLOYER}(?: like)?"
)

# "How does retrieval work on this site?" as the whole message: four terms of the source in
# every sentence (prompt v32). A part missing here keeps the system line.
_PART = (
    r"(?:the |your |this sites )?(?:(?:hybrid )?search|retrieval"
    r"|(?:(?:semantic|answer) )*cach(?:e|es|ing)"
    r"|stress test|(?:(?:answer|token|response) )?streaming|rate limit(?:ing|er)?"
    r"|auto ?scaling)"
)
_ON_SITE = r"(?: (?:here|(?:on|in|for) (?:this|the|your) (?:web ?site|site|system|chat ?bot)))?"
_ANSWERS = r"(?:answers|responses|replies|tokens)"
_TO_ME = r"(?: to (?:me|(?:the|my) (?:browser|screen|page)))?"
_BROAD = re.compile(
    rf"(?:(?:(?:can|could) you )?(?:explain|tell me|describe) )?how (?:do|does|is) {_PART}"
    rf" (?:actually |really )?(?:works?|done){_ON_SITE}"
    rf"|(?:(?:can|could) you )?(?:explain|tell me|describe) how {_PART} works?{_ON_SITE}"
    rf"|(?:(?:can|could) you )?(?:explain|tell me about|describe) {_PART}{_ON_SITE}"
    rf"|ask me how {_PART} works?{_ON_SITE}"
    rf"|how (?:do|are) (?:(?:the|your) )?{_ANSWERS} (?:get )?stream(?:ed)?{_TO_ME}"
    rf"|how do (?:you|u) stream (?:(?:the|your) )?{_ANSWERS}{_TO_ME}"
)

_CALL = "This is a plain question, so answer it the way I would say it out loud"
_LEAVE_OUT = "in plain words. Shorten by leaving things out, and"
_HINTS = {
    # "In my own words" and "the most impressive fact" made up results and reasons.
    PLAIN: (
        f"{_CALL} to a recruiter on a quick call: one or two short sentences, {_LEAVE_OUT} add "
        "nothing the sources don't say. Give the direct answer and the one fact or result that "
        "says most about it, and leave the rest for a call. Say what a thing does, not which "
        "technologies it is built with, unless the question asks; then name at most two. Claim "
        "no result, benefit or reason the sources don't state."
    ),
    # Asked for a number, the model took one that belongs to something else (a budget became
    # the running cost), so this asks for none.
    SYSTEM: (
        f"{_CALL} to a visitor on a quick call: one to three short sentences, {_LEAVE_OUT} say "
        "each thing exactly as the sources do: a budget as a budget, a plan as a plan. Claim no "
        "other number and nothing else the sources don't say."
    ),
    # Ends its own short prompt (api/ask.py, _BROAD_RULES). Asked for the most impressive
    # detail too, the model copied the source again, and "step by step" made it invent steps.
    BROAD: (
        "This asks for the big picture of one part of this site, from someone who does not write "
        "code. Say it out loud to them, never in a source's own sentences: two to four short "
        "sentences, at most 50 words. First what it does for the person asking, then how it does "
        "that, in everyday words, then stop. Keep one number at most. Leave out every name of an "
        "algorithm, protocol, product, key, index, file or path. What the search finds are "
        "passages from my notes, not answers. If a source says it is paused or only simulated "
        "today, say so. Claim no layer, step, benefit or result the sources don't state."
    ),
    # Asked for my own words or for the most impressive fact here, the model gave one
    # employer's work to another ("React at <Company>").
    TECH: (
        "Answer it in one or two short sentences. Name the technology I was asked about and what "
        "I built with it, and no other technology. Claim no use that a source does not state."
    ),
    LIST: (
        "This asks for a list. Name the items in one sentence, the main ones first, and do not "
        "explain them. Claim nothing the sources don't say. If the question is about one "
        "employer or project, name only what a source ties to it."
    ),
    DEEP: (
        "This asks for detail. Explain it in three to five short sentences, at most 100 words, "
        "in my own everyday words, never a sentence copied from a source, with the exact names, "
        "numbers and limits the sources give for it."
    ),
}


def answer_shape(question: str, corpus: str | None = None, standalone: str | None = None) -> str:
    """The kind of answer a question wants. ``standalone`` is a follow-up's rewrite, which
    names what "go deeper" is about but may lose the wish for detail."""
    asked = standalone or question
    if _DEEP.search(question) or _DEEP.search(asked):
        return DEEP
    if _LIST.search(asked):
        return LIST
    if corpus == "about_system":
        return BROAD if every_sentence_matches(_BROAD, asked) else SYSTEM
    return TECH if tech_question_terms(asked) and named_technologies(asked) else PLAIN


def _unnamed_favorite(question: str, chunks: list | tuple) -> str:
    """ "favorite <thing>" or "strongest <thing>" when asked for and no source names one."""
    match = _FAVORITE.search(question)
    if not match:
        return ""
    kind, thing = match.groups()
    # Without its last letter a word matches its plural ("library", "libraries").
    named = re.compile(rf"\b{kind}\b[^.\n]{{0,40}}\b{re.escape(thing[:-1])}", re.IGNORECASE)
    return "" if any(named.search(chunk.text) for chunk in chunks) else f"{kind} {thing}"


def _wanted_roles(chunks: list | tuple) -> str:
    """The source sentences on the kinds of role I want, as the only ground for a yes."""
    wanted = dict.fromkeys(
        sentence.strip()
        for chunk in chunks
        if chunk.source_path == "private/bio.md"
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", chunk.text)
        if _WANTED.search(sentence) and not sentence.startswith("#")
    )
    if not wanted:
        return ""
    return (
        " Do not start with yes or no. Say which kinds of role I want, all of them and only from "
        f"this: {' '.join(wanted)}"
    )


def shape_hint(
    question: str,
    corpus: str | None = None,
    chunks: list | tuple = (),
    standalone: str | None = None,
) -> str:
    """The line near the end of the strict prompt that sets length and detail."""
    shape = answer_shape(question, corpus, standalone)
    if shape == PLAIN and listed_skills(standalone or question, chunks):
        shape = TECH
    hint = _HINTS[shape]
    if shape == TECH:
        hint += used_for(standalone or question, chunks)
    elif shape == LIST:
        hint += used_at(standalone or question, chunks)
    elif corpus == "about_me" and asks_for_intro(question):
        hint += (
            " Start with my most recent job title and employer, then say in a few words where I "
            "worked before, then one single result with its number, and stop."
        )
    asked = standalone or question
    if shape == PLAIN and corpus == "about_me" and every_sentence_matches(_WORK_AT, asked):
        hint += (
            " The question is about my work at one place, so do not list areas of work or a job "
            "description. Start with one single thing I built there and the result its source "
            "gives for it, with the number, and stop."
        )
    if corpus == "about_me" and _ROLE.search(asked) and not _PAST.search(asked):
        hint += _wanted_roles(chunks)
    if missing := _unnamed_favorite(asked, chunks):
        # A short, direct answer was "Redis is my favorite <thing>", which no source says.
        hint += (
            f" No source names a {missing}, so claim none: list the ones I have used in one "
            "sentence, and name no employer or project."
        )
    return f"\n{hint}\n"

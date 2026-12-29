"""How long and how technical an answer is, decided from the question (prompt v27, card #240).

The long answers were source paragraphs copied whole. Rules in the middle of the prompt did
not stop that, and a word count alone made it worse (prompt v16). A line at the end, where
Nova Lite reads it last, that says what kind of answer this question wants does.

The kind is read from the form of the question, not from its topic, so there is no list of
subjects to keep up to date. Anything not recognized is plain.
"""

import re

from services.glassbox.retrieval.search import named_technologies, tech_question_terms

PLAIN = "plain"
TECH = "tech"
LIST = "list"
HOW = "how"
DEEP = "deep"

_DEEP = re.compile(
    r"\b(?:in (?:more |full |great )?(?:detail|depth)|(?:more|full|technical) details?|deep(?:er)?"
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
# "How does it work?", "What happens when ...?", about this system only: "How did you get into
# coding?" and "How do I reach you?" are plain.
_HOW = re.compile(
    r"\bhow (?:is|are|does|do|can)\b|\bwhat happens\b|\bwhat (?:does|is) \S*_", re.IGNORECASE
)

# "What's your favorite <thing>?", "your strongest <thing>?"
_FAVORITE = re.compile(r"\b(favou?rite|strongest) (\w{3,})", re.IGNORECASE)

_CALL = "the way I would say it out loud to a recruiter on a quick call"
_OWN_WORDS = "in my own everyday words, never a sentence copied from a source"
_HINTS = {
    PLAIN: (
        f"This is a plain question, so answer it {_CALL}: one or two short sentences, "
        f"{_OWN_WORDS}. Give the direct answer and the one fact or result that impresses most, "
        "and leave the rest for a call. Say what a thing does, not which technologies it is "
        "built with, unless the question asks; then name at most two. Claim nothing the sources "
        "don't say."
    ),
    # Asked for my own words or for the most impressive fact here, the model gave one
    # employer's work to another ("React at <Company>").
    TECH: (
        "Answer it in one or two short sentences. Name the technology I was asked about and what "
        "I built with it, and no other technology. Claim no use that a source does not state."
    ),
    LIST: (
        "This asks for a list. Name the items in one sentence, the main ones first, and do not "
        "explain them."
    ),
    HOW: (
        f"This is a plain question, so answer it {_CALL}: two or three short sentences, "
        f"{_OWN_WORDS}. Give the main idea, then only the one or two numbers or limits that "
        "matter most, and leave the rest for a call. Claim nothing the sources don't say."
    ),
    DEEP: (
        f"This asks for detail. Explain it in four to six short sentences, {_OWN_WORDS}, with "
        "the exact names, numbers and limits the sources give for it."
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
        return HOW if _HOW.search(asked) else PLAIN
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


def shape_hint(
    question: str,
    corpus: str | None = None,
    chunks: list | tuple = (),
    standalone: str | None = None,
) -> str:
    """The line near the end of the strict prompt that sets length and detail."""
    hint = _HINTS[answer_shape(question, corpus, standalone)]
    if missing := _unnamed_favorite(standalone or question, chunks):
        # A short, direct answer was "Redis is my favorite <thing>", which no source says.
        hint += f" No source names a {missing}, so name none: say what I have used or done."
    return f"\n{hint}\n"

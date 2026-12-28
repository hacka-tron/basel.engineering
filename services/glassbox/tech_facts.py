"""Technologies used only in personal projects, worked out in code (prompt v24).

The live model answered "Have you used AWS in production?" with an employer: a chunk of
that employer's file about deployments (on another cloud) ranked high, and nothing in the
prompt said that AWS belongs to the personal projects only. The skills file does say so, in
one sentence. :func:`tech_hint` puts it at the end of the prompt, where Nova Lite follows
it best, and :func:`corrected` replaces a sentence that says otherwise.

Only that is settled. The retrieved chunks are never a complete list of the places where
something was used, so nothing is said about employers (review of #282: such a hint moved
one employer's work to another).
"""

import re

from services.glassbox.question_parts import looks_multi_part
from services.glassbox.retrieval.search import (
    PERSONAL_PROJECT,
    PROFESSIONAL,
    SKILLS_SOURCE,
    TECH_ALIASES,
    experience_of,
    find_technology,
    named_technologies,
    tech_question_terms,
)

PRODUCTION_QUESTION = re.compile(
    r"\b(production|in prod|at work|professionally|on the job|for an employer)\b",
    re.IGNORECASE,
)
# The skills sentence: "<technologies> experience comes from personal projects, not an employer".
_PERSONAL_ONLY = re.compile(
    r"^([^.:;]*?)\bexperience (?:comes|came|is) (?:only )?from (?:my )?personal projects?,? "
    r"(?:rather than|not) (?:from )?(?:an |any )?employers?\b",
    re.IGNORECASE,
)
# A subject with one of these names more than the technologies the sentence is about.
_MIXED_SUBJECT = re.compile(r"\b(?:from|at|but|while|unlike|except|not)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
# A question that "No, but ..." answers: "Have you used X?", "X in production?".
_YES_NO = re.compile(r"^\W*(?:(?:so|and|hey|hi|ok)\W+)*(?:have|has|did|do|does|are|is|was)\b", re.I)
_SHORT_QUESTION_WORDS = 4


_WORK = re.compile(
    r"\b(?:microsoft|google|youtube|fitbit|at work|professionally|on the job|"
    r"for an employer|at my (?:current |last |previous )?job)\b"
)
_PRODUCTION = re.compile(r"\bin prod(?:uction)?\b")
_PERSONAL = re.compile(
    r"\b(?:personal|side|own|portfolio)\b|\bthis site\b|basel\.engineering|cryptoking"
)
_NEGATED = re.compile(r"\b(?:not(?! only)|never|no|rather than|outside)\b|n['’]t\b")
# "At <Company>, I used Python to power the backend of basel.engineering" puts a personal
# project in a job. It is dropped: the rest of the answer stands without it.
_PROJECT_AT_WORK = re.compile(
    r"\bat (?:microsoft|google)\b(?:(?!\b(?:personal|side|own|while|but)\b).)*"
    r"\bto (?:power|build|run) (?:\w+ ){0,4}(?:basel\.engineering|goal buddy|cryptoking)",
    re.IGNORECASE,
)
# "I don't know X", "I have not used X" and nothing after it.
_DENIAL = re.compile(
    r"(?:but |and )?I(?: do not| don['’]t| have not| haven['’]t) "
    r"(?:know|used?|worked with|have|have any)\b[^,;]*$",
    re.IGNORECASE,
)
_CLAUSE = re.compile(r";|\b(?:while|but|whereas|although|though)\b")
_YES = re.compile(r"\s*yes\b[\s,.!:–—-]*", re.IGNORECASE)
_STANDS_FOR_IT = re.compile(r"\b(?:us(?:e|ed|ing)|work(?:ed)? with|ran|run) (?:it|both|them)\b")


def _names(question: str) -> list[str]:
    """The technologies a "have you used X?" question names, in the question's order."""
    if not tech_question_terms(question):
        return []
    return sorted(
        named_technologies(question), key=lambda name: find_technology(name, question).start()
    )


def _shown(name: str, text: str) -> str:
    """The technology as ``text`` spells it."""
    spelling = find_technology(name, text).group(0)
    match = re.search(re.escape(spelling), text, re.IGNORECASE)
    return match.group(0) if match else spelling


def _and(items: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def personal_only(chunks: list) -> dict[str, str]:
    """Technologies the sources tie only to personal projects: name -> source spelling.

    Needs the explicit sentence. A technology that merely is missing from the employers'
    chunks is not settled, and one that an employer's chunk names is never personal-only.
    """
    subjects = [
        match.group(1)
        for chunk in chunks
        if chunk.source_path == SKILLS_SOURCE
        for sentence in _SENTENCE.split(chunk.text)
        if (match := _PERSONAL_ONLY.search(sentence)) and not _MIXED_SUBJECT.search(match.group(1))
    ]
    return {
        name: _shown(name, subject)
        for subject in subjects
        for name in TECH_ALIASES
        if find_technology(name, subject)
        and not any(
            experience_of(chunk.source_path) == PROFESSIONAL and find_technology(name, chunk.text)
            for chunk in chunks
        )
    }


def _only_fact(shown: list[str]) -> str:
    return f"I've used {_and(shown)} only in my personal projects, never for an employer."


def _project_use(name: str, chunks: list) -> str | None:
    """The first sentence of the personal-projects file that names a technology."""
    return next(
        (
            sentence
            for chunk in chunks
            if experience_of(chunk.source_path) == PERSONAL_PROJECT
            for sentence in _SENTENCE.split(chunk.text)
            if find_technology(name, sentence) and not sentence.startswith("#")
        ),
        None,
    )


def _listed(name: str, chunks: list) -> str | None:
    """How the skills file spells a technology, or None when no retrieved part names it."""
    return next(
        (
            _shown(name, chunk.text)
            for chunk in chunks
            if chunk.source_path == SKILLS_SOURCE and find_technology(name, chunk.text)
        ),
        None,
    )


def tech_hint(question: str, chunks: list) -> str:
    """The lines the answer prompt ends with, or "" when there is nothing settled to say."""
    names = _names(question)
    settled = personal_only(chunks)
    # "Which clouds have you used at work?" names none, so every settled one is relevant.
    asked = names or (settled if PRODUCTION_QUESTION.search(question) else ())
    only = [name for name in asked if name in settled]
    lines = []
    if len(names) > 1:
        listed = _and([_shown(name, question) for name in names])
        lines.append(
            f"The question names {len(names)} technologies: {listed}. Say something about each one."
        )
    if only:
        shown = [settled[name] for name in only]
        lines.append(f"Facts from the sources: {_only_fact(shown)}")
        lines.append(f"Never connect {_and(shown)} to an employer.")
        yes_no = _YES_NO.search(question) or len(question.split()) <= _SHORT_QUESTION_WORDS
        if _work_question(question) and yes_no and only == names and not looks_multi_part(question):
            lines.append('Start the answer with "No, but".')
            # Without the sentence Nova Lite gave one project's tool to another project.
            uses = dict.fromkeys(filter(None, (_project_use(name, chunks) for name in only)))
            if uses:
                lines.append(f"Then say how I used it, only from this: {' '.join(uses)}")
        elif len(names) == 1 and re.search(r"\band\b", question):
            lines.append("Then answer the rest of the question.")  # it was left out otherwise
        elif only == names and yes_no:
            lines.append("Say what I used it for there.")  # the fact alone was the whole answer
    return f"\n{' '.join(lines)}\n" if lines else ""


def _ties_to_work(name: str, sentence: str) -> bool:
    """True when a sentence says a technology was used at work ("AWS at <Company>").

    Judged on the clause that names it. A claim negated before it ends is fine, and so is
    a turn to a personal project between the two ("... at <Company> and AWS in my own app").
    """
    for clause in _CLAUSE.split(sentence.casefold()):
        match = find_technology(name, clause)
        if not match:
            continue
        before, after = clause[: match.start()], clause[match.end() :]
        work = _WORK.search(after)
        if work:
            between = after[: work.start()]
            if not _PERSONAL.search(between) and not _NEGATED.search(before + between):
                return True
        elif _NEGATED.search(before):
            continue
        elif _WORK.search(before) and not _PERSONAL.search(after) and not _NEGATED.search(after):
            return True
        # "I run AWS in production for my own site" is true.
        elif _PRODUCTION.search(clause) and not _PERSONAL.search(clause):
            return True
    return False


def _denied(names: list[str], chunks: list, sentence: str) -> str | None:
    """The skills entry of the one technology a sentence denies knowing at all, or None."""
    found = named_technologies(sentence)
    if len(found) != 1 or found[0] not in names or not _DENIAL.match(sentence):
        return None
    return None if _WORK.search(sentence.casefold()) else _listed(found[0], chunks)


def _work_question(question: str) -> bool:
    return bool(PRODUCTION_QUESTION.search(question) or _WORK.search(question.casefold()))


def corrected(question: str, chunks: list, sentence: str, *, first: bool) -> str:
    """``sentence``, or the settled fact when it ties a personal-only technology to work.

    ``first`` is the answer's first sentence, where a bare "Yes" to a work question makes
    the claim by itself, and where "both" and "it" stand for what the question named.
    """
    if not first and _PROJECT_AT_WORK.search(sentence):
        return ""
    if listed := _denied(_names(question), chunks, sentence):
        return f"{listed} is on my list of skills."
    settled = personal_only(chunks)
    if not settled:
        return sentence
    asked = [name for name in _names(question) if name in settled]
    text = sentence.casefold()
    named = [name for name in settled if find_technology(name, text)]
    false = [name for name in named if _ties_to_work(name, sentence)]
    if not asked or looks_multi_part(question):
        return _only_fact([settled[name] for name in false]) if false else sentence
    yes = _YES.match(sentence) if first else None
    unnamed = not named_technologies(sentence) and (yes or _STANDS_FOR_IT.search(text))
    if not false and unnamed and _ties_to_work(asked[0], f"{settled[asked[0]]} {sentence}"):
        false = asked
    if not false and yes and _work_question(question) and _YES_NO.search(question):
        meant = [name for name in asked if name in named or unnamed]
        if meant and not _PERSONAL.search(text):
            false = meant
        elif meant and asked == _names(question):
            rest = re.sub(r"^(In|My)\b", lambda m: m.group(0).lower(), sentence[yes.end() :])
            return f"Not at work, but {rest}"
    return _only_fact([settled[name] for name in false]) if false else sentence


def skipped(question: str, chunks: list, answer: str) -> str:
    """One sentence for each technology asked about that the answer never names, or "".

    Only what the sources settle. "Not in my memory" is left to the model: a chunk list
    that lacks a technology does not prove that the sources do.
    """
    names = _names(question)
    if len(names) < 2:
        return ""
    settled = personal_only(chunks)
    facts = []
    for name in names:
        if find_technology(name, answer):
            continue
        if name in settled:
            facts.append(_only_fact([settled[name]]))
            continue
        listed = _listed(name, chunks)
        if listed:
            facts.append(f"{listed} is on my list of skills.")
    return " ".join(facts)

"""Where the sources say a technology was used, worked out in code (prompt v24).

The live model answered "Have you used AWS in production?" with an employer: a chunk of
that employer's file about deployments (on another cloud) ranked high, and nothing in the
prompt said that AWS belongs to the personal projects only. The About Basel text does say
so, in one sentence, and each source's path says whether it is an employer's file.

* :func:`tech_hint` puts the settled facts at the end of the prompt, where Nova Lite
  follows them best, and names every technology of a question that names several.
* :func:`check_answer` corrects a finished answer that still credits an employer with a
  personal-only technology, or skips one of the technologies asked about. The API holds an
  answer back while :func:`personal_only` is not empty, so a visitor never sees the claim.

When the retrieved chunks do not settle where something was used, nothing is said.
"""

import re

from services.glassbox.providers.base import is_exact_abstention
from services.glassbox.question_parts import looks_multi_part
from services.glassbox.retrieval.search import (
    PERSONAL_PROJECT,
    PROFESSIONAL,
    SKILLS_SOURCE,
    experience_of,
    find_technology,
    named_technologies,
    tech_question_terms,
)

PRODUCTION_QUESTION = re.compile(
    r"\b(production|in prod|at work|professionally|on the job|for an employer)\b",
    re.IGNORECASE,
)
_EMPLOYER = re.compile(r"\b(?:microsoft|google|youtube|fitbit)\b", re.IGNORECASE)
_EMPLOYER_OR_ITS_CLOUD = re.compile(rf"{_EMPLOYER.pattern}|\bazure\b", re.IGNORECASE)
# The skills sentence: "<technologies> experience comes from personal projects, not an employer".
_PERSONAL_ONLY = re.compile(
    r"^([^.:;]*?)\bexperience (?:comes|came|is) (?:only )?from (?:my )?personal projects?,? "
    r"(?:rather than|not) (?:from )?(?:an |any )?employers?\b",
    re.IGNORECASE,
)
# A subject with one of these names more than the technologies the sentence is about.
_MIXED_SUBJECT = re.compile(r"\b(?:from|at|but|while|unlike|except|not)\b", re.IGNORECASE)
# A sentence with one of these may name a technology that was not used.
_HEDGED = re.compile(
    r"\b(?:not|never|no|without|instead|rather than|unlike|would|could|avoid\w*)\b|n['’]t\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
# What may follow a technology's name in a question. Anything else ("Redis Streams",
# "React Native", "SQL Server") may name another product, so no positive fact is given.
_NAME_ENDS = re.compile(
    r"\s*(?:$|[,/&?!.;)]|(?:and|or|at|in|for|on|with|before|professionally|experience|skills?|"
    r"much|well|too|as|while|when|during)\b)",
    re.IGNORECASE,
)
_SAME_NAME = {"k8s": "kubernetes", "reactjs": "react"}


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


def personal_only(question: str, chunks: list) -> dict[str, str]:
    """Technologies the sources tie only to personal projects: name -> source spelling.

    Needs the explicit sentence. A technology that merely is missing from the employers'
    chunks is not settled, and one that an employer's chunk names is never personal-only.
    """
    settled: dict[str, str] = {}
    for name in _names(question):
        if any(
            experience_of(chunk.source_path) == PROFESSIONAL and find_technology(name, chunk.text)
            for chunk in chunks
        ):
            continue
        for chunk in chunks:
            if not chunk.source_path.startswith("private/"):
                continue
            for sentence in _SENTENCE.split(chunk.text):
                match = _PERSONAL_ONLY.search(sentence)
                subject = match.group(1) if match else ""
                if find_technology(name, subject) and not _MIXED_SUBJECT.search(subject):
                    settled[name] = _shown(name, subject)
    return settled


def _fact(name: str, question: str, chunks: list, only: dict[str, str]) -> str | None:
    """One sentence, in my voice, on what the sources settle about a technology, or None."""
    if name in only:
        return f"I've used {only[name]} only in my personal projects, never for an employer."
    asked = find_technology(name, question)
    if not any(find_technology(name, chunk.text) for chunk in chunks):
        # "Go" is not searchable (search.TECH_ALIASES), so its absence proves nothing.
        return None if name == "golang" else f"I don't have {_shown(name, question)} in my memory."
    spelling = asked.group(0).replace(" ", "").replace("-", "")
    exact = _SAME_NAME.get(spelling, spelling) == name
    if not exact or not _NAME_ENDS.match(question.casefold()[asked.end() :]):
        return None
    # Mentions with a capital letter: "react" and "spark" are also ordinary verbs.
    mentions = [
        (chunk.source_path, _shown(name, sentence))
        for chunk in chunks
        for sentence in _SENTENCE.split(chunk.text)
        if find_technology(name, sentence) and not _HEDGED.search(sentence)
    ]
    mentions = [(path, shown) for path, shown in mentions if shown != shown.lower()]
    employers = [(path, shown) for path, shown in mentions if experience_of(path) == PROFESSIONAL]
    if employers:
        # An employer's file is named after it: private/<employer>.md.
        places = sorted({path.rsplit("/", 1)[-1][:-3].capitalize() for path, _ in employers})
        return f"I've used {employers[0][1]} at work, at {_and(places)}."
    listed = next((shown for path, shown in mentions if path == SKILLS_SOURCE), None)
    return f"{listed} is on my list of skills." if listed else None


def _project_use(name: str, chunks: list) -> str | None:
    """The first sentence of the personal-projects file that names a technology."""
    return next(
        (
            sentence
            for chunk in chunks
            if experience_of(chunk.source_path) == PERSONAL_PROJECT
            for sentence in _SENTENCE.split(chunk.text)
            if find_technology(name, sentence)
            and not sentence.startswith("#")
            and not _HEDGED.search(sentence)
        ),
        None,
    )


def _asks_about_work(question: str) -> bool:
    return bool(PRODUCTION_QUESTION.search(question) or _EMPLOYER.search(question))


def tech_hint(question: str, chunks: list) -> str:
    """The lines the answer prompt ends with, or "" when there is nothing settled to say."""
    names = _names(question)
    only = personal_only(question, chunks)
    several = len(names) > 1
    work = _asks_about_work(question)
    lines = []
    if several:
        listed = _and([_shown(name, question) for name in names])
        lines.append(
            f"The question names {len(names)} technologies: {listed}. Say something about each one."
        )
    # One technology alone gets a fact only when it settles the work side.
    facts = [
        fact
        for name in names
        if (fact := _fact(name, question, chunks, only))
        and (several or name in only or " at work, " in fact)
    ]
    if facts:
        lines.append(f"Facts from the sources: {' '.join(facts)}")
    if only:
        lines.append(f"Never connect {_and(list(only.values()))} to an employer.")
        if work and len(only) == len(names):
            lines.append('Start the answer with "No, but".')
            # Without the sentence Nova Lite gave one project's tool to another project.
            uses = dict.fromkeys(filter(None, (_project_use(name, chunks) for name in only)))
            if uses:
                lines.append(f"Then say how I used it, only from this: {' '.join(uses)}")
    elif facts and not several:
        # Without this Nova Lite only repeats the fact ("Yes, I've used X at work, at Y.").
        lines.append("Say briefly what I built with it there. Credit no other employer.")
        if not work and _project_use(names[0], chunks):
            lines.append("Then add one short sentence on my personal project that uses it.")
    return f"\n{' '.join(lines)}\n" if lines else ""


def _credits_employer(name: str, sentence: str) -> bool:
    """True when a sentence ties a technology to an employer ("AWS at <Company>")."""
    match = find_technology(name, sentence)
    if not match:
        return False
    text = sentence.casefold()
    before, after = text[: match.start()], text[match.end() :]
    employer = _EMPLOYER.search(after)
    if employer:
        return "personal" not in after[: employer.start()]
    return bool(_EMPLOYER.search(before)) and "personal" not in after


def _without_false_credit(question: str, answer: str, only: dict[str, str], fact: str) -> str:
    if len(only) == len(_names(question)) and not looks_multi_part(question):
        # Nothing asked about was used at an employer, so none belongs in the answer.
        if _EMPLOYER_OR_ITS_CLOUD.search(answer):
            return fact
        yes = re.match(r"\s*yes\b[\s,.!:–—-]*", answer, re.IGNORECASE)
        if yes and _asks_about_work(question):
            rest = re.sub(r"^(In|My)\b", lambda m: m.group(0).lower(), answer[yes.end() :])
            return f"Not at work, but {rest}" if "personal" in rest else fact
        return answer
    kept: list[str] = []
    for sentence in _SENTENCE.split(answer):
        if any(_credits_employer(name, sentence) for name in only):
            sentence = fact
        if sentence not in kept:
            kept.append(sentence)
    return " ".join(kept) if fact in kept else answer


def check_answer(question: str, chunks: list, answer: str) -> str:
    """The finished answer without a false employer, and with every technology asked about.

    Without a personal-only technology the result always starts with ``answer``: the API has
    streamed that part already and sends only what was added.
    """
    if not answer.strip() or is_exact_abstention(answer):
        return answer
    names = _names(question)
    only = personal_only(question, chunks)
    if only:
        fact = (
            f"I've used {_and(list(only.values()))} only in my personal projects, "
            "never for an employer."
        )
        answer = _without_false_credit(question, answer, only, fact)
    if len(names) > 1:
        for name in names:
            if not find_technology(name, answer) and (fact := _fact(name, question, chunks, only)):
                answer = f"{answer.rstrip()} {fact}" if only else f"{answer} {fact}"
    return answer

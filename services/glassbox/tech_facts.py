"""Technologies used only in personal projects, worked out in code (prompt v24).

The live model answered "Have you used AWS in production?" with an employer: a chunk of
that employer's file about deployments (on another cloud) ranked high, and nothing in the
prompt said that AWS belongs to the personal projects only. The skills file does say so, in
one sentence. :func:`tech_hint` puts it at the end of the prompt, where Nova Lite follows
it best, and :func:`corrected` replaces a sentence that says otherwise.

Nothing is said about employers: the retrieved chunks are never a complete list of the
places where something was used, and such a hint moved one employer's work to another.
"""

import re
from itertools import chain

from services.glassbox.fact_sheet import SHEET_SOURCE, skill_places
from services.glassbox.question_parts import looks_multi_part
from services.glassbox.retrieval.search import (
    EXPERIENCE_BY_SOURCE,
    PERSONAL_PROJECT,
    PROFESSIONAL,
    SKILLS_SOURCE,
    TECH_ALIASES,
    asks_about_use,
    experience_of,
    find_technology,
    named_technologies,
    tech_question_terms,
)
from services.glassbox.role_fit import is_role_fit_question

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
# Where a list of my skills stands. The fact sheet (prompt v28) is there for every question.
_SKILL_SOURCES = (SKILLS_SOURCE, SHEET_SOURCE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
# A question that "No, but ..." answers: "Have you used X?", or up to five words ("X at work?").
_YES_NO = re.compile(
    r"^\W*(?:(?:so|and|hey|hi|ok)\W+)*(?:have|has|did|do|does|are|is|was)\b"
    r"|^\s*\S+(?:\s+\S+){0,4}\s*$",
    re.IGNORECASE,
)
_WORK = re.compile(
    r"\b(?:microsoft|google|youtube|fitbit|nationwide|at work|professionally|on the job|"
    r"for an employer|at my (?:current |last |previous |day )?job)\b"
)
_PERSONAL = re.compile(
    r"\b(?:personal|side|own|portfolio)\b|\bthis site\b|basel\.engineering|cryptoking"
)
_NEGATED = re.compile(r"\b(?:not(?! only)|never|no|rather than|outside)\b|n['’]t\b")
# "At <Company>, I used Python to power the backend of basel.engineering" puts a personal
# project in a job. It is dropped: the rest of the answer stands without it.
_PROJECT_NAME = re.compile(r"basel\.engineering|goal buddy|cryptoking", re.IGNORECASE)
_PROJECT_AT_WORK = re.compile(
    r"\bat (?:microsoft|google)\b(?:(?!\b(?:personal|side|own|while|but|and I)\b).)*"
    r"\bto (?:power|build|run) (?:\w+ ){0,4}(?:basel\.engineering|goal buddy|cryptoking)",
    re.IGNORECASE,
)
# "My experience with X and Y is entirely from my personal projects."
_ALL_PERSONAL = re.compile(
    r"\b(?:(?<!not )(?:only|solely|entirely|exclusively|purely)\b|experience (?:is|comes|came))"
    r"[^.;]*\bpersonal projects?\b|\bpersonal projects? only\b",
    re.IGNORECASE,
)
_CLAUSE = re.compile(r";|\b(?:while|but|whereas|although|though)\b")
_YES = re.compile(r"\s*yes\b", re.IGNORECASE)
# What follows a whole list item: "AWS pipelines" and "AWS Lambda" are longer names.
_ITEM_END = r"(?=[,.;:!?]|$| (?:and|or|at|for|in|on|to|with|as|while|but|across|professionally)\b)"


def _spelled(skill: str) -> str:
    """A skill as a pattern: "Foo Bar" is also written "Foo-Bar"."""
    return rf"(?<![\w.-]){re.escape(skill).replace(chr(92) + ' ', '[ -]?')}(?![\w#+-])"


def _longer(chunks: list, name: str = "") -> list[str]:
    """Skills of the fact sheet whose name holds another skill's ("React Native"), or
    ``name``: a different skill, not a use of the shorter one."""
    skills = _skill_places(chunks)
    return [
        skill
        for skill in skills
        for part in ([name] if name else skills)
        if part.casefold() != skill.casefold() and re.search(_word(part), skill, re.IGNORECASE)
    ]


def _found(skills: list[str], question: str) -> tuple[dict[str, int], str]:
    """Where a question names each skill, the longest first, and the question without them."""
    at = {}
    for skill in sorted(set(skills), key=len, reverse=True):
        if match := re.search(_spelled(skill), question, re.IGNORECASE):
            at[skill] = match.start()
            question = re.sub(re.escape(match[0]), "_" * len(match[0]), question)
    return at, question


def _names(question: str, chunks: list | tuple = ()) -> list[str]:
    """The technologies a "have you used X?" question names, in the question's order. With
    ``chunks`` the longest skill name of the fact sheet counts, not a shorter one inside it."""
    if not tech_question_terms(question):
        return []
    at, question = _found(_longer(chunks), question)
    at |= {name: find_technology(name, question).start() for name in named_technologies(question)}
    return sorted(at, key=at.get)


def _shown(name: str, text: str) -> str:
    """The technology as ``text`` spells it."""
    spelling = find_technology(name, text).group(0)
    return re.search(re.escape(spelling), text, re.IGNORECASE).group(0)


def _and(items: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


# My hobbies and opinions. A cheer there ("Go Team!") names no programming language.
_HOBBIES_SOURCE = "private/personal.md"


def _named(name: str, chunks: list) -> bool:
    """True when a source names a technology."""
    return any(
        find_technology(name, chunk.text)
        if name in TECH_ALIASES
        else re.search(_spelled(name), chunk.text, re.IGNORECASE)
        for chunk in chunks
        if chunk.source_path != _HOBBIES_SOURCE
    )


def personal_only(chunks: list) -> dict[str, str]:
    """Technologies the sources tie only to personal projects: name -> source spelling.

    Needs the explicit sentence. A technology that merely is missing from the employers'
    chunks is not settled, and one that an employer's chunk names is never personal-only.
    """
    subjects = [
        match.group(1)
        for chunk in chunks
        if chunk.source_path in _SKILL_SOURCES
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


# Another spelling of the same thing. Any other word is looked for as the visitor typed it:
# TECH_ALIASES also groups related things ("sql" holds MySQL and PostgreSQL), and the use of
# one was told as the use of the other.
_SAME = {
    "postgres": r"postgres(?:ql)?",
    "postgresql": r"postgres(?:ql)?",
    "nodejs": r"node(?:\.| )?js",
    "node.js": r"node(?:\.| )?js",
    "node": r"node(?:\.| )?js",
    ".net": r"(?:\.net|dotnet)",
    "dotnet": r"(?:\.net|dotnet)",
    "reactjs": "react",
    "elasticsearch": r"(?:elasticsearch|elk)",
}
# Places of the sheet that name no project.
_UNNAMED = {"personal projects": "in personal projects", "school": "at school"}
_NOT_AT_WORK = "Say first that I have not used it at work. "
_WHOLE_GROUP = {"kubernetes", "aws", "golang", "springboot"}


def _asked_word(name: str, question: str) -> re.Pattern:
    if name not in TECH_ALIASES:
        return re.compile(_spelled(name), re.IGNORECASE)
    asked = find_technology(name, question).group(0)
    same = _SAME.get(asked, re.escape(asked))
    return re.compile(rf"(?<![\w-]){same}(?![\w#+-])", re.IGNORECASE)


def _asked_name(name: str, question: str) -> str:
    """The technology as the visitor typed it."""
    return _shown(name, question) if name in TECH_ALIASES else name


# A name inside a sentence of the skills file: "..., Widgetry, ..." or "(Widgetry, ...)".
_NAME_IN_LIST = re.compile(
    r"(?:(?<=[a-z,(] )|(?<=\())[A-Z][\w+#-]{2,}(?: [A-Z][\w+#-]+)*(?![\w+#-])"
)


def listed_skills(question: str, chunks: list) -> list[str]:
    """What a "have you used X?" question names and TECH_ALIASES lacks: skills of the fact
    sheet, else a name in the skills file, which the model placed at a project of its choice."""
    if named_technologies(question) or not (
        asks_about_use(question) or is_role_fit_question(question)
    ):
        return []
    at, _ = _found(list(_skill_places(chunks)), question)
    on_sheet = sorted(at, key=at.get)
    return on_sheet or [
        name
        for name in dict.fromkeys(
            name
            for chunk in chunks
            if chunk.source_path == SKILLS_SOURCE
            for name in _NAME_IN_LIST.findall(chunk.text)
        )
        if re.search(_word(name), question, re.IGNORECASE)
        and not _WORK.search(name.casefold())
        and not _PROJECT_NAME.search(name)
    ]


def _sheet_skill(name: str, question: str, chunks: list) -> tuple[str, str] | None:
    """The fact sheet's skill for a technology and where it was used, "" when it is only
    listed there. None when the sheet doesn't have it."""
    word = _asked_word(name, question)
    found = [
        (skill, places)
        for chunk in chunks
        if chunk.source_path == SHEET_SOURCE
        for skill, places in skill_places(chunk.text).items()
        if word.search(skill) or (name in _WHOLE_GROUP and find_technology(name, skill))
    ]
    # "React", not "React Native".
    return next((item for item in found if word.fullmatch(item[0])), found[0] if found else None)


def _on_sheet(name: str, question: str, chunks: list) -> str | None:
    found = _sheet_skill(name, question, chunks)
    return found[1] if found else None


def _split_places(places: str) -> tuple[list[str], list[str]]:
    """The employers and the personal projects among the places of a fact sheet line."""
    names = places.split(", ") if places else []
    jobs = [name for name in names if _WORK.search(name.casefold())]
    return jobs, [name for name in names if name not in jobs]


def _spoken(places: str) -> str:
    """ "Acme, Foo" -> "at Acme and in my personal project Foo"."""
    jobs, others = _split_places(places)
    named = [name for name in others if name not in _UNNAMED]
    spoken = [f"at {_and(jobs)}"] if jobs else []
    if named:
        spoken.append(f"in my personal project{'s' * (len(named) > 1)} {_and(named)}")
    spoken += [_UNNAMED[name] for name in others if name in _UNNAMED]
    return " and ".join(spoken)


def _uses(name: str, question: str, chunks: list) -> list[tuple[str, str]]:
    """(source path, sentence) wherever the sources name the technology as asked."""
    word = _asked_word(name, question)
    longer = [] if name in _WHOLE_GROUP else _longer(chunks, _asked_name(name, question))
    other = re.compile("|".join(map(_spelled, longer)) or r"(?!)", re.IGNORECASE)
    return [
        (chunk.source_path, sentence.strip())
        for chunk in chunks
        if chunk.source_path not in (SHEET_SOURCE, _HOBBIES_SOURCE)
        for sentence in re.split(r"(?<=[.!?])\s+|\n+|;\s", chunk.text)
        if not sentence.startswith("#")
        and (
            find_technology(name, sentence)
            if name in _WHOLE_GROUP
            else word.search(other.sub("", sentence))
        )
    ]


# A question about one kind of skill: the whole list for a place would be recited.
_KIND = re.compile(
    r"\b(?:languages?|databases?|data ?stores?|test(?:s|ing)?|frameworks?|librar(?:y|ies)|cloud|"
    r"front[ -]?end|back[ -]?end|infrastructure|monitoring|messaging|apis?|ci|devops)\b",
    re.IGNORECASE,
)


def used_at(question: str, chunks: list) -> str:
    """For "what did you use at X?": what the fact sheet places at each X the question names.
    Without it the model filled the list from the lines around them."""
    if _KIND.search(question):
        return ""
    there: dict[str, list[str]] = {}
    for chunk in chunks:
        if chunk.source_path == SHEET_SOURCE:
            for skill, places in skill_places(chunk.text).items():
                for place in chain(*_split_places(places)):
                    if re.search(rf"(?<!\w){re.escape(place)}(?!\w)", question, re.IGNORECASE):
                        there.setdefault(place, []).append(skill)
    return "".join(
        f" At {place} I used these: {', '.join(skills)}. Name the ones that fit the question."
        for place, skills in there.items()
    )


def _several(names: list[str], question: str, chunks: list) -> str:
    """For "do you know X and Y?": where the fact sheet says each was used."""
    said = []
    for name in names:
        places, asked = _on_sheet(name, question, chunks), _asked_name(name, question)
        if places:
            said.append(f"I used {asked} {_spoken(places)}.")
        elif places == "" or name not in TECH_ALIASES:  # the skills file has it
            said.append(f"I used {asked}. (Name no place for {asked}.)")
        elif not _named(name, chunks):
            said.append(f"I don't have {asked} in my memory.")
    return f" Say all of this, and no other place: {' '.join(said)}" if said else ""


def _at_work(name: str, question: str, chunks: list) -> bool:
    if any(chunk.source_path == SHEET_SOURCE for chunk in chunks):
        return bool(_split_places(_on_sheet(name, question, chunks) or "")[0])
    return any(
        experience_of(path) == PROFESSIONAL
        or (path == SKILLS_SOURCE and _WORK.search(text.casefold()))
        for path, text in _uses(name, question, chunks)
    )


def used_for(question: str, chunks: list) -> str:
    """What to say about the one technology a question names, from one source sentence: my use
    at work, else in a personal project, else only that I have used it. "" when no source
    names anything like it, or ``tech_hint`` settles it."""
    names = _names(question, chunks) or listed_skills(question, chunks)
    settled = personal_only(chunks)
    if len(names) > 1:
        return _several(names, question, chunks)
    if not names or names[0] in settled:
        return ""
    name, at_work = names[0], PRODUCTION_QUESTION.search(question)
    uses = _uses(name, question, chunks)
    # A sentence that also names a personal-only technology made the answer tie that to work,
    # and answer_gate.py then replaced the answer.
    clean = [use for use in uses if not any(find_technology(other, use[1]) for other in settled)]
    # Retrieval puts the best employer chunk for a named technology last.
    work = [
        use[1]
        for chunk in reversed(chunks)
        for use in _uses(name, question, [chunk])
        if use in clean and experience_of(use[0]) == PROFESSIONAL
    ]
    # The skills file ties some to an employer in a sentence of their own.
    work += [t for path, t in clean if path == SKILLS_SOURCE and _WORK.search(t.casefold())]
    project = next(
        (
            (match.group(0), text)
            for path, text in sorted(uses, key=lambda use: use not in clean)
            if experience_of(path) == PERSONAL_PROJECT
            for chunk in chunks
            if text in chunk.text and (match := _PROJECT_NAME.search(chunk.text))
        ),
        None,
    )
    places = _on_sheet(name, question, chunks)
    jobs, projects = _split_places(places or "")
    if work:
        hint = f" Start with my use at work, only from this: {work[0]}"
        # The sheet names the right project where a retrieved one may only look similar.
        others = ", ".join(projects[:1])
        also = _spoken(others) if others else project and f"in my personal project {project[0]}"
        if also and not at_work:
            hint += f" Then add only that I also use it {also}."
        return hint
    if places and (jobs or not project):
        # No retrieved source says it: the sheet does.
        first = _NOT_AT_WORK if at_work and not jobs else ""
        skill, asked = _sheet_skill(name, question, chunks)[0], _asked_name(name, question)
        # A word that no source has made the model say it doesn't know.
        other = asked.casefold() not in skill.casefold()
        called = f' The sources call it "{skill}".' if other else ""
        said = f"Say that I have used it {_spoken(places)}, and nothing more about it."
        return f"{called} {first}{said}"
    if project:
        first = _NOT_AT_WORK if at_work else ""
        # "It answers questions ..." was copied without saying what "it" is.
        if project[1].startswith("It ") or project[1] not in [text for _, text in clean]:
            return f" {first}Say only that I use it in my personal project {project[0]}."
        return (
            f" {first}Say that it is in my personal project {project[0]} and what for, only from "
            f"this, and name no employer: {project[1]}"
        )
    if uses or places == "":
        return (
            " The sources only list it, so say in one sentence that I have used it, and name no "
            "employer or project."
        )
    if _named(name, chunks):
        return " No source names it, so do not claim it and name nothing similar instead."
    return ""


def _listed(name: str, chunks: list) -> str | None:
    """How the skills file spells a technology, or None when no retrieved part names it."""
    return next(
        (
            _shown(name, chunk.text)
            for chunk in chunks
            if chunk.source_path in _SKILL_SOURCES and find_technology(name, chunk.text)
        ),
        None,
    )


def tech_hint(question: str, chunks: list) -> str:
    """The lines the answer prompt ends with, or "" when there is nothing settled to say."""
    names = _names(question, chunks)
    settled = personal_only(chunks)
    only = [name for name in names if name in settled]
    lines = []
    if settled and not names and PRODUCTION_QUESTION.search(question):
        lines.append(
            f"I used {_and(list(settled.values()))} only in personal projects, so leave them out. "
            "Answer with what the sources say I used at work, only the kind of thing it asks for."
        )
    if only:
        shown = [settled[name] for name in only]
        lines.append(f"Facts from the sources: {_only_fact(shown)}")
        lines.append(f"Never connect {_and(shown)} to an employer.")
        # Said of a technology no work source names, it made the model name an employer for it.
        if others := [
            _asked_name(name, question)
            for name in names
            if name not in settled and _at_work(name, question, chunks)
        ]:
            lines.append(f"That is not true of {_and(others)}: say what the sources say about it.")
        lines += [
            f"I used {spelled} {_spoken(places)}."
            for name, spelled in zip(only, shown, strict=True)
            if (places := _on_sheet(name, question, chunks))
        ]
        if only == names and _work_yes_no(question):
            lines.append('Start the answer with "No, but".')
            # Without the sentence Nova Lite gave one project's tool to another project.
            uses = dict.fromkeys(filter(None, (_project_use(name, chunks) for name in only)))
            if uses:
                lines.append(f"Then say how I used it, only from this: {' '.join(uses)}")
        elif len(names) == 1 and (rest := re.search(r"\band\b(.*)", question)):
            # It was left out without these words, and for an employer without its name.
            place = re.search(r"\b(?:microsoft|google|youtube|fitbit|nationwide)\b", rest[1], re.I)
            about = f", about my work at {place[0]}" if place else ""
            lines.append(f"Then answer the rest of the question{about}.")
        elif only == names and _YES_NO.search(question):
            lines.append("Say what I used it for there.")  # the fact alone was the whole answer
    return f"\n{' '.join(lines)}\n" if lines else ""


def job_technology(question: str, chunks: list) -> str:
    """For "do you fit a <X> job", with an X I have used: what to answer, else ""."""
    names = _names(question, chunks) or listed_skills(question, chunks)
    places = {name: _on_sheet(name, question, chunks) for name in names}
    name = next((name for name in names if places[name]), None)
    if name is None:
        return ""
    jobs = _split_places(places[name])[0]
    shown, side = _asked_name(name, question), PROFESSIONAL if jobs else PERSONAL_PROJECT
    used = f"I've used {shown} {_spoken(', '.join(jobs) or places[name])}"
    told = [chunk for chunk in chunks if experience_of(chunk.source_path) == side]
    uses = list(dict.fromkeys(text for _, text in _uses(name, question, told)))
    uses.sort(key=lambda text: not _BUILT.search(text))
    what = (
        f"Then say in a few plain words what I built with it, only from this: {_brief(uses[0])}"
        if uses
        else "Say nothing of what I built with it: no source does."
    )
    if jobs:
        return f'Start with "Yes. {used}." {what}'
    return (
        f'Start with "{used}, not at work." {what} End with one sentence like "At <Company> I '
        f'<the nearest work its source describes>." Never connect {shown} to an employer.'
    )


def _field(word: str) -> re.Pattern:
    """A word of a job's field with other endings: "payments" finds "payment", but "operating"
    not "operate"."""
    stem = re.sub(r"(?<=\w{4})(?:ing|s)$", "", word)
    return re.compile(rf"(?<!\w){re.escape(stem)}(?:s|ing)?(?!\w)", re.IGNORECASE)


# What I built says more about a job than how it runs.
_BUILT = re.compile(
    r"\bI (?:also |have )?(?:built|designed|led|wrote|rewrote|added|hardened|extended|configured)\b"
)


def _brief(line: str) -> str:
    """A source sentence without its topic words, and a long one cut at a comma: the model
    copies it whole."""
    line = re.sub(r"^(?:On|In) [^,]{1,60} at ([A-Z]\w+), ", r"At \1, ", line)
    line = re.sub(r"^(At [A-Z]\w+), on [^,]{1,60}, I ", r"\1, I ", line).replace(
        " I also ", " I ", 1
    )
    if len(line.split()) <= 35:  # the result often comes last
        return line
    parts = line.split(", ")
    starts = (", ".join(parts[:n]) for n in range(1, len(parts)))
    return next((f"{start}." for start in starts if len(start.split()) > 8), line)


def job_work(topic: list[str], chunks: list) -> str:
    """One sentence on work of the kind a job is about: the fact sheet's line on it, else the
    start of a section headed with it. A word anywhere else may mean something else."""
    lines = {path: [] for path in (SHEET_SOURCE, *EXPERIENCE_BY_SOURCE)}
    for chunk in chunks:
        if chunk.source_path == SHEET_SOURCE:
            told = re.findall(r"^- ((?:At|In) .+?[.])(?:\s|$)", chunk.text, re.MULTILINE)
            lines[SHEET_SOURCE] += [(line, line) for line in told]
        elif chunk.source_path in lines:
            section = re.search(r"^## (.+)\n+(.+?[.!?])(?:\s|$)", chunk.text, re.MULTILINE)
            lines[chunk.source_path] += [section.groups()] if section else []
    words = [_field(word) for word in topic]
    return next(
        (
            _brief(line)
            for named, line in chain(*lines.values())
            if words and all(word.search(named) for word in words)
        ),
        "",
    )


def unused_technology(question: str, chunks: list) -> str:
    """The technology a "do you fit a <X> job" question names when no source names any it
    asks for, else "". The search looks for a named technology on its own, so none was found."""
    names = _names(question, chunks)
    if not names or any(_named(name, chunks) for name in names):
        return ""
    return _asked_name(names[0], question)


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
        elif at_work := list(_WORK.finditer(before)):
            # "At Acme I did A, and in my own project B with <name>" is no use at work.
            rest = before[at_work[-1].end() :] + after
            if not _PERSONAL.search(rest) and not _NEGATED.search(after):
                return True
    return False


# The part of a sentence that is a list for one employer ends here.
_LIST_END = re.compile(r";|\u2014|\b(?:but|while|where|and I|before that|in (?:earlier|my))\b")


# "I used X at Acme", "At Acme, I used X", "I've used X in my personal project Foo and at Acme":
# one skill and its places, nothing else before them.
_USED = r"(?:I(?:['’]ve| have)? (?:also )?(?:used?|worked with|work with))"
_PROJECT = r"(?:my |the |a )?(?:(?:personal|side) )?(?:projects? )?"
_OWN = r"(?:my )?(?:own )?(?:personal|side) projects\b"


def _skill_places(chunks: list) -> dict[str, list[str]]:
    """Skill -> its places on the fact sheet, none for a skill listed without one."""
    return {
        skill: places.split(", ") if places else []
        for chunk in chunks
        if chunk.source_path == SHEET_SOURCE
        for skill, places in skill_places(chunk.text).items()
    }


def _word(name: str) -> str:
    return rf"(?<![\w.-]){re.escape(name)}(?![\w#+-])"


def _supported(skill: str, place: str, chunks: list) -> bool:
    """True when a retrieved source names both: a sentence of the skills file, else a part."""
    return any(
        re.search(_word(skill), text, re.I) and re.search(_word(place), text, re.I)
        for chunk in chunks
        if chunk.source_path != SHEET_SOURCE
        for text in (
            _SENTENCE.split(chunk.text) if chunk.source_path == SKILLS_SOURCE else [chunk.text]
        )
    )


def _says(place: str, text: str) -> bool:
    return re.search(_word(place), text, re.I) is not None


def placed(chunks: list, sentence: str) -> str:
    """``sentence`` without a skill told at a place where the fact sheet doesn't have it (#294).

    "At Acme I used A, B and C", "My stack at Acme was ..." and "I used A, B and C at Acme" lose
    the item. "I used A at Acme", with one skill, becomes where the sheet has A.
    """
    skills = _skill_places(chunks)
    known = {place for places in skills.values() for place in places if place not in _UNNAMED}
    named = [place for place in known if re.search(_word(place), sentence)]
    if not named or _NEGATED.search(sentence.casefold()):
        return sentence
    there = rf"(?:at|in|for|on) {_PROJECT}(?:{'|'.join(map(re.escape, known))})"
    # "at Acme, Initech, and in my personal projects": one claim for each place (#318).
    item = rf"(?:{there}|{_PROJECT}(?:{'|'.join(map(re.escape, known))})|(?:in )?{_OWN})(?![\w’'-])"
    those = rf"(?:{there}(?![\w’'-])|in {_OWN})(?:(?:,? and|,) {item})*"
    # "..., and at Initech I built ..." is the next claim.
    ends = r"(?!(?: (?!and\b|but\b|where\b|while\b)[\w-]+){0,5},? I\b)"
    for skill, places in skills.items():
        # "Docker, Service Fabric, and Java" goes on: Docker is not alone.
        one, alone = _word(skill), rf"{_ITEM_END}(?!,? (?:and )?(?!I\b|(?i:in|at)\b)(?-i:[A-Z.]))"
        claim = re.match(
            rf"\W*(?:yes\b\W*)?(?:{_USED} {one}(?: \w+ly)? {those}{ends}"
            rf"|{those},? {_USED} {one}{alone})",
            sentence,
            re.I,
        )
        if not (places and claim):
            continue
        said = [place for place in named if re.search(_word(place), claim[0])]
        invented = re.search(_OWN, claim[0], re.I) and not _split_places(", ".join(places))[1]
        if invented or any(p not in places and not _supported(skill, p, chunks) for p in said):
            yes = "Yes, " if _YES.match(sentence) else ""
            return f"{yes}I used {skill} {_spoken(', '.join(places))}."
    # "I used A and B at Acme, Initech and Foo" loses a place that has neither.
    several = re.match(
        rf"(?P<start>\W*(?:yes\b\W*)?{_USED} )(?P<list>[^.;:]+?) (?P<those>{those}){ends}",
        sentence,
        re.I,
    )
    listed = re.split(r",? and |, ", several["list"]) if several else []
    if len(listed) > 1 and all(skills.get(skill) for skill in listed):
        said = sorted(
            (place for place in named if _says(place, several["those"])),
            key=several["those"].index,
        )
        true = [
            place
            for place in said
            if any(place in skills[s] or _supported(s, place, chunks) for s in listed)
        ]
        if true and true != said:
            if re.search(_OWN, several["those"], re.I):
                true.append("personal projects")
            kept = f"{several['start']}{several['list']} {_spoken(', '.join(true))}"
            return kept + sentence[several.end() :]
    # "I used A at Acme and B in Foo": the same for B.
    for skill, places in skills.items():
        second = re.match(
            rf"(?P<first>\W*(?:yes\b\W*)?{_USED} [^.;]+? {there},? and (?:{_USED} )?)"
            rf"(?P<second>{_word(skill)} {there})",
            sentence,
            re.I,
        )
        if places and second and not any(_says(place, second["second"]) for place in places):
            if not any(_says(p, second["second"]) and _supported(skill, p, chunks) for p in named):
                sentence = f"{second['first']}{skill} {_spoken(', '.join(places))}."
    place = named[0]
    if len(named) > 1 or place not in _split_places(place)[0]:
        return sentence
    end = _LIST_END.search(sentence)
    head, rest = (sentence[: end.start()], sentence[end.start() :]) if end else (sentence, "")
    at = rf"at {re.escape(place)}\b"
    # The place first, or last after nothing but the list.
    listed = (
        rf"\W*(?:yes\b\W*)?(?:(?:my (?:[\w-]+ ){{0,3}})?{at}"
        rf"|{_USED} (?:(?!\b(?:for|to|with|in|on|at|as)\b)[^;:])+ {at}\W*$)"
    )
    if _PERSONAL.search(head.casefold()) or not re.match(listed, head, re.I):
        return sentence
    for skill, places in skills.items():
        if place not in places and re.search(_word(skill), head):
            head = _without_item(re.escape(skill), head) or head
    return head + rest


# Words that don't tell one piece of work from another.
_COMMON = set(
    "an as at be by do he if in is it me my no of on or so to up us we the and for with from "
    "that this which what was were who his her you your our mine into using via them their "
    "new all also have has had been did one core work project effort initiative team group "
    "engineer engineering developer service system software microsoft google azure "
    "distributed design implementation development deployment lead led leader leading "
    "technical headed heading spearheaded build built designed".split()
)
_ENDING = re.compile(r"(?<=\w{3})(?:ing|ed|es|e|s)$")


def _content(text: str) -> set[str]:
    """The words a piece of work is known by, without their endings."""
    words = re.findall(r"[a-z0-9+#]{2,}|\d", text.casefold())
    return {_ENDING.sub("", word) for word in words} - {_ENDING.sub("", w) for w in _COMMON}


_LEADS = re.compile(
    r"\b(?:led|lead|leading|leader|head(?:ed|ing)|spearhead(?:ed|ing))\b", re.IGNORECASE
)
_MADE = r"(?:[a-z]+ed|built|wrote|rewrote|set up|ran)"
# "I designed and built", "I built some of": my part, as a source tells it.
_MY_PART = re.compile(
    rf"\bI (?:also |have )?(?P<part>{_MADE}(?:(?:,| and|, and| or) {_MADE})*(?: (?:to|on|with)\b)?"
    r"(?: (?:most|(?:an? )?(?:\w+ )?parts?) of)?) "
    r"(?P<work>.+?)(?=[,;.](?:\s|$)| (?:that|which|to|by|so|using)\b|$)"
)
_LED_CLAIM = re.compile(
    r"\bI(?:['’]ve| have)?(?P<also> also)? (?:led|headed(?: up)?|spearheaded"
    r"|(?:was|served as|acted as) (?:the|an?) (?:\w+ )?lead(?: engineer| developer)?"
    r"(?: (?:on|for|of|in|behind))?)\b ?"
    rf"(?P<what>.*?)(?=[,;.!](?:\s|$)| (?:but|while|which)\b| and (?:I|{_MADE})\b|$)"
)
_TASK = (
    r"(?:design|architecture|implementation|development|deployment|delivery|creation|build"
    r"|building|construction|hardening|rollout|effort|work|project|initiative|team|group|engineers)"
)
_DO = r"(?:design|build|create|develop|implement|deploy|deliver)"
# "the design and deployment of X", "a team that built X", "designing X": what stands before X.
_BEFORE_WORK = re.compile(
    rf"^(?:(?:the|an?|our) )?(?:[\w-]+ ){{0,2}}?{_TASK}(?:(?:,| and|, and) {_TASK})* "
    rf"(?:(?:of|for|on|behind)|to {_DO}(?: and {_DO})?|that {_MADE}(?: and {_MADE})?) "
    r"|^(?:design|build|creat|develop|implement|deploy|deliver)ing(?: and \w+ing)? "
)
_AFTER_WORK = re.compile(r" (?:work|efforts?|projects?|initiatives?)(?= (?:at|for|in)\b|$)")
# "the extension of X": a source's verb before it reads "I built the extension of X".
_ACTION = re.compile(r"(?:the|an?|our) (?:[\w-]+ ){1,4}?(?:of|from|through|into|to)\b")
_THAT_WORK = re.compile(
    r"(?:(?:on|for|of) )?(?:it|this|that|there|(?:the|this|that) (?:work|project|effort|design"
    r"|team|initiative))?(?: (?:at|there)\b.*)?$"
)

# "Yes, I led that project." and nothing of what it was.
_ONLY_LED = re.compile(r"\W*(?:yes\b\W*)?I\b(?!.* and (?!I\b))", re.IGNORECASE)


def _only_named(about: set[str], chunks: list) -> bool:
    """True when one sentence has all of ``about``, and no sentence or part with it tells of
    something I led."""
    lines = [
        (line, chunk.source_path != SHEET_SOURCE and _LEADS.search(chunk.text))
        for chunk in chunks
        for line in _SENTENCE.split(chunk.text)
        if about <= _content(line)
    ]
    return bool(lines) and not any(near or _LEADS.search(line) for line, near in lines)


def _not_led(about: set[str], chunks: list, sentence: str) -> tuple[str, str] | None:
    """What a source says I did on the work ``about``, and its line, when none says I led it.
    One word is enough at the employer that the sentence names too."""
    sources = sorted(chunks, key=lambda chunk: chunk.source_path != SHEET_SOURCE)
    told = [line.strip("- ") for chunk in sources for line in _SENTENCE.split(chunk.text)]
    shared = max((len(about & _content(t)) for t in told if _LEADS.search(t)), default=0)
    if shared > 1 or 2 * shared >= len(about):
        return None
    best, found = 0, None
    for line in told:
        part = _MY_PART.search(line)
        if not part or _LEADS.search(line):
            continue
        named = line if part["work"] == "everything" else part["work"]
        count = len(about & _content(named))
        there = set(_WORK.findall(line.casefold())) & set(_WORK.findall(sentence.casefold()))
        if count > best and (count > 1 or (len(about) == 1 and there)):
            best, found = count, (part["part"], line)
    return found


_RESULT_VERB = (
    r"(?:cut|reduced?|eliminated?|lowered|lower|improved?|increased?|raised?|saved?|shipped|ship"
    r"|boosted|boost|stabilized?|stopped|stop|ended|drove|drive|delivered|deliver)"
)
# "led teams that cut A and B", "led a group of cooks on A": a group and what it did.
_LED_GROUP = re.compile(
    r"\bled (?P<group>(?:(?!(?:of|on|to|in|for|with|across|by|from|and)\b)[\w-]+ ){0,4}?"
    r"(?P<noun>teams?|groups?|engineers|developers|efforts?|projects?|initiatives?)"
    r"(?: of(?: [\w-]+){1,4}?)?) "
    rf"(?P<link>that|which|who|to(?= {_RESULT_VERB}\b)|on|in) "
    r"(?P<did>.+?)(?=[.;!?](?:\s|$)|,? (?:and|but|while|where) "
    rf"(?:I\b|at [A-Z]|(?!{_RESULT_VERB}\b){_MADE}\b)|$)"
)
# Words that two different results share.
_ANY_RESULT = re.compile(
    rf"\b(?:{_RESULT_VERB}|\d|(?:hour|day|week|month|year)s?|about|roughly|zero|recurring"
    r"|reliability|performance)\b"
)


def _all_led(did: str, chunks: list) -> bool:
    """True when a line on something I led tells of each part of "A, B and C"."""
    lines = [
        _content(line)
        for chunk in chunks
        for line in _SENTENCE.split(chunk.text)
        if _LEADS.search(line)
    ]
    for part in re.split(r",? and |, ", did):
        about = _content(_ANY_RESULT.sub("", part.casefold()))
        shared = max((len(about & line) for line in lines), default=0)
        if about and shared < 2 and 2 * shared < len(about):
            return False
    return True


def led_group(chunks: list, sentence: str) -> str:
    """``sentence`` without "led teams that" before work or results that no source says I led,
    and with "a team" for "teams" before those that one does (prompt v36).

    "I led teams that cut A and B" becomes "I cut A and B": leading the work on A says nothing
    about B. "I've led teams" alone stays.
    """
    claim = _LED_GROUP.search(sentence)
    if not claim or not any(_LEADS.search(chunk.text) for chunk in chunks):
        return sentence
    if _NEGATED.search(_CLAUSE.split(sentence[: claim.start()].casefold())[-1]):
        return sentence
    link, did = claim["link"], claim["did"]
    if _all_led(did, chunks):
        if claim["noun"] != "teams" or not _content(did):
            return sentence
        return f"{sentence[: claim.start('group')]}a team{sentence[claim.end('group') :]}"
    if link in ("that", "which", "who") and not re.match(rf"{_RESULT_VERB}\b", did):
        return sentence  # "a team that built X": led() has the words for my part
    said = {"to": "worked to ", "on": "worked on ", "in": "worked in "}.get(link, "")
    return f"{sentence[: claim.start()]}{said}{sentence[claim.start('did') :]}"


def led(question: str, chunks: list, sentence: str) -> str:
    """``sentence`` without "I led" for work that no source says I led (#318): it gets the
    words a source has for my part ("designed", "built some of"), or "worked on" when a source
    only names the work. A "Yes" to "were you the lead?" goes too, it says the same.

    Work no source describes, or only vaguely, is left as it is. Nothing becomes a denial.
    """
    claim = _LED_CLAIM.search(sentence)
    yes = re.match(r"\W*yes\b\W*(?=(?:I|at|on|in)\b)", sentence, re.I)
    if not _LEADS.search(question):
        yes = None
    elif yes and not claim:
        if _not_led(_content(question), chunks, sentence):
            return sentence[yes.end()].upper() + sentence[yes.end() + 1 :]
        return sentence
    if not claim or _NEGATED.search(_CLAUSE.split(sentence[: claim.start()].casefold())[-1]):
        return sentence
    what = claim["what"]
    if re.match(r"(?:at|in|on|for|from|was|is|has)\b", what):
        return sentence  # "The pilot I led at Acme was small": the work stands before it
    unnamed = _THAT_WORK.match(what)
    if unnamed and not _ONLY_LED.match(sentence):
        return sentence
    about = _content(question if unnamed else what)
    if len(about) == 1 and not what.startswith("the "):
        return sentence  # "backend teams"
    mine = _not_led(about, chunks, sentence)
    if mine and unnamed:
        return _brief(mine[1])
    start = yes.end() if yes else 0
    if mine:
        part, work = mine[0], _AFTER_WORK.sub("", _BEFORE_WORK.sub("", what))
        if _ACTION.match(work):
            part, work = "worked on", what
        said = f"I{claim['also'] or ''} {part} {work}"
    elif what.startswith("the ") and len(about) > 1 and _only_named(about, chunks):
        said = f"I{claim['also'] or ''} worked on {what}"
    elif yes and _not_led(_content(question), chunks, sentence):
        said = claim[0]  # other work than the question's, which I did lead
    else:
        return sentence
    mended = sentence[start : claim.start()] + said + sentence[claim.end() :]
    return mended[0].upper() + mended[1:]


# "I built the kite framework, which became the standard".
_RESULT = re.compile(
    rf"\bI (?:also |have )?{_MADE}(?: and {_MADE})* (?P<work>[^,;]+?)(?P<result>, which [^;]+?)"
    r"(?P<end>[.!]?)$"
)


def own_result(chunks: list, sentence: str) -> str:
    """``sentence`` without a result that the sources tell of other work (#318).

    Only when the sources have the result, each time of work that goes by another name, and a
    sentence elsewhere has the whole name of this one.
    """
    claim = _RESULT.search(sentence)
    if not claim or _PERSONAL.search(sentence.casefold()):
        return sentence
    work, result = _content(claim["work"]), _content(claim["result"])
    lines, others = [], []
    for chunk in chunks:
        before, mine = "", None
        for line in _SENTENCE.split(chunk.text):
            before = f"{before} {line}"
            mine = _MY_PART.search(line) or mine
            lines.append(_content(line))
            if len(result & lines[-1]) >= 0.7 * len(result):
                about = _content(mine["work"]) if mine else set()
                others.append(bool(about - work) and not work <= _content(before))
    if len(result) < 3 or not others or not all(others):
        return sentence
    if not any(work <= line for line in lines):
        return sentence
    return f"{sentence[: claim.start('result')]}{claim['end']}"


def _work_yes_no(question: str) -> bool:
    """True for one question that "No, but ..." answers: "Have you used X at work?"."""
    work = PRODUCTION_QUESTION.search(question) or _WORK.search(question.casefold())
    return bool(work and _YES_NO.search(question)) and not looks_multi_part(question)


def _without(name: str, sentence: str) -> str | None:
    """``sentence`` with a technology taken out of its list, or None when it is in no list."""
    return _without_item(re.escape(find_technology(name, sentence.casefold()).group(0)), sentence)


def _without_item(spelling: str, sentence: str) -> str | None:
    item = rf"(?<![\w-])(?i:{spelling})(?: \([^()]*\))?"
    # The next item is a name too: "AWS and Azure", not "AWS and built ...".
    name_next = r"(?!I\b)(?=[A-Z0-9])"
    for pattern in (
        rf"{item} and {name_next}",
        rf"(?:,? and|,) {item}{_ITEM_END}",
        rf"{item}, {name_next}",
        rf"{item},? and {name_next}",
    ):
        shorter, found = re.subn(pattern, "", sentence, count=1)
        if found:
            # "both AWS and Azure" leaves one.
            return re.sub(r"\bboth (?=[A-Z][\w.+#]*\b(?!,? and\b))", "", shorter)
    return None


def corrected(question: str, chunks: list, sentence: str, *, first: bool) -> str:
    """``sentence`` without a claim that a personal-only technology was used at work.

    The technology leaves a list that also names other things. Otherwise, and when the
    question asks about it, the settled fact replaces the sentence. ``first`` is the
    answer's first sentence, where a "Yes" to a work question makes the claim by itself.
    """
    if not first and _PROJECT_AT_WORK.search(sentence):
        return ""
    names = _names(question)
    settled = personal_only(chunks)
    if wrong := _covers_too_much(sentence, settled, chunks):
        right = [shown for name, shown in settled.items() if find_technology(name, sentence)]
        used = [
            f"{listed} is on my list of skills." for n in wrong if (listed := _listed(n, chunks))
        ]
        return _only_fact(right) if right else " ".join(used)
    false = [name for name in settled if _ties_to_work(name, sentence)]
    shorter = sentence if false and not set(false) & set(names) else None
    while shorter and (left := [name for name in false if _ties_to_work(name, shorter)]):
        shorter = _without(left[0], shorter)
    if shorter:
        return shorter
    if not false and first and _YES.match(sentence) and _work_yes_no(question):
        asked = [name for name in names if name in settled]
        if asked == names or not _PERSONAL.search(sentence.casefold()):
            none_named = not named_technologies(sentence)
            false = [name for name in asked if none_named or find_technology(name, sentence)]
    return _only_fact([settled[name] for name in false]) if false else sentence


def _covers_too_much(sentence: str, settled: dict[str, str], chunks: list) -> list[str]:
    """The technologies a sentence wrongly says I used only in personal projects."""
    claim = sentence.casefold().replace("never for an employer", "")
    if not _ALL_PERSONAL.search(claim) or _WORK.search(claim):
        return []
    mixed = any(find_technology(name, sentence) for name in settled)
    return [
        name
        for name in named_technologies(sentence)
        if name not in settled
        and (
            mixed
            or any(
                experience_of(chunk.source_path) == PROFESSIONAL
                and find_technology(name, chunk.text)
                for chunk in chunks
            )
        )
    ]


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
    for name in (name for name in names if not find_technology(name, answer)):
        if name in settled:
            facts.append(_only_fact([settled[name]]))
        elif listed := _listed(name, chunks):
            facts.append(f"{listed} is on my list of skills.")
    return " ".join(facts)

"""Questions about whether I fit a kind of job (prompt v26, card #285).

"Are you a fit for a <role> role?" retrieves the work and also the section on the roles I am
looking for. That heading is closest to the question, so Nova Lite copied it as the whole
answer whenever the introduction ranked a little lower. The lines at the end of the prompt,
where Nova Lite follows them best, say what answers the question: the work.

Which answers are possible is decided here, not by the model: it refused software jobs the
sources support, and stretched software work to fit a sales job.
"""

import re

_WHO = (
    r"(?:you|u|basel|he|this (?:person|guy|candidate)"
    r"|your (?:background|experience|skills?|profile))"
)
_SOFTWARE_JOB = (
    r"\b(?:(?<!civil )(?<!mechanical )(?<!electrical )(?<!chemical )(?<!sales )engineer(?:ing|s)?"
    r"|dev(?:eloper|elopment|ops)?|sre|programmer|architect|tester|qa|back-?end|front-?end"
    r"|full[- ]?stack|platform|infra(?:structure)?|mobile|software|dba|databases?)\b"
)
_OTHER_FIELD = r"scientist|researcher|analyst|designer"
_JOB = (
    rf"(?:{_SOFTWARE_JOB}|\b(?:roles?|positions?|jobs?|openings?|engineers?|{_OTHER_FIELD}"
    r"|administrator|admin|consultant|specialist|manager|lead)\b)"
)
_FIT = (
    r"(?:fit|match|suited|suitable|qualif(?:y|ied)|cut out|what it takes"
    r"|right(?= for)|the (?:right (?!size)\w+|skills|background|experience)"
    r"|(?:good|great|strong) (?:candidate|hire|addition))"
)
# The words between two parts of the pattern: one sentence (".NET" does not end it), and
# bounded, so a long message can't make the search slow.
_GAP = r"(?:[^.?!]|\.(?=\w)){0,80}?"
# Up to a software job, not past another field: "a data scientist for our platform team".
_SOFTWARE_GAP = rf"(?:(?!\b(?:{_OTHER_FIELD})\b)(?:[^.?!]|\.(?=\w))){{0,80}}?{_SOFTWARE_JOB}"
_ROLE_FIT = re.compile(
    # "Are you a good fit for a <job>?", "Is your background a match for <job>?", "Fit for <job>?"
    rf"(?:\b{_WHO}\b{_GAP}|^\W*(?:good |great )?)\b"
    rf"{_FIT} (?:for|as|with|4|to (?:be|do|fill|become|work|an?|the))\b{_GAP}{_JOB}"
    # "Do your skills match a <job> role?"
    rf"|\b{_WHO} (?:fit|match) an?\b{_GAP}\b(?:role|position|job)\b"
    # "Would you fit our <software job> opening?"
    rf"|\b{_WHO} (?:fit|match) (?:an?|our)\b{_SOFTWARE_GAP}{_GAP}\b(?:role|position|job|opening)\b"
    # "We're hiring a <job>, would you fit?"
    rf"|{_JOB}.{{0,200}}\b{_WHO} (?:be )?(?:a )?(?:good |great |strong )?"
    r"(?:fit|match|qualify|qualified)\s*\?*$"
    # "Would you make a good <job>?", "Could you work as a <job>?"
    rf"|\b(?:would|could|can) {_WHO} "
    r"(?:(?:be|become|fill|work as) (?:an?|our|the)|make an? (?:good|great|strong)) "
    rf"(?:[\w+#./-]+ ){{0,4}}?{_JOB}(?: (?:for|on|at) (?:us|\w+ (?:team|company)))?\s*(?:[?.!,]|$)"
    # "Why should we hire you as a <job>?"
    rf"|\bhire {_WHO} (?:for|as)\b{_GAP}{_JOB}"
    # "Opening for a <job>. Would that suit you?"
    rf"|{_JOB}.{{0,200}}\b(?:would|does) (?:that|this|it) (?:suit|fit) you\s*\?*$"
    # "We're hiring a <software job>, is that you?", but not "the engineer who built it"
    rf"|\b(?:hiring|(?:looking for|need|want) an?)\b{_SOFTWARE_GAP}(?:(?!\bwho\b).){{0,200}}"
    r"\b(?:is|could|would) (?:that|this|it) (?:be )?(?:you|u)\s*\?*$"
    # "Mobile developer?", "Are you a data engineer?": only fields, as "a Microsoft engineer" or
    # "a self-taught developer" asks something else.
    r"|^\W*(?:(?:are|r) (?:you|u) (?:an? )?)?(?:(?:senior |site )?"
    r"(?:mobile|data|security|devops|test|qa|release|reliability|hardware|embedded)"
    r" (?:engineer|dev|developer)"
    r"|dba|sre)\W*$",
    re.IGNORECASE,
)
# "Which roles are you a good fit for these days?" asks for the roles I am looking for.
_WHICH_ROLE = re.compile(
    r"\b(?:what|which)(?: (?:kinds?|types?|sorts?) of)? (?:roles?|jobs?|positions?)\b", re.I
)
_PAST = re.compile(r"\bdid (?:you|u|he|basel) qualify\b|\bpromot(?:ion|ed)\b", re.IGNORECASE)
_SOFTWARE = re.compile(_SOFTWARE_JOB, re.IGNORECASE)
_FRONTEND = re.compile(r"\b(?:front[- ]?end|ui|web|react)\b", re.IGNORECASE)
# "A junior backend role", but not "you will mentor junior engineers" in a job description.
_LEVEL = re.compile(
    r"\b(?:principal|staff|junior|entry[- ]level) (?:[\w-]+ ){0,3}?"
    r"(?:engineer|developer|architect|role|position|job)\b",
    re.IGNORECASE,
)

# The words before the job noun: "a <video streaming> engineer".
_KIND = re.compile(
    r"((?:[\w+#./-]+ ){1,5})(?:engineer(?:ing)?|dev(?:eloper)?|programmer|architect|role"
    r"|position|job|opening)\b",
    re.IGNORECASE,
)
_FIELD_ALONE = re.compile(r"\b(?:dba|sre|qa|devops|tester)\b", re.IGNORECASE)
_BEFORE_KIND = re.compile(
    r".*\b(?:an?|the|our|your|for|as|hiring|you|this|that|some|any|of|we|need|in)\b", re.IGNORECASE
)
# What my work is as a whole: no single section or line says it, so the model looks.
_BROAD = (
    r"back[- ]?end|front[- ]?end|full[- ]?stack|software|platform|infra(?:structure)?|cloud|web|ui"
    r"|distributed(?: systems?)?|developer (?:tools|tooling|experience)|solutions?"
)
# A level or an employer is no field of work.
_NO_FIELD = re.compile(
    rf"\b(?:{_BROAD}|senior|junior|staff|principal|lead|entry|mid|level|experienced|good|great"
    r"|strong|remote|full[- ]time|contract|engineer(?:ing)?|dev(?:eloper)?|administrator|admin"
    r"|team|and|or|site|microsoft|google)\b|^\W*systems?\b",
    re.IGNORECASE,
)
# What the sources call it. "design" alone is in "design reviews".
_FIELD = {
    "dba": "database",
    "sre": "reliability",
    "qa": "test",
    "tester": "test",
    "devops": "ci/cd",
    "design": "design system",
}

_NEAREST = "at <Company> I <the nearest work its source describes>."


def is_role_fit_question(question: str) -> bool:
    return (
        bool(_ROLE_FIT.search(question))
        and not _WHICH_ROLE.search(question)
        and not _PAST.search(question)
    )


def job_topic(question: str) -> list[str]:
    """What kind of software job it is: ["video", "streaming"]. [] for any other job, and for a
    broad one ("a senior backend role")."""
    if not is_role_fit_question(question) or not _SOFTWARE.search(question):
        return []
    fields = [_BEFORE_KIND.sub("", match[1]) for match in _KIND.finditer(question)]
    for field in [*fields, *_FIELD_ALONE.findall(question)]:
        words = re.split(r"[\s/-]+", _NO_FIELD.sub(" ", field.casefold()))
        if topic := [_FIELD.get(word, word) for word in words if len(word) > 1]:
            return topic
    return []


def role_fit_hint(question: str, unused: str = "", technology: str = "", work: str = "") -> str:
    """The lines the answer prompt ends with, or "" for any other question.

    The sources settle the rest (``tech_facts.py``): ``unused`` is a technology the job is
    about that none names, ``technology`` what to say of one I have used, and ``work`` a
    sentence on work of that kind.
    """
    if not is_role_fit_question(question):
        return ""
    # One slot per answer shape: a second one ("In <that job> I also <another thing>") made the
    # model credit one employer's results to another, or to a personal project.
    built = "At <Company> I <built or ran something of that kind, with its result>."
    if unused:
        shapes = (
            f'No source names {unused}, so answer like "I haven\'t used {unused}, but {_NEAREST}"'
        )
    elif technology:
        shapes = technology
    elif _LEVEL.search(question):
        shapes = (
            "It asks about a level, not only a field, so say neither yes nor no: answer like "
            f'"{built}" with the one or two pieces of work that show most responsibility.'
        )
    elif work:
        shapes = (
            'Answer like "Yes. At <Company or project> I <what I did, in a few plain words, with '
            f'its result>." and use only this: {work}'
        )
    elif job_topic(question) and not re.search(rf"\b(?:{_BROAD})\b", question, re.IGNORECASE):
        shapes = (
            "No source shows work in that very field, so never say that other work is part of "
            f'it: answer like "Not as my main job, but {_NEAREST}"'
        )
    else:
        frontend = _FRONTEND.search(question)
        project = "In my personal project <Project> I <built something of that kind>."
        shapes = (
            f'If a source describes work of that very kind, answer like "Yes. {built}" '
            # With this shape too, the model moved an employer's dashboards to a personal project.
            + ("" if frontend else f'or "Yes. {project}" ')
            + "with one to three such pieces of work. If no source does, never stretch other work "
            "to fit, however impressive: answer like "
        )
        if _SOFTWARE.search(question):
            shapes += f'"Not as my main job, but {_NEAREST}"'
        else:
            shapes += '"Not really, that isn\'t my field. I <what I do, in plain words>."'
        if frontend:
            shapes += (
                " This job has frontend work, so name the user interfaces I built, not backend "
                "services."
            )
    return (
        "\nThis asks whether I fit a kind of job. The work I have done answers it, never the "
        f"roles I am looking for. {shapes} Keep it to two or three short, plain sentences, with "
        "no list of technologies, and claim nothing the sources don't say.\n"
    )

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
    r"|full[- ]?stack|platform|infra(?:structure)?|mobile|software)\b"
)
_JOB = (
    rf"(?:{_SOFTWARE_JOB}|\b(?:roles?|positions?|jobs?|openings?|engineers?|scientist|researcher"
    r"|analyst|designer|administrator|admin|consultant|specialist|manager|lead)\b)"
)
_FIT = (
    r"(?:fit|match|suited|suitable|qualif(?:y|ied)|cut out|what it takes"
    r"|the (?:right \w+|skills|background|experience)|(?:good|great|strong) candidate)"
)
# The words between two parts of the pattern: one sentence (".NET" does not end it), and
# bounded, so a long message can't make the search slow.
_GAP = r"(?:[^.?!]|\.(?=\w)){0,80}?"
_ROLE_FIT = re.compile(
    # "Are you a good fit for a <job>?", "Is your background a match for <job>?", "Fit for <job>?"
    rf"(?:\b{_WHO}\b{_GAP}|^\W*(?:good |great )?)\b"
    rf"{_FIT} (?:for|as|with|4|to (?:be|do|fill|become|work|an?|the))\b{_GAP}{_JOB}"
    # "Do your skills match a <job> role?"
    rf"|\b{_WHO} (?:fit|match) an?\b{_GAP}\b(?:role|position|job)\b"
    # "We're hiring a <job>, would you fit?"
    rf"|{_JOB}.{{0,200}}\b{_WHO} (?:be )?(?:a )?(?:good |great |strong )?"
    r"(?:fit|match|qualify|qualified)\s*\?*$"
    # "Would you make a good <job>?", "Could you work as a <job>?"
    rf"|\b(?:would|could|can) {_WHO} "
    r"(?:(?:be|become|fill|work as) (?:an?|our|the)|make an? (?:good|great|strong)) "
    rf"(?:[\w+#./-]+ ){{0,4}}?{_JOB}(?: (?:for|on|at) (?:us|\w+ (?:team|company)))?\s*(?:[?.!,]|$)"
    # "Why should we hire you as a <job>?"
    rf"|\bhire {_WHO} (?:for|as)\b{_GAP}{_JOB}",
    re.IGNORECASE,
)
# "Which roles are you a good fit for these days?" asks for the roles I am looking for.
_WHICH_ROLE = re.compile(
    r"\b(?:what|which)(?: (?:kinds?|types?|sorts?) of)? (?:roles?|jobs?|positions?)\b", re.I
)
_SOFTWARE = re.compile(_SOFTWARE_JOB, re.IGNORECASE)
_FRONTEND = re.compile(r"\b(?:front[- ]?end|ui|web|react)\b", re.IGNORECASE)
# "A junior backend role", but not "you will mentor junior engineers" in a job description.
_LEVEL = re.compile(
    r"\b(?:principal|staff|junior|entry[- ]level) (?:[\w-]+ ){0,3}?"
    r"(?:engineer|developer|architect|role|position|job)\b",
    re.IGNORECASE,
)

_NEAREST = "at <Company> I <the nearest work its source describes>."


def is_role_fit_question(question: str) -> bool:
    return bool(_ROLE_FIT.search(question)) and not _WHICH_ROLE.search(question)


def role_fit_hint(question: str, unused: str = "") -> str:
    """The lines the answer prompt ends with, or "" for any other question.

    ``unused`` is a technology the job is about that no source names.
    """
    if not is_role_fit_question(question):
        return ""
    # One slot per answer shape: a second one ("In <that job> I also <another thing>") made the
    # model credit one employer's results to another, or to a personal project.
    work = "At <Company> I <built or ran something of that kind, with its result>."
    if unused:
        shapes = (
            f'No source names {unused}, so answer like "I haven\'t used {unused}, but {_NEAREST}"'
        )
    elif _LEVEL.search(question):
        shapes = (
            "It asks about a level, not only a field, so say neither yes nor no: answer like "
            f'"{work}" with the one or two pieces of work that show most responsibility.'
        )
    else:
        frontend = _FRONTEND.search(question)
        project = "In my personal project <Project> I <built something of that kind>."
        shapes = (
            f'If a source describes work of that very kind, answer like "Yes. {work}" '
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

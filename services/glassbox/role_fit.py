"""Questions about whether I fit a kind of job (prompt v26, card #285).

"Are you a fit for a <role> role?" retrieves the work and also the section on the roles I am
looking for. That heading is closest to the question, so Nova Lite copied it as the whole
answer whenever the introduction ranked a little lower. A line at the end of the prompt,
where Nova Lite follows it best, says what answers the question: the work, or a plain no.
"""

import re

_WHO = (
    r"(?:you|u|basel|he|this (?:person|guy|candidate)"
    r"|your (?:background|experience|skills?|profile))"
)
_JOB = (
    r"\b(?:roles?|positions?|jobs?|openings?|engineer(?:ing|s)?|dev(?:eloper|elopment|ops)?|sre"
    r"|programmer|architect|scientist|researcher|analyst|designer|tester|administrator|admin"
    r"|consultant|specialist|manager|lead|back-?end|front-?end|full[- ]?stack|platform"
    r"|infra(?:structure)?)\b"
)
_FIT = (
    r"(?:fit|match|suited|suitable|qualif(?:y|ied)|cut out|what it takes|the right \w+"
    r"|(?:good|great|strong) candidate)"
)
_ROLE_FIT = re.compile(
    # "Are you a good fit for a <job>?", "Is your background a match for <job> work?"
    rf"\b{_WHO}\b[^.?!]*\b(?:match an?|{_FIT}"
    rf" (?:for|as|with|4|to (?:be|do|fill|become|work|an?|the)))\b[^.?!]*{_JOB}"
    # "We're hiring a <job>, would you fit?"
    rf"|{_JOB}.*\b{_WHO} (?:be )?(?:a )?(?:good |great |strong )?"
    r"(?:fit|match|qualify|qualified)\s*\?*$"
    # "Would you make a good <job>?", "Could you work as a <job>?"
    rf"|\b(?:would|could|can) {_WHO} "
    r"(?:(?:be|become|fill|work as) (?:an?|our|the)|(?:make|do) an?)\b"
    rf"(?![^.?!]*\b(?:remote|hybrid|on-?site|contract|freelance|part-?time)\b)[^.?!]*{_JOB}"
    # "Why should we hire you as a <job>?"
    rf"|\bhire {_WHO} (?:for|as)\b[^.?!]*{_JOB}",
    re.IGNORECASE,
)
# "Which roles are you a good fit for these days?" asks for the roles I am looking for.
_WHICH_ROLE = re.compile(
    r"\b(?:what|which)(?: (?:kinds?|types?|sorts?) of)? (?:roles?|jobs?|positions?)\b", re.I
)

# "(Kafka, Redis, Kusto)": the model copied these into the answer whatever the prompt said.
_BRACKETED_LIST = re.compile(r" ?\([^()]*,[^()]*\)")

# Words of such a question that say nothing about the job's subject: not worth a text search.
FIT_WORDS = frozenset(
    """
    fit match suited suitable qualify qualified cut right person candidate good great strong
    takes background experience skills profile basel hire hiring work make become fill handle
    role roles position positions job jobs opening openings engineer engineers engineering
    developer specialist consultant lead senior staff junior team
    """.split()
)


def is_role_fit_question(question: str) -> bool:
    return bool(_ROLE_FIT.search(question)) and not _WHICH_ROLE.search(question)


def without_bracketed_lists(text: str) -> str:
    """Source text for a job-fit answer, which names work and not a list of technologies."""
    return _BRACKETED_LIST.sub("", text)


def role_fit_hint(question: str) -> str:
    """The line the answer prompt ends with, or "" for any other question."""
    if not is_role_fit_question(question):
        return ""
    # One slot per answer shape: a second one ("In <that job> I also <another thing>") made the
    # model credit one employer's results to another, or to a personal project.
    return (
        "\nThis asks whether I fit a kind of job. The work I have done answers it, never the "
        "roles I am looking for. If a source describes work of that very kind, answer like "
        '"Yes. At <Company> I <built or ran something of that kind, with its result>." or '
        '"Yes. In my personal project <Project> I <built something of that kind>." with one to '
        "three such pieces of work. If no source does, never stretch other work to fit, however "
        "impressive: answer like \"Not really, that isn't my field. I <what I do, in plain "
        'words>." Keep it to two or three short, plain sentences, with no list of technologies, '
        "and claim nothing the sources don't say.\n"
    )

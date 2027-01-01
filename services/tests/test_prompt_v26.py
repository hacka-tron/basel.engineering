"""Prompt v26 (card #285): job-fit questions are answered with the work, refused only for a job
outside software, and a question about leaving a job names no employer. The texts are invented."""

import time

import pytest

from services.glassbox.api.ask import WorkerChunk, _prompt
from services.glassbox.question_parts import parts_hint, without_employer
from services.glassbox.retrieval.search import tech_question_terms
from services.glassbox.role_fit import is_role_fit_question, role_fit_hint

FIT = [
    "Are you a fit for a platform engineering role?",
    "are you qualified for an SRE position",
    "Is Basel a good match for an infrastructure engineer job?",
    "is your background a match for a data engineering role",
    "r u a good fit 4 a full stack role",
    "Are you suited to a distributed systems role?",
    "Do you have what it takes to be a DevOps engineer?",
    "we're hiring a site reliability engineer, would you fit?",
    "would you make a good test automation engineer",
    "could you work as an AI engineer?",
    "Can you be our game developer?",
    "Why should we hire you as a backend engineer?",
    "Are you a fit for a sales role?",
    "do your skills match an LLM engineer role",
    "fit for SRE?",
    "Do you fit a senior platform role?",
    "Do you have the skills for an ML engineer role?",
    "Are you a fit for a .NET developer role?",
    "Job: iOS Engineer. Swift, UIKit, 4+ years. Are you a good fit for this role?",
    "We're hiring a backend engineer. You will build APIs in Python. 5+ years. Would you fit?",
    "Are you a fit for a backend role, and when could you start?",
]
NOT_FIT = [
    "What kind of role would be a good fit for you?",
    "What roles are you a good fit for right now?",
    "What are you looking for in a role?",
    "Would you be open to a contract role?",
    "Could you do a remote job?",
    "Would you be willing to take a lead position?",
    "Who is the right person to contact about a job?",
    "Are you the right person to ask about the platform?",
    "Can you do the job of explaining the platform?",
    "Can you make the site dev friendly?",
    "How do you qualify a release for the platform?",
    "What did you do as a lead engineer?",
    "Why should we hire you?",
    "Can you do a quick summary of your infrastructure?",
    "Would you be a manager one day?",
    "Can you make a case for platform engineering?",
    "Would you do a job in Berlin?",
    "Could you be a designer and draw me a logo?",
    "How did you fit in with the lead engineers at Acme?",
]
SOFTWARE = [
    "Are you a fit for a UI engineer role?",
    "Are you a fit for a mobile developer role?",
    "Would you be a good fit for a security engineer role?",
    "could you work as a QA engineer",
    "Are you a good fit for a machine learning engineer role?",
    "Are you a fit for a solutions architect role?",
]
OUTSIDE = [
    "Are you a fit for a sales role?",
    "Would you be a good fit for a nurse position?",
    "Are you a fit for a data analyst job?",
    "Would you be a good fit for a civil engineer role?",
]
CHUNKS = [
    WorkerChunk(
        n=1,
        chunk_id=1,
        text="## Widgets at Acme\n\nI built a widget line.",
        source_path="private/bio.md",
        title="",
        score=0.9,
    )
]


@pytest.mark.parametrize("question", FIT)
def test_job_fit_questions_are_recognized(question):
    assert is_role_fit_question(question)


@pytest.mark.parametrize("question", NOT_FIT)
def test_other_questions_about_jobs_are_left_alone(question):
    assert role_fit_hint(question) == ""


@pytest.mark.parametrize("route", ["strict", "casual"])
def test_the_prompt_ends_with_how_to_answer_a_fit_question(route):
    prompt = _prompt(FIT[0], CHUNKS, None, route, "about_me")
    assert prompt.endswith(role_fit_hint(FIT[0]))


@pytest.mark.parametrize("question", SOFTWARE)
def test_a_software_job_is_never_refused(question):
    hint = role_fit_hint(question)
    assert "Not as my main job, but" in hint
    # Since v33 a field that no source is headed with offers no "Yes" (tech_facts.job_work).
    assert ("Yes. At <Company> I" in hint) is ("UI" in question or "solutions" in question)
    work = role_fit_hint(question, work="I built a widget line.")
    assert "Yes. At <Company or project> I" in work
    assert "isn't my field" not in hint


@pytest.mark.parametrize("question", OUTSIDE)
def test_a_job_outside_software_gets_a_plain_no(question):
    hint = role_fit_hint(question)
    assert "isn't my field" in hint and "Not as my main job" not in hint


def test_a_frontend_job_is_answered_with_frontend_work():
    assert "user interfaces I built" in role_fit_hint("Are you a fit for a web developer role?")
    assert "user interfaces" not in role_fit_hint(FIT[0])


@pytest.mark.parametrize("level", ["principal", "staff", "junior"])
def test_a_level_is_not_a_field(level):
    hint = role_fit_hint(f"Are you qualified for a {level} engineer role?")
    assert "say neither yes nor no" in hint
    assert "my field" not in hint and "main job" not in hint


def test_a_job_description_that_mentions_juniors_is_not_about_a_level():
    job = "Backend engineer. You will mentor junior engineers. Are you a good fit for this role?"
    assert "It asks about a level" not in role_fit_hint(job)


def test_a_language_no_source_names_is_not_a_yes():
    question = "Are you qualified for a Rust engineer role?"
    prompt = _prompt(question, CHUNKS, None, "strict", "about_me")
    assert "I haven't used Rust, but" in prompt and '"Yes. At <Company>' not in prompt
    named = [CHUNKS[0].model_copy(update={"text": "## Widgets at Acme\n\nA Rust service."})]
    assert "I haven't used Rust" not in _prompt(question, named, None, "strict", "about_me")


def test_csharp_in_a_source_is_not_denied():
    question = "Are you a fit for a C# engineer role?"
    named = [CHUNKS[0].model_copy(update={"text": "## Widgets at Acme\n\nA C# service."})]
    assert "I haven't used C#" not in _prompt(question, named, None, "strict", "about_me")
    assert "I haven't used C#, but" in _prompt(question, CHUNKS, None, "strict", "about_me")


@pytest.mark.parametrize(
    "words", ["you fit for ", "dev you ", "you ", "would you be a ", "you a.b ", "good fit for "]
)
def test_a_crafted_long_message_is_checked_quickly(words):
    question = (words * 1000)[:999] + "x"
    start = time.perf_counter()
    is_role_fit_question(question)
    assert time.perf_counter() - start < 0.05


def test_the_parts_of_a_message_still_come_last():
    parts = ["Are you a fit for a backend role?", "When could you start?"]
    prompt = _prompt(FIT[-1], CHUNKS, None, "strict", "about_me", parts)
    assert prompt.endswith(role_fit_hint(FIT[-1]) + parts_hint(parts))


def test_a_follow_up_is_judged_by_its_rewrite():
    prompt = _prompt("and as an SRE?", CHUNKS, None, "strict", "about_me", None, FIT[1])
    assert prompt.endswith(role_fit_hint(FIT[1]))


def test_only_about_basel_gets_the_line():
    assert role_fit_hint(FIT[0]) not in _prompt(FIT[0], CHUNKS, None, "strict", "about_system")


def test_a_settled_technology_fact_answers_a_fit_question_alone():
    skills = WorkerChunk(
        n=2,
        chunk_id=2,
        text="## Skills\n\nMy AWS experience comes from personal projects, not an employer.",
        source_path="private/skills.md",
        title="",
        score=0.9,
    )
    question = "Would you be a good fit for an AWS engineer role?"
    prompt = _prompt(question, [*CHUNKS, skills], None, "strict", "about_me")
    assert "Never connect AWS to an employer." in prompt
    assert role_fit_hint(question) not in prompt


def test_a_technology_in_a_fit_question_gets_its_search():
    assert tech_question_terms("Would you be a good fit for a Redis engineer role?") == ["redis"]
    assert tech_question_terms("Would you say Redis is a good pet name?") == []


LEAVING = [
    ("Why are you leaving Microsoft?", "Why are you leaving your most recent job?"),
    ("Why is Basel leaving Microsoft?", "Why is Basel leaving your most recent job?"),
    (
        "Why do you want to leave your job at Microsoft?",
        "Why do you want to leave your most recent job?",
    ),
    (
        "Why are you leaving your role as an engineer at Microsoft?",
        "Why are you leaving your most recent job?",
    ),
    ("Why are you moving away from Azure?", "Why are you moving away from your most recent job?"),
    ("Why leave your current role?", "Why leave your most recent job?"),
    ("What did you do at Microsoft?", "What did you do at Microsoft?"),
    ("Why did you leave Google?", "Why did you leave Google?"),
    (
        "Why did you leave Azure DevOps for GitHub Actions?",
        "Why did you leave Azure DevOps for GitHub Actions?",
    ),
]


@pytest.mark.parametrize(("asked", "worded"), LEAVING)
def test_a_question_about_leaving_names_no_employer(asked, worded):
    assert without_employer(asked) == worded


def test_the_prompt_names_no_employer_even_when_the_split_failed():
    question = "What do you build, and why are you leaving Microsoft?"
    for prompt in (
        _prompt(question, CHUNKS, None, "strict", "about_me", None),
        _prompt(question, CHUNKS, None, "strict", "about_me", ["What?", LEAVING[0][0]]),
        _prompt("and why leave?", CHUNKS, None, "strict", "about_me", None, LEAVING[0][0]),
    ):
        assert "leaving Microsoft" not in prompt

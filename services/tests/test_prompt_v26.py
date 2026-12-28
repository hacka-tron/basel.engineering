"""Prompt v26 (card #285): job-fit questions are answered with the work, and a listed part
about leaving a job names no employer. The texts are invented."""

import pytest

from services.glassbox.api.ask import WorkerChunk, _prompt
from services.glassbox.question_parts import parse_parts, parts_hint
from services.glassbox.retrieval.search import lexical_terms, tech_question_terms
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
    # Both honest shapes are shown: the work, and a plain no.
    assert "At <Company> I" in role_fit_hint(FIT[0]) and "Not really" in role_fit_hint(FIT[0])


def test_the_parts_of_a_message_still_come_last():
    parts = ["Are you a fit for a backend role?", "When could you start?"]
    prompt = _prompt(FIT[-1], CHUNKS, None, "strict", "about_me", parts)
    assert prompt.endswith(role_fit_hint(FIT[-1]) + parts_hint(parts))


def test_a_follow_up_is_judged_by_its_rewrite():
    prompt = _prompt("and as an SRE?", CHUNKS, None, "strict", "about_me", None, FIT[1])
    assert prompt.endswith(role_fit_hint(FIT[1]))


def test_a_fit_question_gets_no_bracketed_technology_lists():
    text = "## Role\n\nI own ingestion (Kafka, Redis, Kusto) and a 3-node cluster (since 2024)."
    chunks = [CHUNKS[0].model_copy(update={"text": text})]
    fit = _prompt(FIT[0], chunks, None, "strict", "about_me")
    assert "I own ingestion and a 3-node cluster (since 2024)." in fit
    assert "(Kafka, Redis, Kusto)" in _prompt("What's your job?", chunks, corpus="about_me")
    assert chunks[0].text == text  # the browser and the answer checks see the source as it is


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


def test_a_fit_question_searches_for_the_subject_of_the_job():
    assert lexical_terms("Are you a good fit for a security engineer role?") == ["security"]
    assert lexical_terms("Are you a fit for a sales role?") == ["sales"]
    # Any other question keeps its words.
    assert lexical_terms("What was your role as an engineer?") == ["role", "engineer"]


def test_a_technology_in_a_fit_question_gets_its_search():
    assert tech_question_terms("Would you be a good fit for a Redis engineer role?") == ["redis"]
    assert tech_question_terms("Would you say Redis is a good pet name?") == []


@pytest.mark.parametrize(
    ("raw", "part"),
    [
        ("Why are you leaving Microsoft?", "Why are you leaving your current job?"),
        ("Why is Basel leaving Microsoft?", "Why is Basel leaving your current job?"),
        (
            "Why do you want to leave your job at Microsoft?",
            "Why do you want to leave your current job?",
        ),
        ("What did you do at Microsoft?", "What did you do at Microsoft?"),
        ("Why did you leave Google?", "Why did you leave Google?"),
    ],
)
def test_a_part_about_leaving_names_no_employer(raw, part):
    assert parse_parts(f"What did you build?\n{raw}") == ["What did you build?", part]

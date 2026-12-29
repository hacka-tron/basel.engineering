"""The owner's voice (card #241): approved answers to the questions visitors ask most.

Synthetic answers only: the approved ones are About Basel text (private repository).
"""

import pytest
import yaml

from services.glassbox import fewshot
from services.glassbox.answer_gate import check_answer
from services.glassbox.api import ask
from services.glassbox.api.ask import CASUAL_ROUTE, WorkerChunk, _prompt
from services.glassbox.role_status import timeless

CHUNKS = [
    WorkerChunk(
        n=1,
        chunk_id=1,
        text="## Work\nI built widgets.",
        source_path="private/x.md",
        title="",
        score=1,
    )
]
ANSWERS = {item_id: f"My own words on {item_id}." for item_id in fewshot.VOICE_EXAMPLES}


@pytest.fixture(autouse=True)
def approved(tmp_path, monkeypatch):
    path = tmp_path / "approved-answers.yaml"
    items = [
        {"id": item_id, "category": "Technology", "question": f"Q {item_id}?", "answer": answer}
        for item_id, answer in ANSWERS.items()
    ]
    items.append(
        {"id": "rec-impact-1", "category": "Impact", "question": "Impact?", "answer": "I."}
    )
    path.write_text(yaml.safe_dump({"items": items}))
    monkeypatch.setenv(fewshot.APPROVED_EXAMPLES_ENV, str(path))
    fewshot.get_examples.cache_clear()
    yield
    fewshot.get_examples.cache_clear()


SAME = {
    "rec-tell-me-about-yourself": [
        "Tell me about yourself",
        "Hi, can you tell me a bit about yourself?",
        "introduce yourself",
    ],
    "rec-whats-your-current-role": [
        "What's your current role?",
        "what do u do",
        "Where do you work now?",
        "What is Basel's current job title?",
        "Tell me about your last job",
    ],
    "rec-is-that-your-job-today": [
        "Do you still work at Microsoft?",
        "Do you work at Microsoft?",
        "Are you currently at Microsoft?",
        "Are you currently employed?",
    ],
    "rec-why-should-we-hire-you": ["Why should we hire you?", "so why should I hire you"],
    "rec-do-you-have-experience-with-ai": [
        "Do you have experience with AI?",
        "Any AI experience?",
        "Have you used AI at work?",
    ],
    "rec-do-you-know-java-and-spring-boot": ["Do you know Java and Spring Boot?"],
    "rec-have-you-used-aws-in-production": [
        "Have you used AWS in production?",
        "Do you have AWS experience?",
        "AWS?",
    ],
    "rec-what-are-your-salary-expectations": [
        "What are your salary expectations?",
        "How much do you want to make?",
    ],
}


@pytest.mark.parametrize(
    ("item_id", "question"), [(i, question) for i, asked in SAME.items() for question in asked]
)
def test_the_approved_answer_is_read_last_for_its_question(item_id, question):
    prompt = _prompt(question, CHUNKS, corpus="about_me")
    assert prompt.endswith(f"and nothing else: {ANSWERS[item_id]}\n")
    # A follow-up is judged by its rewrite.
    follow_up = _prompt("and that?", CHUNKS, corpus="about_me", standalone=question)
    assert follow_up.endswith(f"{ANSWERS[item_id]}\n")


@pytest.mark.parametrize(
    "question",
    [
        "What did you do at Google?",
        "What was your job at Google?",
        "Why did you leave Microsoft?",
        "Why should we hire you as a frontend developer?",
        "Do you have Azure and AWS experience?",
        "Which AI tools do you use?",
        "Have you used Spring Boot?",
        "Tell me about yourself and your hobbies",
        "Tell me about your projects",
        "How does this website work?",
        "what are you working on",
    ],
)
def test_other_questions_are_answered_from_the_sources(question):
    assert "my answer to this very question" not in _prompt(question, CHUNKS, corpus="about_me")


@pytest.mark.parametrize(
    "question", ["how does this website work?", "How does it work?", "Ask me how this site works."]
)
def test_the_site_answer_belongs_to_the_system_topic(question):
    own = ANSWERS["cas-how-does-this-website-work"]
    assert _prompt(question, CHUNKS, corpus="about_system").endswith(f"{own}\n")
    assert own not in _prompt(question, CHUNKS, corpus="about_me")
    assert own not in _prompt("How does the cache work?", CHUNKS, corpus="about_system")


def test_a_second_question_in_the_message_is_answered_too():
    parts = ["Tell me about yourself", "What is your favorite food?"]
    prompt = _prompt("Tell me about yourself", CHUNKS, corpus="about_me", parts=parts)
    assert "my answer to this very question" not in prompt


def test_the_casual_prompt_gives_the_approved_answer_too():
    prompt = _prompt("Tell me about yourself", CHUNKS, route=CASUAL_ROUTE, corpus="about_me")
    assert prompt.endswith(f"{ANSWERS['rec-tell-me-about-yourself']}\n")


def test_without_the_private_file_nothing_changes(monkeypatch, tmp_path):
    monkeypatch.setenv(fewshot.APPROVED_EXAMPLES_ENV, str(tmp_path / "absent.yaml"))
    fewshot.get_examples.cache_clear()
    prompt = _prompt("Tell me about yourself", CHUNKS, corpus="about_me")
    assert "my answer to this very question" not in prompt


def test_a_draft_is_never_used():
    items = [{"id": i, "question": "Q", "answer": "A", "draft": True} for i in ANSWERS]
    assert fewshot.select_examples({"items": items}).voice == {}


def test_a_long_message_is_matched_quickly():
    assert not fewshot.get_examples().own_answer("have you used " * 70, "about_me")
    assert ask._PROMPT_VERSION == "v27"


@pytest.mark.parametrize(
    ("question", "item_id"),
    [
        ("What kind of engineer are you?", "rec-tell-me-about-yourself"),
        ("What are your strengths?", "rec-why-should-we-hire-you"),
        ("Have you worked with machine learning models?", "rec-do-you-have-experience-with-ai"),
        ("What's your hourly rate?", "rec-what-are-your-salary-expectations"),
        ("Have you used GCP in production?", None),
        ("What was your tech stack at Microsoft?", None),
        ("Do you know Java?", None),
    ],
)
def test_a_voice_example_joins_only_questions_close_to_it(question, item_id):
    prompt = _prompt(question, CHUNKS, corpus="about_me")
    assert [i for i, answer in ANSWERS.items() if answer in prompt] == (
        [item_id] if item_id else []
    )


# --- the latest job stays true over time ------------------------------------------------


@pytest.mark.parametrize(
    ("sentence", "sent"),
    [
        (
            "I'm currently an engineer at Microsoft, building widgets.",
            "Most recently I've been an engineer at Microsoft, building widgets.",
        ),
        ("Yes, I still work at Microsoft.", "Most recently I've worked at Microsoft."),
        ("And I work at Microsoft.", "And most recently I've worked at Microsoft."),
        ("I've been there since May 2001.", "I started there in May 2001."),
        (
            "I've been an engineer at Microsoft since 2001.",
            "I started as an engineer at Microsoft in 2001.",
        ),
        ("At Microsoft, I build and run widgets.", "At Microsoft, I built and ran widgets."),
        ("My stack at Microsoft includes widgets.", "My stack at Microsoft included widgets."),
        ("I like my current job.", "I like my most recent job."),
    ],
)
def test_the_latest_job_is_never_given_as_todays(sentence, sent):
    assert timeless(sentence) == sent
    assert check_answer("Where do you work?", CHUNKS, "about_me", sentence) == sent


@pytest.mark.parametrize(
    "sentence",
    [
        "I'm an engineer with 6+ years at Google and Microsoft.",
        "I'm an engineer who worked at Microsoft.",
        "At Microsoft, I built widgets.",
        "At Microsoft, I used to build widgets.",
        "Most recently I've been an engineer at Microsoft.",
        "I work remotely.",
        "I'm open to startups as well as big companies.",
        "I've been to many places.",
    ],
)
def test_other_sentences_stay_as_written(sentence):
    assert timeless(sentence) == sentence

"""Prompt v27 (card #240): short, plain answers by default, detail when asked.
The texts are invented."""

import time

import pytest

from services.glassbox.answer_shape import DEEP, HOW, LIST, PLAIN, TECH, answer_shape, shape_hint
from services.glassbox.api.ask import CASUAL_ROUTE, STRICT_ROUTE, WorkerChunk, _prompt
from services.glassbox.question_parts import parts_hint
from services.glassbox.role_fit import role_fit_hint


def _chunk(text: str) -> WorkerChunk:
    return WorkerChunk(
        n=1, chunk_id=1, text=text, source_path="private/acme.md", title="Acme", score=0.8
    )


CHUNKS = [_chunk("## Widgets at Acme\n\nI built a widget service.")]


@pytest.mark.parametrize(
    ("question", "corpus", "shape"),
    [
        ("What's your current role?", "about_me", PLAIN),
        ("Tell me about Widgetry.", "about_me", PLAIN),
        ("What have you built with distributed systems?", "about_me", PLAIN),
        ("How did you get into software engineering?", "about_me", PLAIN),
        ("How do I contact you?", "about_me", PLAIN),
        ("What skill are you proudest of?", "about_me", PLAIN),
        ("Is the database managed by Terraform?", "about_system", PLAIN),
        ("Why k3s instead of EKS?", "about_system", PLAIN),
        ("Have you used Redis?", "about_me", TECH),
        ("Kubernetes in production?", "about_me", TECH),
        ("Which programming languages do you use?", "about_me", LIST),
        ("What technologies did you use at Acme?", "about_me", LIST),
        ("What tech stack is this?", "about_system", LIST),
        ("List your cloud tools", "about_me", LIST),
        ("How does the caching work?", "about_system", HOW),
        ("What happens when I press stress test?", "about_system", HOW),
        ("What does _SOME_SIGNAL do?", "about_system", HOW),
        ("How does the caching work, in detail?", "about_system", DEEP),
        ("Go deeper on the rate limiting", "about_me", DEEP),
        ("Walk me through a deploy step by step", "about_system", DEEP),
    ],
)
def test_the_question_decides_the_shape(question, corpus, shape):
    assert answer_shape(question, corpus) == shape


def test_a_follow_up_keeps_its_wish_for_detail_and_its_subject():
    assert answer_shape("go deeper", "about_system", "How does the cache work?") == DEEP
    assert answer_shape("and that one?", "about_system", "How does the cache work?") == HOW


def test_the_strict_prompt_ends_with_the_shape_and_no_other_length_rule():
    question = "What's your current role?"
    prompt = _prompt(question, CHUNKS, None, STRICT_ROUTE, "about_me")
    hint = shape_hint(question, "about_me", CHUNKS)
    assert prompt.endswith(hint)
    assert "one or two short sentences" in hint and "at most two" in hint
    assert "sentences unless the question asks" not in prompt
    assert "must still be in the answer" not in prompt


def test_a_job_fit_question_keeps_its_own_shape():
    question = "Are you a fit for a platform engineering role?"
    prompt = _prompt(question, CHUNKS, None, STRICT_ROUTE, "about_me")
    assert prompt.endswith(role_fit_hint(question))
    assert shape_hint(question, "about_me", CHUNKS) not in prompt


def test_the_parts_of_a_message_come_after_the_shape():
    parts = ["What do you do?", "Where did you study?"]
    question = "What do you do and where did you study?"
    prompt = _prompt(question, CHUNKS, None, STRICT_ROUTE, "about_me", parts)
    assert prompt.endswith(shape_hint(question, "about_me", CHUNKS) + parts_hint(parts))


def test_a_casual_answer_keeps_to_the_point_of_a_story():
    prompt = _prompt("How did it start?", CHUNKS, None, CASUAL_ROUTE, "about_me")
    assert "recruiter on a quick call" not in prompt
    assert prompt.endswith("give the point of a longer story, not the story.\n")


def test_a_favorite_that_no_source_names_is_not_invented():
    question = "What's your favorite database?"
    assert "No source names a favorite database" in shape_hint(question, "about_me", CHUNKS)
    strongest = shape_hint("What's your strongest language?", "about_me", CHUNKS)
    assert "No source names a strongest language" in strongest
    named = [_chunk("## Favorite databases\n\nI like the small ones.")]
    assert "No source names" not in shape_hint(question, "about_me", named)
    assert "No source names" not in shape_hint("Have you used Redis?", "about_me", CHUNKS)


@pytest.mark.parametrize("words", ["which a b ", "what kind of ", "how ", "favorite ab ", "deep "])
def test_a_crafted_long_message_is_checked_quickly(words):
    question = (words * 1000)[:999] + "x"
    start = time.perf_counter()
    shape_hint(question, "about_system", CHUNKS)
    assert time.perf_counter() - start < 0.05

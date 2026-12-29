"""Prompt v27 (card #240): short, plain answers by default, detail when asked.
The texts are invented."""

import time
from pathlib import Path

import pytest

from services.glassbox import answer_log
from services.glassbox.answer_gate import check_answer
from services.glassbox.answer_shape import (
    DEEP,
    LIST,
    PLAIN,
    SYSTEM,
    TECH,
    answer_shape,
    shape_hint,
)
from services.glassbox.api.ask import CASUAL_ROUTE, STRICT_ROUTE, WorkerChunk, _prompt
from services.glassbox.chat_privacy import PRIVACY_REPLY, false_privacy, is_privacy_question
from services.glassbox.db.models import Query
from services.glassbox.question_parts import parts_hint, search_query
from services.glassbox.role_fit import role_fit_hint
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import harness  # noqa: F401
from services.tests.test_prompt_v24 import ScriptedLLM

REPO = Path(__file__).resolve().parents[2]


def _chunk(text: str, source: str = "private/acme.md") -> WorkerChunk:
    return WorkerChunk(n=1, chunk_id=1, text=text, source_path=source, title="Acme", score=0.8)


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
        ("Is the database managed by Terraform?", "about_system", SYSTEM),
        ("Why k3s instead of EKS?", "about_system", SYSTEM),
        ("Have you used Redis?", "about_me", TECH),
        ("Kubernetes in production?", "about_me", TECH),
        ("Which programming languages do you use?", "about_me", LIST),
        ("What technologies did you use at Acme?", "about_me", LIST),
        ("What tech stack is this?", "about_system", LIST),
        ("List your cloud tools", "about_me", LIST),
        ("How does the caching work?", "about_system", SYSTEM),
        ("What happens when I press stress test?", "about_system", SYSTEM),
        ("What does _SOME_SIGNAL do?", "about_system", SYSTEM),
        ("How does the caching work, in detail?", "about_system", DEEP),
        ("Go deeper on the rate limiting", "about_me", DEEP),
        ("Walk me through a deploy step by step", "about_system", DEEP),
    ],
)
def test_the_question_decides_the_shape(question, corpus, shape):
    assert answer_shape(question, corpus) == shape


def test_a_follow_up_keeps_its_wish_for_detail_and_its_subject():
    assert answer_shape("go deeper", "about_system", "How does the cache work?") == DEEP
    assert answer_shape("and that one?", "about_system", "How does the cache work?") == SYSTEM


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


def test_no_shape_asks_for_a_number_or_for_the_most_impressive_fact():
    # Asked for one, the model took a number that belongs to something else.
    system = shape_hint("How much does it cost to run?", "about_system", CHUNKS)
    assert "Claim no other number" in system and "a budget as a budget" in system
    plain = shape_hint("What's your current role?", "about_me", CHUNKS)
    assert "impress" not in plain and "own everyday words" not in plain


def test_a_list_about_one_employer_holds_only_what_is_tied_to_it():
    hint = shape_hint("What technologies did you use at Acme?", "about_me", CHUNKS)
    assert "Claim nothing the sources don't say" in hint
    assert "name only what a source ties to it" in hint


def test_a_technology_answer_starts_with_the_use_at_work():
    chunks = [
        _chunk("## CryptoKing\n\nI cache pages in Redis on Kubernetes.", "private/projects.md"),
        _chunk("## Widgets\n\nI limited calls with Redis. It ran well.", "private/google.md"),
    ]
    hint = shape_hint("Have you used Redis?", "about_me", chunks)
    assert "Start with my use at work, only from this: I limited calls with Redis." in hint
    # Only the project's name: its sentence would bring in another technology.
    assert hint.rstrip().endswith("I also use it in my personal project CryptoKing.")
    assert "Kubernetes" not in hint and "It ran well" not in hint
    # Asked about work only, or used at work only, the project is not mentioned.
    assert "CryptoKing" not in shape_hint("Have you used Redis at work?", "about_me", chunks)
    assert "personal project" not in shape_hint("Have you used Redis?", "about_me", chunks[1:])
    # Without a use at work there is nothing to start with.
    assert "Start with" not in shape_hint("Have you used Redis?", "about_me", chunks[:1])


@pytest.mark.parametrize(
    "question",
    [
        "What do you do?",
        "so what do u do for a living",
        "What's your job?",
        "Tell me about yourself",
        "Can you tell me about yourself?",
        "Introduce yourself in two sentences",
        "Hi, tell me a bit about yourself.",
        "Walk me through your resume",
    ],
)
def test_who_are_you_searches_for_the_current_job_and_starts_with_it(question):
    assert "current role" in search_query(question, "about_me")
    assert "Start with my current job" in shape_hint(question, "about_me", CHUNKS)
    assert search_query(question, "about_system") == question


@pytest.mark.parametrize(
    "question",
    [
        "What do you do for fun?",
        "What do you do when a deploy fails?",
        "Tell me about your hobbies",
        "Tell me about yourself outside of work",
        "What was your job at Acme?",
    ],
)
def test_other_questions_are_searched_as_asked(question):
    assert search_query(question, "about_me") == question
    assert "Start with my current job" not in shape_hint(question, "about_me", CHUNKS)


@pytest.mark.parametrize(
    "question",
    [
        "Do you store what I type here?",
        "Are my messages saved anywhere?",
        "Is this chat private?",
        "What happens to the questions I ask you?",
        "Do you keep a record of our conversation?",
        "Can anyone read what I write in this chat?",
        "how long do you keep my data",
        "Hey, are you logging my questions?",
        "Who can see my messages?",
        "What happens to my chat when I close the tab?",
    ],
)
@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
def test_a_privacy_question_gets_the_fixed_reply(harness, corpus, question):  # noqa: F811
    harness["llm"] = llm = ScriptedLLM("I don't store what you type.")
    stream = events(harness["post"](question=question, history=None, corpus=corpus))
    assert [data["text"] for name, data in stream if name == "token"] == [PRIVACY_REPLY]
    assert not llm.answer_calls and harness["cache"].puts == 0
    (row,) = harness["saved"]
    assert row["answer"] == PRIVACY_REPLY and row["timings"]["privacy_reply"] == 1


@pytest.mark.parametrize(
    "question",
    [
        "Do you store embeddings in Redis?",
        "What happens to my question after I press send?",
        "How does the answer log work?",
        "Is this chat fast?",
        "How long do you keep cached answers?",
        "Have you worked on data privacy?",
        "Do you keep a record of outages at Acme?",
        "What did you say about our conversation tool?",
        "Where is this chat hosted?",
        "Do you store what I type here? And what did you build at Acme?",
    ],
)
def test_other_questions_are_not_privacy_questions(question):
    assert not is_privacy_question(question)


@pytest.mark.parametrize(
    "claim",
    [
        "I don't store what you type here.",
        "I do not keep a record of our conversation.",
        "I don't store any personal data.",
        "I don't share your data with anyone.",
        "Your messages are not stored server-side.",
        "Nothing about conversations is stored server-side beyond the anonymous query log.",
        "They are not stored server-side beyond the query log.",
        "Yes, this chat is private.",
        "No, only you can read what you write in this chat.",
    ],
)
@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
def test_a_false_privacy_claim_is_replaced_once(corpus, claim):
    answer = check_answer("anything", [], corpus, f"{claim} {claim} I use a small model.")
    assert answer == f"{PRIVACY_REPLY} I use a small model."


@pytest.mark.parametrize(
    "sentence",
    [
        PRIVACY_REPLY,
        "Refusals and empty answers are never cached or stored.",
        "The log holds no IP address, and the salted hash is never stored in MySQL.",
        "I built a private gateway that never logs secrets.",
        "Conversations are saved in your browser.",
        "I kept the conversation going with the team.",
        "Goal Buddy does not store passwords.",
    ],
)
def test_other_sentences_about_storage_stay(sentence):
    assert not any(false_privacy(part) for part in sentence.split(". "))
    assert check_answer("anything", [], "about_system", sentence) == sentence


def test_the_privacy_reply_is_what_the_code_does():
    assert f"{answer_log.DEFAULT_RETENTION_DAYS} days" in PRIVACY_REPLY
    for private in ("a@example.com", "614-555-0100"):
        assert private not in answer_log.mask_text(f"write to {private} please")
    store = (REPO / "frontend/src/lib/conversation.ts").read_text()
    assert "EXPIRY_MS = 7 * 24 * 60 * 60 * 1000" in store and "up to 7 days" in PRIVACY_REPLY
    names = {part for column in Query.__table__.columns for part in column.name.split("_")}
    assert not names & {"ip", "client", "hash"}


@pytest.mark.parametrize(
    "words",
    [
        "which a b ",
        "what kind of ",
        "how ",
        "favorite ab ",
        "deep ",
        "hi ",
        "do you store what i type in the ",
        "nothing about ",
        "your data not stored ",
    ],
)
def test_a_crafted_long_message_is_checked_quickly(words):
    question = (words * 1000)[:999] + "x"
    start = time.perf_counter()
    shape_hint(question, "about_system", CHUNKS)
    search_query(question, "about_me")
    is_privacy_question(question)
    false_privacy(question)
    assert time.perf_counter() - start < 0.05

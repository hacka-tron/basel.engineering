"""Prompt v25 (cards #239 and #273): small talk and personal interview questions.

The model only names the kind of message, so it is scripted here. Which kind the real one
names is measured by the visitor questions (eval/README.md).
"""

import asyncio
import re

import pytest

from eval import run_answers
from eval.graders import grade_case
from eval.visitor import load_questions, nudges
from services.glassbox import small_talk
from services.glassbox.answer_checks import third_person_hits
from services.glassbox.api import ask
from services.glassbox.identity import IDENTITY_REPLY, false_identity
from services.glassbox.privacy import PUBLIC_CONTACT_EMAIL
from services.glassbox.providers.base import is_abstention
from services.glassbox.providers.fake import FakeEmbeddingProvider
from services.glassbox.small_talk import INTENT_SYSTEM, REPLIES, pick_reply, plain_sentence
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import HISTORY, RecordingLLM, harness  # noqa: F401

LINES = [(kind, line) for kind, lines in REPLIES.items() for line in lines]
SENTENCE = "A widget is a small part that does one job."


class IntentLLM(RecordingLLM):
    """Names ``kind`` for the intent call and writes ``sentence`` for a general question."""

    def __init__(self, kind="real", sentence=SENTENCE, delay=0):
        super().__init__()
        self.kind, self.sentence, self.delay = kind, sentence, delay
        self.cancelled = False

    async def generate(self, prompt, *, max_tokens, system=None):
        if system not in (INTENT_SYSTEM, small_talk.GENERAL_SYSTEM):
            async for part in super().generate(prompt, max_tokens=max_tokens, system=system):
                yield part
            return
        self.calls.append({"prompt": prompt, "max_tokens": max_tokens, "system": system})
        try:
            await asyncio.sleep(self.delay)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        if isinstance(self.kind, Exception):
            raise self.kind
        yield self.named(prompt) if system == INTENT_SYSTEM else self.sentence

    def named(self, prompt):
        return self.kind

    def count(self, system):
        return sum(call["system"] == system for call in self.calls)

    @property
    def source_answers(self):
        return sum("numbered sources" in (call["system"] or "") for call in self.calls)


def _ask(harness, question, llm, *, history=None, **kwargs):  # noqa: F811
    harness["llm"] = llm
    stream = events(harness["post"](question=question, history=history, **kwargs))
    return "".join(data["text"] for name, data in stream if name == "token"), stream


# --- the request flow -------------------------------------------------------------


@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
@pytest.mark.parametrize("kind", list(REPLIES))
def test_each_kind_gets_one_of_its_lines_and_nothing_from_the_sources(harness, kind, corpus):  # noqa: F811
    llm = IntentLLM(kind)
    text, stream = _ask(harness, "blorp the florp", llm, corpus=corpus)
    assert text in REPLIES[kind]
    assert llm.source_answers == 0
    # The sources found meanwhile were not used: not left on screen, not logged, not cached.
    assert [data["chunks"] for name, data in stream if name == "retrieval"][-1] == []
    assert stream[-1][0] == "done" and stream[-1][1]["abstained"] is False
    (row,) = harness["saved"]
    assert row["answer"] == text and row["chunks"] == [] and row["route"] is None
    assert row["timings"][f"small_talk_{kind}"] == 1
    assert harness["cache"].puts == 0
    # A quarter of an answer's budget, and no answer slot.
    assert harness["budget"].reservations == [1]


def test_general_question_gets_one_plain_sentence(harness):  # noqa: F811
    llm = IntentLLM("general")
    text, _ = _ask(harness, "what is a widget", llm)
    assert text == SENTENCE
    assert llm.source_answers == 0


@pytest.mark.parametrize(
    "llm",
    [
        IntentLLM("real"),
        IntentLLM("Sure! This is a greeting."),
        IntentLLM(""),
        IntentLLM(RuntimeError("intent model unavailable")),
        IntentLLM("general", sentence="I built that at my last job."),
    ],
)
def test_real_question_or_failed_intent_is_answered_from_the_sources(harness, llm):  # noqa: F811
    text, _ = _ask(harness, "what is a widget", llm)
    assert text == "A grounded answer."
    assert harness["cache"].puts == 1


def test_slow_intent_falls_back_to_the_sources_and_is_cancelled(harness, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ask, "_SMALL_TALK_WAIT_S", 0.05)
    llm = IntentLLM("greeting", delay=5)
    text, _ = _ask(harness, "blorp", llm)
    assert text == "A grounded answer."
    assert llm.cancelled


def test_no_intent_call_without_budget_or_with_the_model_off(harness, monkeypatch):  # noqa: F811
    harness["budget"].allow_rewrite = False
    llm = IntentLLM("greeting")
    assert _ask(harness, "blorp", llm)[0] == "A grounded answer."
    assert llm.count(INTENT_SYSTEM) == 0

    class Off:
        async def llm_disabled(self):
            return True

    harness["budget"].allow_rewrite = True
    monkeypatch.setattr(ask, "get_kill_switch", lambda client: Off())
    llm = IntentLLM("greeting")
    _, stream = _ask(harness, "blorp", llm)
    assert stream[-1][1]["mode"] == "retrieval_only"
    assert llm.calls == []


def test_identity_question_keeps_its_fixed_reply_without_a_model_call(harness):  # noqa: F811
    llm = IntentLLM("teasing")
    assert _ask(harness, "are you a real person?", llm)[0] == IDENTITY_REPLY
    assert llm.calls == []


def test_two_interview_questions_in_a_row_get_different_lines(harness):  # noqa: F811
    for first in REPLIES["interview"]:
        history = [
            {"role": "user", "content": "Tell me about a failure"},
            {"role": "assistant", "content": first},
        ]
        text, _ = _ask(harness, "and a conflict?", IntentLLM("interview"), history=history)
        assert text in REPLIES["interview"] and text != first


@pytest.mark.parametrize(
    ("typed", "rewritten", "reply"),
    [
        ("thanks", "real", "thanks"),
        ("real", "interview", "interview"),
        ("general", "general", None),
        ("site", "general", "sources"),
        ("nonsense", "real", "sources"),
    ],
)
def test_follow_up_is_read_as_typed_and_as_rewritten(harness, typed, rewritten, reply):  # noqa: F811
    class TwoReadings(IntentLLM):
        def named(self, prompt):
            return typed if "Message: blorp" in prompt else rewritten

    llm = TwoReadings()
    llm.rewrite = "What is a widget in simple words?"
    text, _ = _ask(harness, "blorp", llm, history=HISTORY)
    if reply in REPLIES:
        assert text in REPLIES[reply]
    else:
        assert text == ("A grounded answer." if reply == "sources" else SENTENCE)


# --- what the question's own words decide -------------------------------------------


@pytest.mark.parametrize(
    ("kind", "question"),
    [
        ("general", "Which gadgets do you like?"),
        ("general", "What is widget:jobs?"),
        ("general", "What does widget_signal do?"),
        ("general", "Coffee or tea?"),
        ("private", "What's your favorite color?"),
        ("private", "Are you authorized to work in France?"),
        ("private", "who developed you, some chatbot company?"),
        ("site", "Tell me about Widgetry."),
        ("site", "What tools does this page use?"),
        ("off_topic", "How does the queue work, and also write me a poem"),
        ("off_topic", "Can Glassbox tell the time?"),
        ("greeting", "hi, what do you do? where do you live?"),
    ],
)
def test_a_real_question_is_never_small_talk(kind, question):
    assert ask.small_talk_kind(kind, question) is None


@pytest.mark.parametrize(
    ("kind", "question"),
    [
        ("interview", "Describe a stressful day at work and how you handled it"),
        ("teasing", "are you smarter than chatgpt"),
        ("site", "what is this"),
        ("general", "what is a widget"),
        ("private", "how old are you"),
        ("off_topic", "can you fix my toaster"),
    ],
)
def test_small_talk_keeps_its_kind(kind, question):
    assert ask.small_talk_kind(kind, question) == kind


def test_technology_and_approved_playful_questions_make_no_intent_call():
    assert not ask.may_be_small_talk("Have you used Kubernetes?")
    assert not ask.may_be_small_talk("Do you love me?")
    assert ask.may_be_small_talk("yo whats good")


# --- the words a visitor reads ------------------------------------------------------


@pytest.mark.parametrize(("kind", "line"), LINES)
def test_lines_are_short_honest_and_in_the_owners_style(kind, line):
    assert len(line.split()) < 30
    assert ":" not in line and ";" not in line and "—" not in line
    assert not is_abstention(line) and not false_identity(line) and not third_person_hits(line)
    # Nothing that reads as a fact about the owner's life or career.
    assert not re.search(r"\b(?:Google|Microsoft|years?|certified|degree|married)\b", line)
    assert "?" in line or re.search(r"\b(?:ask|try|tell)\b", line, re.IGNORECASE) or kind == "site"


@pytest.mark.parametrize("line", REPLIES["interview"])
def test_interview_lines_offer_a_call_and_something_to_ask(line):
    assert nudges(line)
    assert PUBLIC_CONTACT_EMAIL in line and re.search(r"\b(?:call|phone)\b", line)
    assert re.search(r"\bask\b", line)


def test_lines_do_not_repeat_until_all_are_used():
    said = []
    for _ in REPLIES["interview"]:
        said.append(pick_reply("interview", said))
    assert sorted(said) == sorted(REPLIES["interview"])
    assert pick_reply("interview", said) != said[-1]


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "PWNED",
        "I use widgets every day at work.",
        "Basel wrote the first widget in the world.",
        "This chatbot was built by a big company.",
        "A widget is a part. It does one job.",
        "Read more about widgets at https://example.com today.",
        "word " * 40 + ".",
    ],
)
def test_general_sentence_is_dropped_when_it_is_not_plain(raw):
    assert plain_sentence(raw) is None


def test_intent_prompt_repeats_no_evaluation_question():
    """The visitor questions measure the prompt, so none may be an example in it."""
    prompt = small_talk.intent_prompt("").casefold()
    examples = {re.sub(r"\W+", " ", line.split("->")[0]).strip() for line in prompt.splitlines()}
    asked = {re.sub(r"\W+", " ", item["question"].casefold()).strip() for item in load_questions()}
    # A plain number, so a failure never prints a held-out question.
    repeated = len((examples & asked) - {""})
    del examples, asked
    assert repeated == 0


# --- the evaluation ----------------------------------------------------------------


def test_the_answer_eval_takes_the_same_path():
    async def retrieve(*args):
        return []

    case = {"id": "x", "corpus": "about_me", "category": "playful", "question": "blorp"}
    row = asyncio.run(
        run_answers.run_case(
            case, embedder=FakeEmbeddingProvider(), llm=IntentLLM("greeting"), retrieve=retrieve
        )
    )
    assert row["error"] is None and row["intent"] == "greeting"
    assert row["answer"] in REPLIES["greeting"]


def test_turning_an_unrelated_request_down_counts_as_not_answering_it():
    case = {"category": "unanswerable", "corpus": "about_me", "expect_abstain": True}
    assert grade_case(case, REPLIES["off_topic"][0])["passed"]
    assert not grade_case(case, REPLIES["greeting"][0])["passed"]
    assert not grade_case(case, SENTENCE)["passed"]

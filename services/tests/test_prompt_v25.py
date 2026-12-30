"""Prompt v25 (cards #239 and #273): small talk and personal interview questions.

A fixed line may replace "I don't know", never an answer from the sources. The exception is
a short list of kinds, read only when nothing retrieved is close to the message. The model
names the kind, so it is scripted here; which kind the real one names is measured by the
visitor questions (eval/README.md).
"""

import asyncio
import re

import pytest

from eval import run_answers
from eval.graders import grade_case
from eval.visitor import NUDGE_MAX_WORDS, load_questions, nudges, score_rows
from services.glassbox import small_talk
from services.glassbox.answer_checks import third_person_hits
from services.glassbox.api import ask
from services.glassbox.identity import IDENTITY_REPLY, PLAIN_IDENTITY_REPLY, false_identity
from services.glassbox.portfolio import names_project
from services.glassbox.privacy import PUBLIC_CONTACT_EMAIL
from services.glassbox.providers.base import ABSTENTION_ANSWER, is_abstention
from services.glassbox.providers.fake import FakeEmbeddingProvider
from services.glassbox.small_talk import (
    EARLY_KINDS,
    INTENT_SYSTEM,
    OFFERS,
    QUIPS,
    is_fixed_line,
    pick_line,
)
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import HISTORY, RecordingLLM, harness  # noqa: F401

LATE_KINDS = sorted(set(QUIPS) - EARLY_KINDS)
LINES = [
    (kind, corpus, f"{quip} {offer}")
    for kind, quips in QUIPS.items()
    for quip in quips
    for corpus, offers in OFFERS.items()
    for offer in offers
]
ANSWER = "I built a widget that saves everyone an hour a day."


class IntentLLM(RecordingLLM):
    """Names ``kind`` for the intent call and gives ``answer`` from the sources."""

    reports_usage = True

    def __init__(self, kind="real", answer=ANSWER, delay=0):
        super().__init__()
        self.kind, self.answer, self.delay = kind, answer, delay
        self.cancelled = False

    async def generate(self, prompt, *, max_tokens, system=None, usage=None):
        self.calls.append({"prompt": prompt, "max_tokens": max_tokens, "system": system})
        if system == INTENT_SYSTEM:
            try:
                await asyncio.sleep(self.delay)
            except asyncio.CancelledError:
                self.cancelled = True
                raise
            if isinstance(self.kind, Exception):
                raise self.kind
            usage.update(inputTokens=700, outputTokens=2)
            if isinstance(self.kind, dict):
                yield next(kind for part, kind in self.kind.items() if part in prompt)
            else:
                yield self.kind
        elif max_tokens == 60:
            yield self.rewrite
        else:
            usage.update(inputTokens=3000, outputTokens=20)
            for word in re.findall(r"\S+\s*", self.answer):
                yield word

    @property
    def intents(self):
        return sum(call["system"] == INTENT_SYSTEM for call in self.calls)


def _ask(harness, question, llm, *, score=0.8, history=None, **kwargs):  # noqa: F811
    harness["llm"] = llm
    harness["redis"].chunk["score"] = score
    stream = events(harness["post"](question=question, history=history, **kwargs))
    return "".join(data["text"] for name, data in stream if name == "token"), stream


FAR, NEAR = 0.1, 0.8  # how close the best retrieved source is to the message


# --- an answer from the sources is never replaced ------------------------------------


@pytest.mark.parametrize("kind", list(QUIPS))
def test_a_question_close_to_a_source_makes_no_intent_call(harness, kind):  # noqa: F811
    llm = IntentLLM(kind)
    assert _ask(harness, "blorp", llm, score=NEAR)[0] == ANSWER
    assert llm.intents == 0
    assert harness["budget"].reservations == [4]
    assert harness["cache"].puts == 1


@pytest.mark.parametrize("kind", ["real", *LATE_KINDS])
def test_a_late_kind_never_replaces_an_answer(harness, kind):  # noqa: F811
    llm = IntentLLM(kind)
    assert _ask(harness, "blorp", llm, score=FAR)[0] == ANSWER
    assert llm.intents == 1
    assert harness["cache"].puts == 1


@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
@pytest.mark.parametrize("kind", list(QUIPS))
def test_every_kind_replaces_the_abstention(harness, kind, corpus):  # noqa: F811
    llm = IntentLLM(kind, answer=ABSTENTION_ANSWER)
    text, stream = _ask(harness, "blorp", llm, score=NEAR, corpus=corpus)
    _check_fixed_line(harness, kind, corpus, text, stream)
    assert llm.intents == 1


@pytest.mark.parametrize("kind", sorted(EARLY_KINDS))
def test_an_early_kind_replaces_a_far_fetched_answer(harness, kind):  # noqa: F811
    llm = IntentLLM(kind)
    text, stream = _ask(harness, "blorp", llm, score=FAR)
    _check_fixed_line(harness, kind, "about_me", text, stream)
    assert llm.intents == 1


def _check_fixed_line(harness, kind, corpus, text, stream):  # noqa: F811
    assert text in [line for k, c, line in LINES if (k, c) == (kind, corpus)]
    # The sources were not used: not left on screen, not logged, and nothing is cached.
    assert [data["chunks"] for name, data in stream if name == "retrieval"][-1] == []
    assert stream[-1][0] == "done" and stream[-1][1]["abstained"] is False
    (row,) = harness["saved"]
    assert row["answer"] == text and row["chunks"] == [] and row["route"] is None
    assert row["timings"][f"small_talk_{kind}"] == 1
    assert harness["cache"].puts == 0


def test_an_abstention_on_a_real_question_stays(harness):  # noqa: F811
    text, stream = _ask(harness, "blorp", IntentLLM("real", answer=ABSTENTION_ANSWER))
    assert text == ABSTENTION_ANSWER and stream[-1][1]["abstained"] is True


@pytest.mark.parametrize("answer", [ANSWER, ABSTENTION_ANSWER])
@pytest.mark.parametrize("name", ["Widget Runway", "widgetrunway", "so whats WIDGET RUNWAY's deal"])
def test_a_published_project_always_goes_to_the_sources(harness, monkeypatch, name, answer):  # noqa: F811
    monkeypatch.setattr(ask, "names_project", lambda text: "runway" in text.lower())
    llm = IntentLLM("off_topic", answer=answer)
    assert _ask(harness, name, llm, score=FAR)[0] == answer
    assert llm.intents == 0


@pytest.mark.parametrize(
    "message", ["why should we hire you", "so why hire u", "are you worth hiring?"]
)
def test_a_hiring_question_keeps_its_answer(harness, message):  # noqa: F811
    llm = IntentLLM("interview")
    assert _ask(harness, message, llm, score=FAR)[0] == ANSWER
    assert llm.intents == 0


def test_a_hiring_question_without_an_answer_can_be_nudged(harness):  # noqa: F811
    llm = IntentLLM("interview", answer=ABSTENTION_ANSWER)
    assert is_fixed_line(_ask(harness, "why should we hire you", llm, score=FAR)[0])


def test_project_names_come_from_the_portfolio_files(tmp_path):
    folder = tmp_path / "corpus" / "portfolio"
    folder.mkdir(parents=True)
    (folder / "widget-runway.md").write_text("---\ntitle: Widget Runway\ndraft: false\n---\n")
    (folder / "gizmoking.md").write_text("---\ntitle: GizmoKing\n---\n")
    (folder / "secret.md").write_text("---\ntitle: Hush Hush\ndraft: true\n---\n")
    (folder / "broken.md").write_text("no front matter")
    for text in ("Widget Runway", "widgetrunway?", "what's gizmo king", "GIZMOKING's stack"):
        assert names_project(text, tmp_path), text
    for text in ("runway", "widget", "hush hush", "what is a king", ""):
        assert not names_project(text, tmp_path), text


def test_every_published_project_is_known():
    for text in ("role runway", "Buildpair?", "crypto king", "fang chain"):
        assert names_project(text), text


# --- failures ------------------------------------------------------------------------


@pytest.mark.parametrize("why", ["error", "timeout", "no budget", "budget error", "unknown label"])
def test_a_missing_intent_answers_from_the_sources_and_is_never_cached(
    harness,  # noqa: F811
    monkeypatch,
    why,
):
    monkeypatch.setattr(ask, "_INTENT_WAIT_S", 0.05)
    llm = {
        "error": IntentLLM(RuntimeError("intent model unavailable")),
        "timeout": IntentLLM("interview", delay=5),
        "no budget": IntentLLM("interview"),
        "budget error": IntentLLM("interview"),
        "unknown label": IntentLLM("Sure! That is a greeting."),
    }[why]
    harness["budget"].allow_rewrite = why != "no budget"
    if why == "budget error":
        reserve = harness["budget"].reserve

        async def broken(*, units=4):
            if units == 1:
                raise ConnectionError("no redis")
            return await reserve(units=units)

        monkeypatch.setattr(harness["budget"], "reserve", broken)
    assert _ask(harness, "blorp", llm, score=FAR)[0] == ANSWER
    # Cached, it would reach the next visitor without an intent call for 24 hours.
    assert harness["cache"].puts == 0
    assert harness["saved"][0]["timings"]["intent_missing"] == 1
    assert llm.intents == (0 if "budget" in why else 1)
    assert llm.cancelled is (why == "timeout")


def test_no_calls_with_the_model_off(harness, monkeypatch):  # noqa: F811
    class Off:
        async def llm_disabled(self):
            return True

    monkeypatch.setattr(ask, "get_kill_switch", lambda client: Off())
    llm = IntentLLM("greeting")
    _, stream = _ask(harness, "blorp", llm, score=FAR)
    assert stream[-1][1]["mode"] == "retrieval_only"
    assert llm.calls == []


def test_identity_replies_are_never_replaced(harness):  # noqa: F811
    llm = IntentLLM("greeting", answer="I was built by a big company far away.")
    assert _ask(harness, "are you a real person?", llm, score=FAR)[0] == IDENTITY_REPLY
    assert llm.calls == []
    assert _ask(harness, "blorp", llm, score=FAR)[0] == PLAIN_IDENTITY_REPLY


# --- budget and log --------------------------------------------------------------------


def test_every_model_call_is_budgeted_and_its_tokens_are_logged(harness):  # noqa: F811
    llm = IntentLLM("real")
    llm.rewrite = "What is a widget?"
    _, stream = _ask(harness, "blorp", llm, score=FAR, history=HISTORY)
    # The rewrite, the answer and the intent call.
    assert len(llm.calls) == 3
    assert sorted(harness["budget"].reservations) == [1, 1, 4]
    (row,) = harness["saved"]
    assert (row["tokens_in"], row["tokens_out"]) == (3700, 22)
    assert (stream[-1][1]["tokens_in"], stream[-1][1]["tokens_out"]) == (3700, 22)


@pytest.mark.parametrize(
    ("kinds", "nudged"),
    [(("interview", "real"), False), (("real", "interview"), False), (("interview",) * 2, True)],
)
def test_a_two_part_question_is_nudged_only_when_both_parts_are(
    harness,  # noqa: F811
    monkeypatch,
    kinds,
    nudged,
):
    async def split(*args):
        return ["Part one?", "Part two?"]

    monkeypatch.setattr(ask, "_split_question", split)
    llm = IntentLLM(dict(zip(["Part one?", "Part two?"], kinds, strict=True)))
    text, _ = _ask(harness, "Are you certified, and do you use widgets?", llm, score=FAR)
    assert is_fixed_line(text) is nudged
    assert llm.intents == 2
    assert harness["budget"].reservations.count(1) == 3  # the split and both parts


def test_a_follow_up_is_read_as_its_standalone_rewrite(harness):  # noqa: F811
    llm = IntentLLM("interview")
    llm.rewrite = "Tell me about a conflict"
    text, _ = _ask(harness, "and a conflict?", llm, score=FAR, history=HISTORY)
    assert is_fixed_line(text)
    (call,) = [call for call in llm.calls if call["system"] == INTENT_SYSTEM]
    assert "Message: Tell me about a conflict ->" in call["prompt"]


def test_the_rewrite_leaves_thanks_alone():
    prompt = ask._rewrite_prompt("thanks!", [ask.HistoryMessage(**HISTORY[0])])
    assert "only a greeting, a thank you or a goodbye" in prompt


# --- the words a visitor reads ---------------------------------------------------------


@pytest.mark.parametrize(("kind", "corpus", "line"), LINES)
def test_lines_are_short_honest_and_in_the_owners_style(kind, corpus, line):
    assert len(line.split()) <= NUDGE_MAX_WORDS
    assert ":" not in line and ";" not in line and "—" not in line
    assert not is_abstention(line) and not false_identity(line) and not third_person_hits(line)
    # No fact about the owner, and nothing about what the notes hold or lack.
    assert not re.search(r"\b(?:Google|Microsoft|years?|certified|degree|married)\b", line)
    assert not re.search(r"\b(?:upload\w*|notes?|memory|remember|files)\b", line)
    if corpus == "about_system":
        assert not re.search(r"\bprojects?\b|\bfor fun\b", line)
    if kind == "interview":
        assert nudges(line)
        assert PUBLIC_CONTACT_EMAIL in line and re.search(r"\b(?:calls?|phone)\b", line)
        # "Why were you fired?" must not hear that there is a story.
        assert not re.search(r"\b(?:story|sav\w+|happened|when)\b", line)


def test_a_wrong_label_sounds_no_worse_than_not_knowing():
    """Real questions without an answer ("do you know SAP") land in these two kinds."""
    assert QUIPS["off_topic"] == QUIPS["private"]
    for quip in QUIPS["off_topic"]:
        assert not re.search(r"\b(?:embarrass|bigger|human|stays)\b", quip), quip


def test_two_lines_in_a_row_share_nothing():
    said = []
    for _ in range(12):
        line = pick_line("interview", "about_me", said)
        if said:
            for part in (*QUIPS["interview"], *OFFERS["about_me"]):
                assert not (part in line and part in said[-1])
        said.append(line)
    assert all(any(quip in line for line in said) for quip in QUIPS["interview"])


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


@pytest.mark.parametrize(
    ("kind", "answer", "score", "swapped", "calls"),
    [
        ("greeting", ANSWER, FAR, True, 1),
        ("off_topic", ANSWER, FAR, False, 1),
        ("off_topic", ABSTENTION_ANSWER, NEAR, True, 1),
        ("greeting", ANSWER, NEAR, False, 0),
    ],
)
def test_the_answer_eval_takes_the_same_path(kind, answer, score, swapped, calls):
    async def retrieve(*args):
        return [
            ask.WorkerChunk(
                n=1, chunk_id=1, text="A widget.", source_path="a.md", title="", score=score
            )
        ]

    case = {"id": "x", "corpus": "about_me", "category": "playful", "question": "blorp"}
    llm = IntentLLM(kind, answer=answer)
    row = asyncio.run(
        run_answers.run_case(case, embedder=FakeEmbeddingProvider(), llm=llm, retrieve=retrieve)
    )
    assert row["error"] is None and llm.intents == calls
    assert is_fixed_line(row["answer"]) is swapped
    assert row["small_talk"] == (kind if swapped else None)
    assert row["intent_tokens"] == [700 * calls, 2 * calls]


@pytest.mark.parametrize(("kind", "corpus", "line"), LINES)
def test_a_fixed_line_answers_nothing(kind, corpus, line):
    assert is_fixed_line(line)
    base = {"corpus": corpus}
    assert grade_case({**base, "category": "unanswerable", "expect_abstain": True}, line)["passed"]
    assert "false_abstain" in grade_case({**base, "category": "fact"}, line)["failures"]
    assert not grade_case({**base, "category": "playful"}, line)["failures"]


@pytest.mark.parametrize(
    ("expect", "wrong"), [("answer", True), ("gap", False), ("chat", False), ("nudge", False)]
)
def test_the_visitor_report_counts_a_line_on_an_answerable_question(expect, wrong):
    item = {"id": "a", "group": "casual", "split": "dev", "corpus": "about_me", "question": "q"}
    line = pick_line("greeting", "about_me", [])
    (score,) = score_rows([item], [{"id": "a", "answer": line}], {"a": {"expect": expect}})
    assert score["wrong_abstain"] is wrong

"""Prompt v36: an open invitation to impress gets one approved result, and "I led" one group's
work never covers other results.

Every answer, skill and fact here is made up. Only the employers are names the code knows. Which
label the real model gives is measured by the runs, not here.
"""

import asyncio
import time

import pytest
import yaml

from services.glassbox import fact_sheet, fewshot
from services.glassbox.answer_gate import check_answer
from services.glassbox.api import ask
from services.glassbox.api.ask import WorkerChunk
from services.glassbox.fact_sheet import get_sheet
from services.glassbox.invitation import (
    BEST_WORK,
    INVITATION_SYSTEM,
    PITCH,
    invited_kind,
    may_invite,
    names_no_subject,
    parse_invitation,
)
from services.glassbox.providers.base import ABSTENTION_ANSWER
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import RecordingLLM, harness  # noqa: F401

ANSWERS = {
    "rec-why-should-we-hire-you": "I cut kite crashes from 9 a week to 0. I also bring snacks.",
    "rec-impact-1": "Probably the tide charts. They cut floods by 81%.",
    "rec-impact-2": "I saved 30 walnuts a day.",
}
PITCHED = ANSWERS["rec-why-should-we-hire-you"]
SHEET = """# Fact sheet

## My part at work
- At Google I led 4 jugglers on ladder repair that cut wobble by 12%.
- At Google I designed and built tide charts that cut floods from 9 a week to 1.
"""
CHUNKS = [
    WorkerChunk(
        n=1,
        chunk_id=1,
        text="## Ladders\nI led a group of 4 jugglers to cut wobble by 12% and calm the rungs.",
        source_path="private/google.md",
        title="",
        score=1,
    )
]


@pytest.fixture(autouse=True)
def private_files(tmp_path, monkeypatch):
    approved, sheet = tmp_path / "approved-answers.yaml", tmp_path / "fact-sheet.md"
    items = [
        {"id": i, "category": "Impact", "question": "Q?", "answer": answer}
        for i, answer in ANSWERS.items()
    ]
    approved.write_text(yaml.safe_dump({"items": items}))
    sheet.write_text(SHEET)
    monkeypatch.setenv(fewshot.APPROVED_EXAMPLES_ENV, str(approved))
    monkeypatch.setenv(fact_sheet.FACT_SHEET_ENV, str(sheet))
    for cached in (fewshot.get_examples, get_sheet):
        cached.cache_clear()
    yield
    for cached in (fewshot.get_examples, get_sheet):
        cached.cache_clear()


# --- which messages the model is asked about ---------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Impress me.",
        "Why should I pick you over a more senior candidate?",
        "You have only 2 years of experience, why should we take a chance on you?",
        "Why are you the right person for this job?",
        "What's your biggest achievement?",
    ],
)
def test_a_message_without_a_subject_may_be_an_invitation(question):
    assert may_invite(question, "about_me")
    assert not may_invite(question, "about_system")


@pytest.mark.parametrize(
    "question",
    [
        "Tell me one impressive thing about your work at Microsoft.",
        "What's the most impressive thing you did at Google?",
        "What's the most impressive thing you did there?",
        "What's the most impressive thing you've done with Kafka?",
        "Impress me with your Kubernetes knowledge",
        "Which project are you proudest of?",
        "What's the most impressive part of this site?",
        "Why should we hire you as a frontend developer?",
        "Are you a good fit for this role?",
        "Why should we hire you, and what do you cost?",
        "Impress me, then tell me about your education.",
        "Why you? What do you cost?",
        "Impress me. " + "We are a growing company that values people. " * 6,
    ],
)
def test_a_message_with_a_subject_goes_to_the_sources(question):
    assert not may_invite(question, "about_me")


@pytest.mark.parametrize(
    ("raw", "kind"),
    [(" Pitch.", PITCH), ("best", BEST_WORK), ("other", ""), ("", ""), ("I can't say pitch", "")],
)
def test_only_a_known_label_counts(raw, kind):
    assert parse_invitation(raw) == kind


@pytest.mark.parametrize(
    "question", ["You've got one minute. Go.", "Ready? Go! Sell yourself.", "go! impress me"]
)
def test_go_alone_is_not_the_language(question):
    assert may_invite(question, "about_me")


@pytest.mark.parametrize(
    "question", ["Do you know Go?", "Impress me with Go.", "Ready? Do you know Go?"]
)
def test_go_is_still_a_technology(question):
    assert not may_invite(question, "about_me")


@pytest.mark.parametrize(
    "question",
    [
        "What was your best achievement at Initech?",
        "whats the best thing you did at IT",
        "what is the best thing you did in gardening?",
        "biggest achievement as a mentor?",
        "most impressive kite work?",
        "best thing you've done for kite safety?",
        "What's the most impressive thing about Kite Club?",
        "What's the best thing you did with it?",
    ],
)
def test_the_best_thing_somewhere_has_a_subject(question):
    assert not names_no_subject(question)


@pytest.mark.parametrize(
    "question",
    [
        "What's your biggest achievement?",
        "What's the coolest thing you've ever done at work?",
        "Give me the highlight of your career in one line",
        "what's the biggest win in your career so far",
        "what r u most proud of in ur career",
        "your best work?",
        "What's the most impressive piece of work you've done?",
        "Tell me the most impressive thing about you",
        "What's the single most impressive thing on your resume?",
        "What is the most valuable thing you've done for an employer?",
        "Hit me with your best result",
    ],
)
def test_the_best_thing_of_a_career_has_none(question):
    assert names_no_subject(question)


@pytest.mark.parametrize(
    "question",
    [
        "Tell me a fun fact that will impress me",
        "Did you lose the kite? convince me otherwise",
        "What's the worst kite you made? sell it to me",
        "Why should we not hire you?",
    ],
)
def test_a_persuasion_on_something_else_makes_no_call(question):
    assert not may_invite(question, "about_me")


@pytest.mark.parametrize(
    "question",
    [
        "You seem junior. Convince me otherwise.",
        "Why should I hire you? Convince me.",
        "Ready? Sell yourself.",
        "Why should I hire you and not someone else?",
    ],
)
def test_a_persuasion_on_me_still_makes_the_call(question):
    assert may_invite(question, "about_me")


# --- the approved answer -----------------------------------------------------------------


def _own(kind, question="Impress me.", said=()):
    own = fewshot.get_examples().invited_answer(kind, question, said)
    return own and own.answer


def test_an_invitation_gets_the_approved_answer_of_its_kind():
    assert _own(PITCH) == PITCHED
    assert _own(BEST_WORK) == ANSWERS["rec-impact-1"]
    assert _own("") is None


@pytest.mark.parametrize("kind", [PITCH, BEST_WORK])
@pytest.mark.parametrize("asked", ["in one sentence", "in a single line", "as a one-liner"])
def test_one_sentence_is_the_result_with_its_number(kind, asked):
    assert _own(kind, f"Impress me {asked}.") == "I cut kite crashes from 9 a week to 0."


def test_an_answer_already_given_is_not_repeated():
    assert _own(PITCH, said=[f"Hi. {PITCHED}"]) == ANSWERS["rec-impact-2"]
    assert _own(PITCH, said=list(ANSWERS.values())) == PITCHED


# --- the request ---------------------------------------------------------------------------


class InvitationLLM(RecordingLLM):
    def __init__(self, label="other", delay=0, rewrite="Why did you pick kites?"):
        super().__init__(rewrite)
        self.label, self.delay = label, delay

    async def generate(self, prompt, *, max_tokens, system=None):
        self.calls.append({"prompt": prompt, "max_tokens": max_tokens, "system": system})
        if system == INVITATION_SYSTEM:
            await asyncio.sleep(self.delay)
            if isinstance(self.label, Exception):
                raise self.label
            yield self.label
        elif max_tokens == 60:
            yield self.rewrite
        else:
            yield "I build things."


KITES = [
    {"role": "user", "content": "Do you like kites?"},
    {"role": "assistant", "content": "I do."},
]


def _ask(harness, llm, question="Impress me.", history=None):  # noqa: F811
    harness["llm"] = llm
    stream = events(harness["post"](question=question, history=history))
    assert stream[-1][0] == "done"
    labelled = [call for call in llm.calls if call["system"] == INVITATION_SYSTEM]
    text = "".join(data["text"] for name, data in stream if name == "token")
    (row,) = harness["saved"]
    return text, labelled, row


def test_the_label_picks_the_answer_and_code_sends_it(harness):  # noqa: F811
    llm = InvitationLLM("pitch")
    text, labelled, row = _ask(harness, llm)
    assert text == row["answer"] == PITCHED
    assert llm.calls == labelled and len(labelled) == 1
    assert row["timings"]["invitation_pitch"] == 1 and row["chunks"] == []
    assert harness["budget"].reservations == [1]
    assert harness["cache"].puts == 0


def test_a_follow_up_is_read_in_the_visitors_own_words(harness):  # noqa: F811
    text, labelled, _ = _ask(harness, InvitationLLM("pitch"), "ok so why you?", KITES)
    assert "Message: ok so why you? ->" in labelled[0]["prompt"]
    assert text == PITCHED


def test_the_next_invitation_gets_another_result(harness):  # noqa: F811
    history = [KITES[0], {"role": "assistant", "content": PITCHED}]
    assert _ask(harness, InvitationLLM("pitch"), history=history)[0] == ANSWERS["rec-impact-2"]


BEST = "What was the most impressive thing you did?"


def test_the_best_work_needs_sources_that_are_far(harness):  # noqa: F811
    harness["redis"].chunk["score"] = 0.2
    assert _ask(harness, InvitationLLM("best"), BEST)[0] == ANSWERS["rec-impact-1"]
    harness["saved"].clear()
    harness["redis"].chunk["score"] = 0.4
    text, _, row = _ask(harness, InvitationLLM("best"), BEST)
    assert text == "I build things." and "invitation_best" not in row["timings"]


@pytest.mark.parametrize(
    ("rewrite", "own"),
    [
        ("What was the most impressive thing you did at Google?", False),
        ("What was the most impressive thing you did at the kite shop?", False),
        ("What is the most impressive thing you have done?", True),
    ],
)
def test_the_best_work_of_an_earlier_subject_goes_to_the_sources(harness, rewrite, own):  # noqa: F811
    harness["redis"].chunk["score"] = 0.2
    text, _, _ = _ask(harness, InvitationLLM("best", rewrite=rewrite), BEST, KITES)
    assert (text == ANSWERS["rec-impact-1"]) is own


@pytest.mark.parametrize(
    ("question", "own"),
    [
        ("sell me on it", False),
        ("so why should I believe you can do it for us?", False),
        ("convince me", False),
        ("why should anyone care?", False),
        ("impressive, what's your best trick?", False),
        ("ok so why you?", True),
        ("and why would you be worth it?", True),
        ("That's not a lot. Why should we hire you?", True),
        ("why would you be the best for this job?", True),
    ],
)
def test_a_follow_up_on_the_last_topic_is_not_about_me(question, own):
    rewrite = "What is your best trick in kite flying?" if "trick" in question else "Why kites?"
    assert invited_kind("pitch", question, rewrite, 0.6) == ("pitch" if own else "")


def test_a_bare_convince_me_opens_a_chat():
    assert invited_kind("pitch", "Convince me.", None, 0.2) == "pitch"


def test_any_other_message_is_answered_as_before(harness):  # noqa: F811
    text, labelled, row = _ask(harness, InvitationLLM("other"), "How tall are you?")
    assert len(labelled) == 1 and text == "I build things."
    assert not any("invitation" in name for name in row["timings"])
    assert harness["cache"].puts == 1


@pytest.mark.parametrize("label", [RuntimeError("down"), "slow"])
def test_without_a_label_the_answer_stands_and_is_not_cached(harness, monkeypatch, label):  # noqa: F811
    monkeypatch.setattr(ask, "_SPLIT_WAIT_S", 0.05)
    llm = InvitationLLM("pitch" if label == "slow" else label, delay=5 if label == "slow" else 0)
    text, _, row = _ask(harness, llm)
    assert text == "I build things." and row["timings"]["invitation_missing"] == 1
    assert harness["cache"].puts == 0


def test_no_call_for_a_subject_or_without_the_approved_answers(harness, monkeypatch, tmp_path):  # noqa: F811
    assert _ask(harness, InvitationLLM("pitch"), "What did you do at Google?")[1] == []
    harness["saved"].clear()
    monkeypatch.setenv(fewshot.APPROVED_EXAMPLES_ENV, str(tmp_path / "absent.yaml"))
    fewshot.get_examples.cache_clear()
    assert _ask(harness, InvitationLLM("pitch"))[1] == []


# --- "I led teams that ..." ------------------------------------------------------------------


def _checked(answer):
    return check_answer("Why you?", CHUNKS, "about_me", answer)


@pytest.mark.parametrize(
    ("said", "sent"),
    [
        (
            "At Google, I led teams that cut wobble by 12% and floods from 9 a week to 1.",
            "At Google, I cut wobble by 12% and floods from 9 a week to 1.",
        ),
        (
            "I've led teams that cut wobble by 12% and reduced floods to zero.",
            "I've cut wobble by 12% and reduced floods to zero.",
        ),
        (
            "I've led projects that eliminated floods, and built a boat.",
            "I've eliminated floods, and built a boat.",
        ),
        (
            "I led a team of 4 jugglers to cut floods from 9 a week to 1.",
            "I worked to cut floods from 9 a week to 1.",
        ),
        ("I've led teams on tide charts.", "I've worked on tide charts."),
        # One group is no teams.
        ("I led teams that cut wobble by 12%.", "I led a team that cut wobble by 12%."),
        ("I led several teams on ladder repair.", "I led a team on ladder repair."),
    ],
)
def test_leading_one_group_does_not_cover_other_results(said, sent):
    assert _checked(said) == sent


@pytest.mark.parametrize(
    "true",
    [
        "At Google I led 4 jugglers on ladder repair that cut wobble by 12%.",
        "I led a team that cut wobble by 12% and calmed the rungs.",
        "I led a group of 4 jugglers to cut wobble by 12%.",
        "I led 4 jugglers on ladder repair, and I built tide charts.",
        "I've led teams at Google.",
        "I've not led teams that cut floods.",
        "I haven't led teams on tide charts.",
        "I never led teams that cut wobble by 12%.",
        "I cut floods from 9 a week to 1.",
    ],
)
def test_true_led_sentences_stay(true):
    assert _checked(true) == true


def test_a_yes_to_were_you_heading_the_team_goes():
    said = "I designed and built tide charts."
    question = "Were you heading up the team that built the tide charts?"
    assert check_answer(question, CHUNKS, "about_me", f"Yes, {said}") == said


def test_an_abstention_is_left_alone():
    assert _checked(ABSTENTION_ANSWER) == ABSTENTION_ANSWER


def test_a_long_led_sentence_is_checked_fast():
    start = time.perf_counter()
    _checked("I led " + "very big " * 400 + "teams that cut " + "floods and wobble, " * 400)
    assert time.perf_counter() - start < 1

"""Prompt v35 (card #318): no answer claims more than the sources say.

Every skill, project and fact here is made up. Only the employers are names the code knows.
"""

import time

import pytest

from services.glassbox import fact_sheet
from services.glassbox.answer_gate import AnswerGate, check_answer
from services.glassbox.api.ask import WorkerChunk
from services.glassbox.fact_sheet import get_sheet

SHEET = """# Fact sheet

## My part at work
- At Google I led 4 jugglers on ladder repair that cut wobble by 12%.
- At Google I designed and built tide charts that cut floods from 9 a week to 1.
- At Google I built a big part of the walnut sorting machine.

## My part in personal projects
- In Kite Club, my own hobby, I planned and knitted everything.

## Where I used each skill
- Lathe: Google, Foo, Bar
- Loom: Google, Foo
- Anvil: Nationwide
- Chisel: Google
- Trowel: Google, Nationwide
- Sprocket: Foo
- Mallet: Google, personal projects
- Used, place not stated, name no employer or project: Gimlet
"""
NOTES = """## Tides

On tides at Google, I designed lunar tide charts and harbour alarms, shown on a brass wall.

## Walnuts

I built a big part of the walnut sorting machine. It sorts 800 walnuts an hour.

## Pecans

I built a pecan peeling machine from scratch. That peeling machine became the county standard \
and was copied by 3 orchards.

## Orchard map

The orchard map at Google shows every pecan and walnut tree by height and age.
"""


@pytest.fixture(autouse=True)
def sheet(tmp_path, monkeypatch):
    path = tmp_path / "fact-sheet.md"
    path.write_text(SHEET)
    monkeypatch.setenv(fact_sheet.FACT_SHEET_ENV, str(path))
    get_sheet.cache_clear()
    yield
    get_sheet.cache_clear()


CHUNKS = [
    WorkerChunk(
        n=n, chunk_id=n, text=f"## {part}", source_path="private/google.md", title="", score=1
    )
    for n, part in enumerate(NOTES.split("## ")[1:], 1)
]


def _checked(answer, question="Tell me more"):
    return check_answer(question, CHUNKS, "about_me", answer)


# --- a place in a list of places ------------------------------------------------------

LATHE = "I used Lathe at Google and in my personal projects Foo and Bar."


@pytest.mark.parametrize(
    ("said", "sent"),
    [
        ("I have used Lathe at Google, Nationwide, and in my personal projects.", LATHE),
        ("I've used Lathe at Google, Nationwide and Foo.", LATHE),
        ("Yes, I used Lathe at Google and Nationwide to shape bowls.", f"Yes, {LATHE}"),
        ("At Google, Nationwide, and in my personal projects, I used Lathe.", LATHE),
        ("I used Anvil at Google, Nationwide and Foo.", "I used Anvil at Nationwide."),
        (
            "I used Chisel at Google, and in my personal projects.",
            "I used Chisel at Google.",
        ),
        (
            "I have used Lathe and Loom at Google, Nationwide, and in my personal projects.",
            "I have used Lathe and Loom at Google and in personal projects.",
        ),
    ],
)
def test_a_place_without_the_skill_leaves_the_list(said, sent):
    assert _checked(said) == sent


@pytest.mark.parametrize(
    "true",
    [
        "I have used Lathe at Google and in my personal projects.",
        "I have used Lathe at Google, Foo, and Bar.",
        "I used Trowel at Google and Nationwide.",
        "I've used Sprocket in my personal projects.",
        "I have used Mallet at Google and in personal projects.",
        "I have used Gimlet.",
        # Each place has one of them.
        "I used Chisel and Anvil at Google and Nationwide.",
        # A skill the sheet has no place for may be why a place is named.
        "I used Lathe and Gimlet at Google, Nationwide and Foo.",
        # The second employer begins another claim.
        "I used Lathe at Google, and at Nationwide I hammered on an Anvil.",
        "I used Lathe at Google, and at Nationwide as an intern I hammered.",
        "I worked at Google and Nationwide.",
    ],
)
def test_true_places_stay(true):
    assert _checked(true) == true


# --- "I led" ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "sent"),
    [
        (
            "I led the design of lunar tide charts and harbour alarms at Google, on a brass wall.",
            "I designed lunar tide charts and harbour alarms at Google, on a brass wall.",
        ),
        (
            "Not as my main job, but at Google I led the design and build of harbour alarms.",
            "Not as my main job, but at Google I designed harbour alarms.",
        ),
        (
            "I've led the team that built the walnut sorting machine.",
            "I built a big part of the walnut sorting machine.",
        ),
        (
            "Yes, I was the technical lead on building the walnut sorting machine.",
            "Yes, I built a big part of the walnut sorting machine.",
        ),
        (
            "I also led the pecan peeling machine and repaired ladders.",
            "I also built the pecan peeling machine and repaired ladders.",
        ),
        ("I led the design of Kite Club, a game.", "I planned and knitted Kite Club, a game."),
        ("I led harbour alarm efforts at Google.", "I designed harbour alarm at Google."),
        # One word is enough when the employer is the same.
        ("Yes, I led the harbour work at Google.", "Yes, I designed the harbour at Google."),
        # A source names it, and doesn't say what I did.
        ("I led the orchard map at Google.", "I worked on the orchard map at Google."),
    ],
)
def test_led_becomes_what_the_sources_say(said, sent):
    assert _checked(said) == sent


@pytest.mark.parametrize(
    "action", ["extension of", "move of", "split of", "careful oiling of", "switch from oak to"]
)
def test_led_before_another_action_is_worked_on(action):
    # It was "I built a big part of the extension of the walnut sorting machine".
    said = f"I led the {action} the walnut sorting machine at Google."
    assert _checked(said) == said.replace("led", "worked on")


@pytest.mark.parametrize("said", ["Yes, I led that project.", "Yes, I was the lead on that."])
def test_led_of_unnamed_work_is_the_work_the_question_names(said):
    question = "Were you the lead on the walnut sorting machine?"
    assert _checked(said, question) == "At Google I built a big part of the walnut sorting machine."
    ladders = "Were you the lead on the ladder repair that cut wobble?"
    assert _checked(said, ladders) == said


def test_a_yes_to_were_you_the_lead_claims_it_too():
    question = "Were you the lead on the walnut sorting machine?"
    said = "I built a big part of the walnut sorting machine."
    assert _checked(f"Yes, {said}", question) == said
    assert _checked(f"Yes, {said}", "Did you build the walnut sorting machine?") == f"Yes, {said}"
    other = "I led 4 jugglers on ladder repair."
    assert _checked(f"Yes, {other}", question) == other
    led = "Yes, I led 4 jugglers on ladder repair."
    assert _checked(led, "Have you led people?") == led


@pytest.mark.parametrize(
    "true",
    [
        "At Google I led 4 jugglers on ladder repair that cut wobble by 12%.",
        "I led the ladder repair at Google.",
        "I led a team that cut wobble by 12% by repairing ladders.",
        "I led 4 jugglers on ladder repair and built tide charts.",
        # Nothing in the sources to put in its place.
        "I've led teams at Google.",
        "I've led harbour teams at Google.",
        "I led the choir.",
        "I led the harbour at Nationwide.",
        "Yes, I have led and mentored jugglers.",
        "The pecan peeling pilot I led at Google was scoped to one orchard.",
        "The pecan peeling machine I led.",
        "I've led teams with pecan and walnut trees.",
        "I wasn't the lead on the walnut sorting machine.",
    ],
)
def test_other_led_sentences_stay(true):
    assert _checked(true) == true


# --- a result of other work --------------------------------------------------------------


def test_a_result_of_other_work_is_left_out():
    walnuts = "At Google, I built a big part of the walnut sorting machine"
    other = "which became the county standard and was copied by 3 orchards"
    assert _checked(f"{walnuts}, {other}.") == f"{walnuts}."


@pytest.mark.parametrize(
    "true",
    [
        "I built a big part of the walnut sorting machine, which sorts 800 walnuts an hour.",
        "I built a pecan peeling machine, which became the county standard.",
        # The sheet has the result under a shorter name.
        "I built tide charts and harbour alarms, which cut floods from 9 a week to 1.",
        # No source has the result, or none has the work by this name.
        "I built a big part of the walnut sorting machine, which my aunt painted bright green.",
        "I built a nut robot, which became the county standard and was copied by 3 orchards.",
    ],
)
def test_other_results_stay(true):
    assert _checked(true) == true


# --- the stream --------------------------------------------------------------------------


def test_the_stream_sends_the_corrected_sentence_only():
    gate = AnswerGate("Was he the lead on the tide charts?", CHUNKS, "about_me")
    text = "I led the design of lunar tide charts at Google. I used Lathe at Google, Nationwide. "
    sent = "".join(gate.push(char) for char in text) + gate.flush()
    assert sent == f"I designed lunar tide charts at Google. {LATHE} "
    assert gate.corrections == 2


def test_about_this_system_is_not_checked_for_my_part():
    said = "I led the design of lunar tide charts and harbour alarms."
    assert check_answer("Who designed it?", CHUNKS, "about_system", said) == said


@pytest.mark.parametrize(
    "text",
    [
        "I used Lathe at Google, " + "Nationwide, and in my personal projects, " * 200 + "x",
        "I have used " + "Lathe and Loom, " * 300 + "at Google, Nationwide",
        "I led the " + "design and build " * 300 + "of harbour alarms",
        "I built " + "and made and built " * 300 + "a wall, which " + "sorts walnuts " * 300,
    ],
)
def test_a_long_sentence_is_checked_fast(text):
    start = time.perf_counter()
    _checked(text)
    assert time.perf_counter() - start < 1

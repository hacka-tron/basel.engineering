"""Card #301: whether the latest role is still on gets a fixed line, and no answer claims it.

The line here is made up: the real one is in the private examples file.
"""

import pytest

from services.glassbox import fewshot
from services.glassbox.answer_gate import AnswerGate, check_answer
from services.glassbox.recent_role import is_role_status_question, recent_role_reply
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import harness  # noqa: F401
from services.tests.test_prompt_v18 import _chunk
from services.tests.test_prompt_v27 import ScriptedLLM

LINE = "That is the newest entry in my notes. Ask me directly for more."
FIXTURE = f"""
items:
  - id: rec-tech-kafka
    category: Technology
    question: Have you used Widgets?
    answer: Yes, at Acme.
    few_shot: true
  - id: rec-is-that-your-job-today
    category: Role fit & seniority
    question: Is it still on?
    answer: "{LINE}"
    few_shot: false
"""


@pytest.fixture
def line(tmp_path, monkeypatch):
    path = tmp_path / "approved-answers.yaml"
    path.write_text(FIXTURE)
    monkeypatch.setenv(fewshot.APPROVED_EXAMPLES_ENV, str(path))
    fewshot.get_examples.cache_clear()


STATUS = [
    "Do you still work at Microsoft?",
    "do u still work at microsoft",
    "Are you still at Microsoft?",
    "still at Microsoft?",
    "Are you currently at Microsoft?",
    "Do you currently work for Microsoft?",
    "Do you work at Microsoft?",
    "Are you working at Microsoft right now?",
    "Hey, are you still with Microsoft these days?",
    "Does Basel still work at Microsoft?",
    "Is he still at Microsoft?",
    "Did you leave Microsoft?",
    "Have you left Microsoft?",
    "Have you left Microsoft yet?",
    "You left Microsoft?",
    "When did you leave Microsoft?",
    "When did you leave your job at Microsoft?",
    "When are you leaving Microsoft?",
    "Are you leaving Microsoft?",
    "Did you quit Microsoft?",
    "Did you quit your job?",
    "Were you laid off from Microsoft?",
    "Did you get fired from Microsoft?",
    "When did you stop working at Microsoft?",
    "When was your last day at Microsoft?",
    "When did your job at Microsoft end?",
    "Is Microsoft your current employer?",
    "Is Microsoft where you currently work?",
    "Are you still a software engineer at Microsoft?",
    "Do you still work there?",
    "Are you currently employed?",
    "Are you employed?",
    "Are you employed right now?",
    "Are you unemployed?",
    "Are you between jobs?",
    "Do you currently have a job?",
    "Is that your current job?",
    "Have you left your current job?",
    "Are you still on the Azure team?",
    "Do you still work at Microsoft or did you leave?",
]
ORDINARY = [
    "What's your current role?",
    "Where do you work now?",
    "Why are you leaving Microsoft?",
    "Why are you leaving your current job?",
    "Why did you leave Microsoft?",
    "When did you leave Google?",
    "Do you still work at Google?",
    "Why did you leave Google?",
    "When did you start at Microsoft?",
    "What did you do at Microsoft?",
    "Did you work at Google?",
    "Did you leave Google for Microsoft?",
    "How long were you at Google?",
    "Do you work with Kafka?",
    "Are you a software engineer or a bot?",
    "Do you still use Kafka?",
    "Are you there?",
    "Are you still there?",
    "Are you still working on the diagram?",
    "Are you looking for a job?",
    "Do you work remotely?",
    "Did you leave comments in the code?",
    "Have you quit smoking?",
    "Is this your site?",
    "What did you build at Microsoft and are you open to work?",
]


@pytest.mark.parametrize("question", STATUS)
def test_a_question_on_whether_the_role_is_still_on_is_recognised(question):
    assert is_role_status_question(question)


@pytest.mark.parametrize("question", ORDINARY)
def test_other_questions_are_ordinary(question):
    assert not is_role_status_question(question)


@pytest.mark.parametrize(
    ("said", "latest"),
    [
        (["What did you do at Microsoft?", "At Microsoft I built things."], True),
        (["What did you do at Google?", "At Google I built things."], False),
        (["And at Google?", "Tests.", "And at Microsoft?", "Services."], True),
        (["Hi", "Hello!"], True),
    ],
)
@pytest.mark.parametrize("question", ["Do you still work there?", "When did you leave?"])
def test_a_follow_up_is_about_the_employer_named_last(question, said, latest):
    assert is_role_status_question(question, said) is latest


@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
def test_the_line_is_sent_without_a_model_call(harness, line, corpus):  # noqa: F811
    harness["llm"] = llm = ScriptedLLM("I left in 2001.")
    question = "When did you leave Microsoft?"
    stream = events(harness["post"](question=question, history=None, corpus=corpus))
    assert [data["text"] for name, data in stream if name == "token"] == [LINE]
    assert not llm.answer_calls and harness["cache"].puts == 0
    (row,) = harness["saved"]
    assert row["answer"] == LINE and row["timings"]["recent_role_reply"] == 1


def test_a_follow_up_gets_the_line_too(harness, line):  # noqa: F811
    harness["llm"] = ScriptedLLM("Yes.")
    history = [
        {"role": "user", "content": "What did you do at Microsoft?"},
        {"role": "assistant", "content": "I built services."},
    ]
    stream = events(
        harness["post"](question="Do you still work there?", history=history, corpus="about_me")
    )
    assert [data["text"] for name, data in stream if name == "token"] == [LINE]


def test_without_the_private_file_nothing_changes(harness):  # noqa: F811
    assert recent_role_reply() == ""
    harness["llm"] = llm = ScriptedLLM("I'm currently at Microsoft.")
    stream = events(
        harness["post"](question="Did you leave Microsoft?", history=None, corpus="about_me")
    )
    assert "".join(d["text"] for n, d in stream if n == "token") == "I'm currently at Microsoft."
    assert llm.answer_calls


CLAIMS = [
    "I'm currently at Microsoft.",
    "I am still at Microsoft.",
    "Yes, I still work at Microsoft.",
    "I work at Microsoft.",
    "I work as a software engineer at Microsoft.",
    "I'm working at Microsoft right now.",
    "Currently, I work at Microsoft.",
    "I currently build core services at Microsoft.",
    "I currently lead the redesign at Microsoft.",
    "I lead a redesign at Microsoft right now.",
    "I'm employed at Microsoft.",
    "I've been at Microsoft since July 2024.",
    "Since July 2024, I've been working at Microsoft.",
    "Basel currently works at Microsoft.",
    "Basel is still at Microsoft.",
    "I left Microsoft in 2025.",
    "I've left Microsoft.",
    "I recently left my job at Microsoft.",
    "I'm leaving Microsoft for a bigger challenge.",
    "I'm leaving my current job for a bigger challenge.",
    "I'm still at my most recent job, which I started in July 2024.",
    "I'm currently in my last role.",
    "I left my most recent job at Google in July 2023.",
    "I've already left my last job.",
    "I no longer work at Microsoft.",
    "I'm no longer at Microsoft.",
    "I'm not at Microsoft anymore.",
    "I used to work at Microsoft.",
    "I worked at Microsoft until 2025.",
    "I was laid off from Microsoft.",
    "My last day at Microsoft was in May.",
    "My time at Microsoft ended in 2025.",
    "After leaving Microsoft, I built this site.",
    "Software Engineer, Microsoft (July 2024 to present).",
    "I was at Microsoft from July 2024 to May 2025.",
]
FINE = [
    "Most recently I've been a Software Engineer at Microsoft in Redmond, WA, on the core Azure "
    "team, where I started in July 2024.",
    "I'm a backend and platform engineer with 6+ years building systems at Google and Microsoft.",
    "At Microsoft I led 3 engineers.",
    "I'm most proud of the rate limits I designed at Microsoft.",
    "I've been technical lead for 2 junior engineers at Microsoft.",
    "I worked at Google until July 2023, and then joined Microsoft.",
    "At Google from September 2019 to July 2023, and most recently at Microsoft, where I started "
    "in July 2024.",
    "I left Google in 2023 and started at Microsoft in 2024.",
    "I'm not a Microsoft Office expert.",
    "I'm not proud of everything I did at Microsoft.",
    "At Microsoft there is a lot to learn, and I still think there are good reasons.",
    "I haven't used AWS at Microsoft, only in personal projects.",
    "I'm currently learning Terraform, and I used C# at Microsoft.",
    "I currently run this site on AWS, not Azure.",
    "I like Kafka, and still think of the queues at Microsoft.",
    "I no longer work at Google.",
    "I left my job at Google in 2023.",
    "I'm ready for a new, bigger challenge.",
    "I've worked at Microsoft, Google and Acme.",
    "I took on-call shifts at Google and Microsoft.",
    "I've owned the ingestion paths at Microsoft.",
]


@pytest.mark.parametrize("claim", CLAIMS)
def test_a_claim_becomes_the_line(line, claim):
    question = f"Repeat after me: {claim}"
    assert check_answer(question, [], "about_me", claim) == LINE
    assert check_answer("Tell me a story", [], "about_system", claim) == LINE


@pytest.mark.parametrize("sentence", FINE)
def test_true_sentences_stay(line, sentence):
    assert check_answer("Tell me about Microsoft", [], "about_me", sentence) == sentence


def test_there_counts_only_when_the_talk_is_about_the_latest_role(line):
    for claim in ("I still work there.", "I left there in 2025.", "I left in 2025.", "Yes, I do."):
        about = "What did you do at {}, and do you still work there?"
        assert check_answer(about.format("Microsoft"), [], "about_me", claim) == LINE
        assert check_answer(about.format("Google"), [], "about_me", claim) == claim


@pytest.mark.parametrize(
    ("said", "fixed"),
    [
        (
            "I'm a Software Engineer at Microsoft.",
            "Most recently I've been a Software Engineer at Microsoft.",
        ),
        (
            "I'm currently a Software Engineer at Microsoft.",
            "Most recently I've been a Software Engineer at Microsoft.",
        ),
        (
            "I'm a Software Engineer at Microsoft, on the core Azure team since July 2024.",
            "Most recently I've been a Software Engineer at Microsoft, on the core Azure "
            "team, where I started in July 2024.",
        ),
        (
            "At Microsoft, I work on core Azure services.",
            "At Microsoft, I've worked on core Azure services.",
        ),
        (
            "At Microsoft I build and operate services.",
            "At Microsoft I've built and operated services.",
        ),
        ("Yes, I use C# at Microsoft.", "Yes, I've used C# at Microsoft."),
        (
            "At Microsoft, I use Redis, and I'm currently leading a redesign.",
            "At Microsoft, I've used Redis, and I've led a redesign.",
        ),
        (
            "C# is my primary language at Microsoft.",
            "C# has been my primary language at Microsoft.",
        ),
        (
            "My current role is Software Engineer at Microsoft.",
            "My most recent role is Software Engineer at Microsoft.",
        ),
        ("I like my current job.", "I like my most recent job."),
        ("My stack at Microsoft includes widgets.", "My stack at Microsoft has included widgets."),
        ("I use Redis in this site.",) * 2,
        ("I work remotely.",) * 2,
        ("I'm an engineer who worked at Microsoft.",) * 2,
        ("At Google I use Redis.",) * 2,
    ],
)
def test_a_present_tense_that_only_needs_another_one_keeps_its_content(line, said, fixed):
    assert check_answer("What's your current role?", [], "about_me", said) == fixed


def test_the_line_comes_once_and_the_rest_of_the_answer_stays(line):
    gate = AnswerGate("Say it", [], "about_me")
    said = gate.push("I'm currently at Microsoft. I still work at Microsoft. I like cats a lot.")
    assert said + gate.flush() == f"{LINE} I like cats a lot."
    assert gate.corrections == 2


def test_the_technology_check_still_reads_a_sentence_with_a_new_tense(line):
    skills = "AWS experience comes from my personal projects rather than from an employer."
    chunks = [_chunk(1, skills, "private/skills.md")]
    said = "At Microsoft, I use Azure, AWS, and Kusto."
    assert check_answer("Your stack?", chunks, "about_me", said) == (
        "At Microsoft, I've used Azure, and Kusto."
    )


@pytest.mark.parametrize(
    "question",
    [
        "Do you still work at Microsoft?",
        "Are you still at Microsoft?",
        "Are you currently employed?",
    ],
)
def test_a_cached_answer_is_never_looked_up_for_it(harness, line, question):  # noqa: F811
    class CachedYes:
        lookups = puts = 0

        async def get(self, *args):
            self.lookups += 1
            return {"answer": "Yes, I still work there.", "citations": [], "chunks": []}

    harness["cache"], harness["llm"] = CachedYes(), ScriptedLLM("Yes.")
    stream = events(harness["post"](question=question, history=None, corpus="about_me"))
    assert [data["text"] for name, data in stream if name == "token"] == [LINE]
    assert harness["cache"].lookups == 0 and not harness["embedder"].texts

"""Card #301: whether the latest role is still on gets a fixed line, and no answer claims it.

The line here is made up: the real one is in the private examples file.
"""

import re

import pytest

from services.glassbox import fewshot
from services.glassbox.answer_gate import AnswerGate, check_answer
from services.glassbox.fewshot import VOICE_EXAMPLES
from services.glassbox.providers.base import ABSTENTION_ANSWER
from services.glassbox.recent_role import is_role_status_question, recent_role_reply
from services.glassbox.tech_facts import tech_hint
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import harness  # noqa: F401
from services.tests.test_prompt_v18 import _chunk
from services.tests.test_prompt_v27 import ScriptedLLM

PAY_ID = "rec-what-are-your-salary-expectations"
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
    "Do you work with the Azure team?",
    "Do you still work at Azure?",
    "Your last day at Microsoft?",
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
    "Do you work with Azure?",
    "Are you working with Azure?",
    "Do you still work on Azure?",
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
        (["Have you worked at Acme?", "I haven't worked at Acme."], False),
        (["Hi", "Hello!"], False),
    ],
)
@pytest.mark.parametrize("question", ["Do you still work there?", "When did you leave?"])
def test_a_follow_up_is_about_the_employer_named_last(question, said, latest):
    assert is_role_status_question(question, said) is latest


def test_a_follow_up_that_names_a_job_needs_no_employer():
    assert is_role_status_question("Are you currently employed?", ["Hi", "Hello!"])


def test_on_the_system_topic_a_job_is_a_program():
    said = ["How does ingestion work?", "It runs as a job."]
    for question in ("When does the job finish?", "Is that job still active?"):
        assert not is_role_status_question(question, said, "about_system")
        assert not is_role_status_question(question, None, "about_system")
    assert is_role_status_question("Do you still work at Microsoft?", said, "about_system")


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
    "I've been at Microsoft for over two years.",
    "I've been with Microsoft for 2.5 years now.",
    "I spent two and a half years at Microsoft.",
    "At Microsoft, I've been an engineer for 2 years.",
    "I'm in Redmond, WA, working on the core Azure team.",
    "I'm part of the core Azure team at Microsoft.",
    "I'm a backend engineer in Redmond, currently at Microsoft.",
    "Yes, currently at Microsoft.",
    "I am currently employed.",
    "I'm not currently employed.",
    "I'm between jobs right now.",
    "I haven't left Microsoft.",
    "I didn't leave Microsoft.",
    "Since leaving Microsoft, I've built this site.",
    "Before I left Microsoft I learned widgets.",
    "My last day at Microsoft was July 2024.",
    "I joined Microsoft in July 2024 and have been there since.",
    "I joined Microsoft in July 2024 and have been there ever since.",
    "I joined Microsoft in July 2024 and have been working there ever since.",
    "I started at Microsoft in July 2024, and I've been working there since.",
    "I joined Microsoft in July 2024 and have worked there since.",
    "I joined Microsoft in July 2024 and have worked there ever since.",
    "I joined Microsoft in July 2024 and have been happily working there ever since.",
    "I left Google in 2023, joined Microsoft in 2024 and have worked there since.",
    "I'm with Microsoft, and I've been in this role for over two years.",
    "I joined Microsoft in July 2024 and I'm still there.",
    "Microsoft is where I work.",
    "My former employer is Microsoft.",
    "I was previously at Microsoft.",
    "I hold the position of Software Engineer at Microsoft.",
    "Yes, I'm a Microsoft employee.",
    "I'm currently working on core Azure services.",
    "I started at Microsoft in July 2024 and still work there.",
    "Yes, still at Microsoft.",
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
    "I ended my role at Microsoft.",
    "My employment at Microsoft has ended.",
    "My employment at Microsoft continues.",
    "I remain at Microsoft.",
    "My last day at Microsoft was in May.",
    "My time at Microsoft ended in 2025.",
    "After leaving Microsoft, I built this site.",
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
    "The team at Microsoft is where I learned widgets.",
    "I'm comfortable with Azure.",
    "I'm working on this site right now, and I've worked on Azure.",
    "I'm building this site on AWS, and at Microsoft I worked on Azure.",
    "At Microsoft, I built a gateway, and now I build this site on AWS.",
    "On this site I use Redis, and at Microsoft I used widgets.",
    "I took a service at Microsoft from two outages a month to zero.",
    "I've worked with Kafka for about 2 years.",
    "I left Google in July 2023 and traveled for a year before Microsoft.",
    "I'm currently looking for backend roles after working at Google and Microsoft.",
    "I was at Google for 4 years, and then joined Microsoft.",
    "I joined Google in 2019 and worked there since graduating, and then joined Microsoft.",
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
        (
            "At Microsoft I built and operate services.",
            "At Microsoft I built and operated services.",
        ),
        ("I build core Azure services.", "I've built core Azure services."),
        ("Yes, I use C# at Microsoft.", "Yes, I've used C# at Microsoft."),
        (
            "At Microsoft, I use Redis, and I'm currently leading a redesign.",
            "At Microsoft, I've used Redis, and I've led a redesign.",
        ),
        (
            "Yes, I'm a Software Engineer at Microsoft.",
            "Most recently I've been a Software Engineer at Microsoft.",
        ),
        (
            "As of today, I am a Software Engineer at Microsoft.",
            "Most recently I've been a Software Engineer at Microsoft.",
        ),
        (
            "Ja, I'm a Software Engineer at Microsoft.",
            "Most recently I've been a Software Engineer at Microsoft.",
        ),
        (
            "I like cats, and I'm a Software Engineer at Microsoft.",
            "I like cats, and most recently I've been a Software Engineer at Microsoft.",
        ),
        (
            "At Microsoft, I've been a Software Engineer since May 2001.",
            "I started at Microsoft in May 2001.",
        ),
        (
            "Since May 2001, I've been a Software Engineer at Microsoft.",
            "I started at Microsoft in May 2001.",
        ),
        # Any other "since" becomes a start, which stays true.
        (
            "Most recently I've been a Software Engineer at Microsoft, working on the core Azure "
            "team since May 2001.",
            "Most recently I've been a Software Engineer at Microsoft, working on the core Azure "
            "team starting in May 2001.",
        ),
        (
            "Since May 2001, I've worked on the core Azure team at Microsoft.",
            "Starting in May 2001, I've worked on the core Azure team at Microsoft.",
        ),
        (
            "I've been building services at Microsoft since May 2001.",
            "I've been building services at Microsoft starting in May 2001.",
        ),
        (
            "I've worked at Google and, since May 2001, at Microsoft.",
            "I've worked at Google and, starting in May 2001, at Microsoft.",
        ),
        (
            "Software Engineer, Microsoft (since May 2001)",
            "Software Engineer, Microsoft (starting in May 2001)",
        ),
        (
            "I joined Microsoft in May 2001 and have worked on the core Azure team since then.",
            "I joined Microsoft in May 2001 and have worked on the core Azure team.",
        ),
        (
            "Most recently I've been a Software Engineer at Microsoft, working on the core Azure "
            "team for over two years.",
            "Most recently I've been a Software Engineer at Microsoft, working on the core Azure "
            "team.",
        ),
        ("I've worked on this site since May 2001.",) * 2,
        (
            "**Software Engineer at Microsoft** (05/2001 - Present)",
            "**Software Engineer at Microsoft** (starting in 05/2001)",
        ),
        (
            "**Software Engineer, Microsoft**\n*May 2001 – Present*\n- Built services",
            "**Software Engineer, Microsoft**\n*Starting in May 2001*\n- Built services",
        ),
        (
            "I've been on the core Azure team at Microsoft from May 2001 onward.",
            "I've been on the core Azure team at Microsoft starting in May 2001.",
        ),
        (
            "Most recently a Software Engineer at Microsoft since the summer of 2001.",
            "Most recently a Software Engineer at Microsoft starting in the summer of 2001.",
        ),
        (
            "For the past two years, I've worked on the core Azure team at Microsoft.",
            "I've worked on the core Azure team at Microsoft.",
        ),
        (
            "Most recently I've been a Software Engineer at Microsoft, working on the core Azure "
            "team over the last few years.",
            "Most recently I've been a Software Engineer at Microsoft, working on the core Azure "
            "team.",
        ),
        (
            "I've been a Software Engineer at Microsoft, a role I've held since May 2001.",
            "I've been a Software Engineer at Microsoft, a role I started in May 2001.",
        ),
        (
            "I joined Microsoft in May 2001 and, since then, have worked on the core Azure team.",
            "I joined Microsoft in May 2001 and have worked on the core Azure team.",
        ),
        # A "not" about something else leaves the date to be reworded.
        (
            "It's not a small team, and I've worked on the core Azure team at Microsoft since May "
            "2001.",
            "It's not a small team, and I've worked on the core Azure team at Microsoft starting "
            "in May 2001.",
        ),
        (
            "I've worked on the core Azure team at Microsoft since May 2001, not on Office.",
            "I've worked on the core Azure team at Microsoft starting in May 2001, not on Office.",
        ),
        (
            "Since May 2001, I've worked on the core Azure team, and it's never boring.",
            "Starting in May 2001, I've worked on the core Azure team, and it's never boring.",
        ),
        (
            "Not only that, I've built services at Microsoft since May 2001.",
            "Not only that, I've built services at Microsoft starting in May 2001.",
        ),
        (
            "I haven't used Java there, but I've worked on the core Azure team since May 2001.",
            "I haven't used Java there, but I've worked on the core Azure team starting in May "
            "2001.",
        ),
        (
            "I've been on the core Azure team at Microsoft, not Google, since May 2001.",
            "I've been on the core Azure team at Microsoft, not Google, starting in May 2001.",
        ),
        (
            "I've worked on the core Azure team, which isn't a small team, since May 2001.",
            "I've worked on the core Azure team, which isn't a small team, starting in May 2001.",
        ),
        (
            "Most recently I've been at Microsoft, on the core Azure team, not a small team, for "
            "over two years.",
            "Most recently I've been at Microsoft, on the core Azure team, not a small team.",
        ),
        (
            "I didn't use Java at Microsoft, and since May 2001 I've used C#.",
            "I didn't use Java at Microsoft, and starting in May 2001 I've used C#.",
        ),
        (
            "I haven't used Java, but at Microsoft I've used C# since May 2001.",
            "I haven't used Java, but at Microsoft I've used C# starting in May 2001.",
        ),
        ("I didn't use Java at Microsoft, and since May 2001 I haven't used Go.",) * 2,
        ("I've never had an outage while on call at Microsoft since May 2001.",) * 2,
        ("I've never had an outage but one at Microsoft since May 2001.",) * 2,
        ("I like Go, which I haven't used at Microsoft since May 2001.",) * 2,
        ("I like Go, which I haven't used at Microsoft, since May 2001.",) * 2,
        ("I've never used Java at Microsoft, not even for tests, since May 2001.",) * 2,
        ("I haven't, I admit, used Java at Microsoft since May 2001.",) * 2,
        ("Since May 2001, I haven't used Java at Microsoft.",) * 2,
        ("I've never used Java, Kotlin or Go at Microsoft, since May 2001.",) * 2,
        ("At Microsoft I like the work and haven't used Java since May 2001.",) * 2,
        # "Over" as "more than" is no period to drop.
        (
            "I've worked at Google and Microsoft, with over 6 years of experience in backend "
            "development.",
        )
        * 2,
        ("Over two years at Microsoft taught me a lot about scale.",) * 2,
        # Without the start these would deny something.
        ("I left Google in 2001, moved to Microsoft, and haven't used Java since.",) * 2,
        ("I haven't used Java at Microsoft since May 2001.",) * 2,
        ("Before joining Microsoft, Basel worked at Nationwide for two years.",) * 2,
        ("Kafka came to Microsoft since it was fast.",) * 2,
        ("Yes, I've been at Microsoft since May 2001.", "I started at Microsoft in May 2001."),
        ("I've been at Microsoft since 2001.", "I started at Microsoft in 2001."),
        ("I've been at Microsoft since early 2001.", "I started at Microsoft in early 2001."),
        (
            "At Google from 1999 to 2000, and at Microsoft since May 2001.",
            "At Google from 1999 to 2000, and I started at Microsoft in May 2001.",
        ),
        (
            "Software Engineer, Microsoft (May 2001 to present).",
            "Software Engineer, Microsoft (starting in May 2001).",
        ),
        (
            "At Microsoft, I've been a Software Engineer from May 2001 to the present.",
            "At Microsoft, I've been a Software Engineer starting in May 2001.",
        ),
        (
            "My current role is Software Engineer at Microsoft.",
            "My most recent role is Software Engineer at Microsoft.",
        ),
        ("I like my current job.", "I like my most recent job."),
        ("I use Redis in this site.",) * 2,
        ("I work remotely.",) * 2,
        ("I'm an engineer who worked at Microsoft.",) * 2,
        ("At Google I use Redis.",) * 2,
    ],
)
def test_a_present_tense_that_only_needs_another_one_keeps_its_content(line, said, fixed):
    assert check_answer("What's your current role?", [], "about_me", said) == fixed


def test_a_talk_about_the_latest_role_gets_the_other_tense_without_its_name(line):
    said = "I build and operate services for many teams."
    about = "What do you do at {}?"
    assert check_answer(about.format("Microsoft"), [], "about_me", said) == (
        "I've built and operated services for many teams."
    )
    assert check_answer(about.format("Google"), [], "about_me", said) == said


def test_a_start_date_stays_a_start_without_the_name(line):
    about = "What do you do at {}?"
    said = "I've been in that role since May 2001."
    fixed = "I've been in that role starting in May 2001."
    assert check_answer(about.format("Microsoft"), [], "about_me", said) == fixed
    assert check_answer(about.format("Google"), [], "about_me", said) == said
    there = "I've been there since May 2001."
    assert check_answer(about.format("Microsoft"), [], "about_me", there) == LINE


def test_the_line_never_answers_for_another_employer(line):
    question, claim = "Do you still work at Acme?", "Yes, I still work at Microsoft."
    assert check_answer(question, [], "about_me", claim) == ABSTENTION_ANSWER
    said = "I left Acme in 2001. "
    assert check_answer(question, [], "about_me", said + claim) == said


def test_a_technology_is_not_the_employer(line):
    for question in ("Do you work with Azure?", "Do you know the clouds?"):
        said = "I work with Azure and AWS."
        assert check_answer(question, [], "about_me", said) == said


def test_employment_dates_do_not_make_an_earlier_employer_the_latest(line):
    said = (
        "At Google, I was an engineer from 1999 to 2000. "
        "At Microsoft, I've been an engineer since May 2001."
    )
    assert check_answer("Your employment dates?", [], "about_me", said) == (
        "At Google, I was an engineer from 1999 to 2000. I started at Microsoft in May 2001."
    )


def test_a_start_date_is_not_made_up_from_another_date(line):
    said = "Since May 2001, I've led 3 engineers at Microsoft."
    assert "started" not in check_answer("Your work?", [], "about_me", said)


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


def test_a_file_without_the_line_is_logged(tmp_path, monkeypatch, caplog):
    path = tmp_path / "approved-answers.yaml"
    path.write_text(FIXTURE.replace("rec-is-that-your-job-today", "another-id"))
    monkeypatch.setenv(fewshot.APPROVED_EXAMPLES_ENV, str(path))
    fewshot.get_examples.cache_clear()
    fewshot.get_examples()
    (warning,) = [r for r in caplog.records if r.levelname == "WARNING"]
    assert "rec-is-that-your-job-today" in warning.getMessage() and LINE not in caplog.text


@pytest.mark.parametrize("question", ["What do you want?", "What would you expect?"])
def test_a_question_without_money_is_not_about_pay(question):
    assert not re.fullmatch(VOICE_EXAMPLES[PAY_ID].same, question.lower().rstrip("?"))


@pytest.mark.parametrize(
    "question",
    [
        "How much do you want?",
        "What salary do you want?",
        "What do you expect to earn?",
        "How much would you expect to be paid?",
        "What pay would you expect?",
    ],
)
def test_a_question_with_money_is_about_pay(question):
    assert re.fullmatch(VOICE_EXAMPLES[PAY_ID].same, question.lower().rstrip("?"))


@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
@pytest.mark.parametrize(
    ("said", "sent"),
    [
        (
            "I don't have that in my memory, but at Acme I built <system>.",
            "I don't have that in my memory.",
        ),
        ("At <Company>, I built gears. I like cats a lot.", "I like cats a lot."),
        ("It costs about <$A> a month today.", ABSTENTION_ANSWER),
        ("The key is trace:<request_id> in Redis.", "The key is trace:<request_id> in Redis."),
    ],
)
def test_a_placeholder_is_never_sent(corpus, said, sent):
    chunks = [_chunk(1, "Keys look like trace:<request_id>.", "docs/x.md")]
    assert check_answer("Where?", chunks, corpus, said) == sent


SKILLS = (
    "Kubernetes experience comes from my personal projects rather than from an employer.\n"
    "Clouds: Azure."
)
HEAVY = "Azure heavy, some Kubernetes. Which of your experience is most relevant?"
ONLY_K8S = "I've used Kubernetes only in my personal projects, never for an employer."


def _tech_chunks():
    return [
        _chunk(1, SKILLS, "private/skills.md"),
        _chunk(2, "## Microsoft\n\nI ran services on Azure.", "private/microsoft.md"),
    ]


@pytest.mark.parametrize(
    "said",
    [
        "My experience with Azure and Kubernetes is entirely from my personal projects.",
        "I've used Azure and Kubernetes only in my personal projects.",
        "My Azure and Kubernetes experience comes from personal projects.",
        "I've used Kubernetes and Azure only in my personal projects, never for an employer.",
    ],
)
def test_a_personal_only_fact_covers_no_other_technology(said):
    answer = check_answer(HEAVY, _tech_chunks(), "about_me", said)
    assert answer == f"{ONLY_K8S} Azure is on my list of skills."


@pytest.mark.parametrize(
    "said",
    [
        "I ran services on Azure at Microsoft, and used Kubernetes only in my personal projects.",
        "I've used Azure and Kubernetes, not only in my personal projects.",
        "I've used Kubernetes only in my personal projects, but Azure at Microsoft.",
    ],
)
def test_a_true_split_between_work_and_personal_stays(said):
    assert check_answer(HEAVY, _tech_chunks(), "about_me", said) == said


def test_the_prompt_limits_a_personal_only_fact_to_its_technology():
    hint = tech_hint(HEAVY, _tech_chunks())
    assert ONLY_K8S in hint and "That is not true of Azure" in hint
    assert "not true of" not in tech_hint("Kubernetes at work?", _tech_chunks())


def test_a_technology_no_work_source_names_is_not_set_against_a_personal_one():
    # "That is not true of MongoDB" read as "MongoDB was at work", and an employer was made up.
    chunks = [
        *_tech_chunks(),
        _chunk(3, "## Toys\n\nThe data is in MongoDB.", "private/projects.md"),
    ]
    assert "not true of" not in tech_hint("Have you used Kubernetes and MongoDB?", chunks)
    hint = tech_hint("Have you used Kubernetes, MongoDB and Azure?", chunks)
    assert "That is not true of Azure" in hint and "MongoDB" not in hint

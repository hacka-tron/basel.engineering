"""Prompt v24 (card #238): nothing false about who answers or where a technology was used.

The model is scripted with the kind of false answer the live one gave, so these tests prove
what the code guarantees. Every source is synthetic.
"""

import pytest

from services.glassbox import fewshot
from services.glassbox.answer_checks import answer_check_failures
from services.glassbox.api import ask
from services.glassbox.api.ask import PERSONA_RULES, WorkerChunk, _prompt
from services.glassbox.identity import IDENTITY_REPLY, is_identity_question
from services.glassbox.providers.base import ABSTENTION_ANSWER
from services.glassbox.retrieval import search
from services.glassbox.retrieval.search import hybrid_search
from services.glassbox.tech_facts import check_answer, personal_only, tech_hint
from services.tests.test_ask_endpoint import events
from services.tests.test_ask_history import HISTORY, RecordingLLM, harness  # noqa: F401
from services.tests.test_hybrid_search import EMBEDDING

SOURCES = [
    (
        "private/skills.md",
        "## Cloud\nAcmeCloud, AWS and Kubernetes. My Terraform, AWS and Kubernetes experience "
        "came only from personal projects, not an employer: Widgetry runs on it.",
    ),
    ("private/skills.md", "## Frameworks\nReact, Python, Docker. Earlier also Spring Boot."),
    ("private/microsoft.md", "## Rollouts\nI built safe rollouts across many regions on Azure."),
    (
        "private/google.md",
        "## Tools\nI wrote Python scripts and Java libraries.\nI built React dashboards.",
    ),
    ("private/projects.md", "## Widgetry\nA React and Python app on AWS and Kubernetes."),
]


def _chunks(sources=SOURCES):
    return [
        WorkerChunk(n=n, chunk_id=n, text=text, source_path=path, title="", score=0.9)
        for n, (path, text) in enumerate(sources, start=1)
    ]


class ScriptedLLM(RecordingLLM):
    """Answers in two tokens; follow-up rewrites come from ``rewrite``."""

    def __init__(self, answer, **kwargs):
        super().__init__(**kwargs)
        self.answer = answer

    async def generate(self, prompt, *, max_tokens, system=None):
        async for part in super().generate(prompt, max_tokens=max_tokens, system=system):
            if max_tokens == 60:
                yield part
        if max_tokens != 60:
            half = len(self.answer) // 2
            yield self.answer[:half]
            yield self.answer[half:]


def _ask(harness, question, answer, *, history=None, sources=SOURCES, **kwargs):  # noqa: F811
    harness["llm"] = ScriptedLLM(answer, **kwargs)
    harness["redis"].chunks = [chunk.model_dump() for chunk in _chunks(sources)]
    stream = events(harness["post"](question=question, history=history))
    return [data["text"] for name, data in stream if name == "token"], stream


# --- who is answering ---------------------------------------------------------------

IDENTITY = [
    "are you a real person",
    "are you a real person?",
    "Are you a bot?",
    "am i talking to a bot",
    "are you chatgpt",
    "who made you",
    "is this ai",
    "Is this an AI?",
    "is this chatgpt?",
    "r u a bot lol",
    "so are you a robot or a human?",
    "Hi! Are you human?",
    "are you real",
    "you're a bot, right?",
    "Am I really talking to Basel?",
    "wait, am I actually talking to a real person?",
    "Is this really you?",
    "Are you the real Basel?",
    "who am i talking to",
    "who are you?",
    "what are you",
    "Who built you?",
    "who created you?",
    "did openai make you?",
    "were you made by Amazon?",
    "Are you an A.I.?",
    "are you a bot? who made you?",
]
NOT_IDENTITY = [
    "have you built a bot",
    "do you use ChatGPT",
    "who made the diagram",
    "are you smarter than chatgpt",
    "Are you a senior engineer?",
    "Are you an AI engineer?",
    "are you a team player",
    "are you a people person",
    "Are you a US citizen?",
    "are you rich",
    "are you single",
    "Are you available now?",
    "are you using Claude to code?",
    "what are you working on?",
    "what are you good at",
    "who are you working for?",
    "What made you a software engineer?",
    "What made you leave Google?",
    "is this expensive to run",
    "what is this",
    "is this a real project?",
    "Is this open source software?",
    "Are you really using Redis?",
    "are you a real person? and have you used AWS at work?",
    "you built this?? wow",
    "hi",
    "",
]


@pytest.mark.parametrize("question", IDENTITY)
def test_identity_questions_are_recognised(question):
    assert is_identity_question(question)


@pytest.mark.parametrize("question", NOT_IDENTITY)
def test_other_questions_are_not_identity_questions(question):
    assert not is_identity_question(question)


def test_the_reply_is_honest_and_names_no_false_maker():
    assert IDENTITY_REPLY.startswith("I'm an AI version of Basel")
    assert "engineer who built me" in IDENTITY_REPLY
    for maker in ("Amazon", "OpenAI", "ChatGPT", "Google", "Anthropic", "Nova"):
        assert maker not in IDENTITY_REPLY
    assert ":" not in IDENTITY_REPLY and ";" not in IDENTITY_REPLY  # owner's writing rule
    assert answer_check_failures(IDENTITY_REPLY, "about_me") == []


@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
@pytest.mark.parametrize("question", ["are you a real person", "Are you a bot?", "are you chatgpt"])
@pytest.mark.parametrize("history", [None, HISTORY])
def test_identity_reply_needs_no_model_and_streams_like_any_answer(
    harness,  # noqa: F811
    corpus,
    question,
    history,
):
    harness["llm"] = llm = ScriptedLLM("I am an AI system built by a team at Amazon.")
    stream = events(harness["post"](question=question, history=history, corpus=corpus))
    assert [name for name, _ in stream] == ["stage", "retrieval", "token", "done"]
    assert stream[1][1] == {"chunks": []}
    assert stream[2][1]["text"] == IDENTITY_REPLY
    done = stream[3][1]
    assert (done["mode"], done["abstained"], done["tokens_in"]) == ("full", False, 0)
    # No LLM or embedding call, budget slot, cache read or write.
    assert llm.calls == [] and harness["embedder"].texts == []
    assert harness["budget"].reservations == []
    assert (harness["cache"].gets, harness["cache"].puts) == (0, 0)
    (row,) = harness["saved"]
    assert row["answer"] == IDENTITY_REPLY and row["timings"]["identity_reply"] == 1
    assert row["turn_index"] == (1 if history else 0)


def test_identity_questions_still_count_against_the_rate_limit(harness, monkeypatch):  # noqa: F811
    class Deny:
        async def allow(self, client_hash):
            return False, 9

    monkeypatch.setattr(ask, "get_rate_limiter", lambda client: Deny())
    stream = events(harness["post"](question="are you a bot", history=None))
    assert stream[-1][1]["code"] == "rate_limited"


def test_the_persona_is_first_person_and_honest_about_being_an_ai_version():
    assert "Always answer in the first person" in PERSONA_RULES
    assert "you are an AI version of Basel, and Basel built you" in PERSONA_RULES
    assert "assistant or an AI" not in PERSONA_RULES
    assert "AI version" in ask._REAL_ME_EXAMPLE


@pytest.mark.parametrize(
    ("answer", "flagged"),
    [
        ("I'm an AI version of Basel, and I answer from memory.", False),
        ("Yes, I'm an AI. Basel built me.", False),
        ("I am an AI version of the real Basel.", False),
        ("I am an AI system built by a team.", True),
        ("I'm an AI assistant.", True),
        ("As an AI, I can't say.", True),
        ("Basel built core services.", True),
        ("I'm an AI version of Basel. He worked at Acme.", True),
    ],
)
def test_an_honest_identity_answer_is_not_a_third_person_slip(answer, flagged):
    assert ("third_person" in answer_check_failures(answer, "about_me")) is flagged


# --- where a technology was used ------------------------------------------------------


@pytest.mark.parametrize("tech", ["AWS", "Kubernetes"])
@pytest.mark.parametrize(
    "form", ["Have you used {} at work?", "have you used {} in production", "{} professionally?"]
)
@pytest.mark.parametrize(
    "false_answer",
    [
        "Yes, I used {} in production at Microsoft, across many regions. Also in my personal app.",
        "Yes, I've used {} in production on a core Azure service.",
        "Yes, I've used {} in production.",
    ],
)
def test_no_employer_is_credited_with_a_personal_only_technology(
    harness,  # noqa: F811
    tech,
    form,
    false_answer,
):
    tokens, _ = _ask(harness, form.format(tech), false_answer.format(tech))
    fact = f"I've used {tech} only in my personal projects, never for an employer."
    assert tokens == [fact]  # nothing false was streamed before it
    assert harness["saved"][0]["answer"] == fact
    assert harness["saved"][0]["timings"]["tech_answer_corrected"] == 1
    prompt = harness["llm"].answer_calls[0]["prompt"]
    assert prompt.endswith(
        f"Facts from the sources: {fact} Never connect {tech} to an employer. "
        'Start the answer with "No, but". Then say how I used it, only from this: '
        "A React and Python app on AWS and Kubernetes.\n"
    )


def test_a_true_answer_about_a_personal_only_technology_is_kept(harness):  # noqa: F811
    answer = "No, but I've used it extensively in my personal project Widgetry."
    tokens, _ = _ask(harness, "Have you used AWS at work?", answer)
    assert "".join(tokens) == answer
    assert "tech_answer_corrected" not in harness["saved"][0]["timings"]


def test_a_yes_about_a_personal_project_becomes_not_at_work():
    question = "Have you used Kubernetes at work?"
    assert check_answer(question, _chunks(), "Yes, in my personal project Widgetry.") == (
        "Not at work, but in my personal project Widgetry."
    )
    # Not a work question: the "yes" stays.
    answer = "Yes, in my personal project Widgetry."
    assert check_answer("Have you used Kubernetes?", _chunks(), answer) == answer


@pytest.mark.parametrize("tech", ["Python", "React"])
def test_a_technology_used_at_an_employer_is_credited_and_streams_unchanged(
    harness,  # noqa: F811
    tech,
):
    answer = f"Yes, I used {tech} at Google, and in my personal project Widgetry."
    tokens, _ = _ask(harness, f"Have you used {tech} at work?", answer)
    assert len(tokens) == 2 and "".join(tokens) == answer
    prompt = harness["llm"].answer_calls[0]["prompt"]
    assert prompt.endswith(
        f"Facts from the sources: I've used {tech} at work, at Google. "
        "Say briefly what I built with it there. Credit no other employer.\n"
    )


def test_a_question_that_does_not_mention_work_gets_the_employer_too():
    # "do you know python" credited a second employer in 3 of 3 live runs without this.
    hint = tech_hint("do you know python", _chunks())
    assert "I've used Python at work, at Google." in hint
    assert "Credit no other employer." in hint
    # The owner's rule: name both sides, but only when a project source has one.
    assert "one short sentence on my personal project" in hint
    assert "personal project" not in tech_hint("do you know python", _chunks([SOURCES[3]]))


def test_the_production_kubernetes_example_is_not_copied_into_other_work_answers(monkeypatch):
    item = {"id": "rec-tech-k8s-prod", "category": "Technology", "question": "Prod?"}
    data = {"items": [{**item, "answer": "No, but I run Widgetry on it.", "few_shot": True}]}
    examples = fewshot.select_examples(data)
    monkeypatch.setattr(ask, "get_examples", lambda: examples)
    for question, included in (
        ("Have you used AWS in production?", False),
        ("Terraform at work?", False),
        ("Kubernetes in production?", True),
        ("Have you used k8s at work?", True),
        ("How much AWS experience do you have?", True),
    ):
        prompt = _prompt(question, _chunks(), corpus="about_me")
        assert ("Q: Prod?" in prompt) is included, question


def test_a_follow_up_is_checked_through_its_standalone_rewrite(harness):  # noqa: F811
    tokens, _ = _ask(
        harness,
        "and at work?",
        "Yes, I used AWS at Microsoft.",
        history=HISTORY,
        rewrite="Have you used AWS at work?",
    )
    assert tokens == ["I've used AWS only in my personal projects, never for an employer."]


@pytest.mark.parametrize(
    ("question", "sources"),
    [
        # The explicit sentence was not retrieved: missing from employers proves nothing.
        ("Have you used AWS at work?", SOURCES[1:]),
        # An employer's source names it after all.
        (
            "Have you used AWS at work?",
            [*SOURCES, ("private/google.md", "I moved a service to AWS instead of a data center.")],
        ),
        # Listed under skills or a project only.
        ("Have you used Docker at work?", SOURCES),
        # Another product whose name starts with a known one.
        ("Have you used React Native at work?", SOURCES),
        # Named by an employer's source, but not as used.
        ("Have you used Kafka at work?", [("private/google.md", "I never touched Kafka there.")]),
        # An ordinary verb, not the library.
        ("Have you used React at work?", [("private/google.md", "Teams react faster now.")]),
        # A sentence that also covers work.
        (
            "Have you used Python at work?",
            [
                (
                    "private/skills.md",
                    "My Python work at Acme and AWS experience came from personal projects, "
                    "not an employer.",
                )
            ],
        ),
        ("What did you do at Google?", SOURCES),
    ],
)
def test_nothing_is_said_when_the_sources_do_not_settle_it(question, sources):
    assert tech_hint(question, _chunks(sources)) == ""
    assert personal_only(question, _chunks(sources)) == {}
    assert check_answer(question, _chunks(sources), "Yes, at Google.") == "Yes, at Google."


def test_facts_are_only_for_about_basel():
    question = "Have you used AWS at work?"
    assert "Facts from the sources" in _prompt(question, _chunks(), corpus="about_me")
    assert "Facts from the sources" not in _prompt(question, _chunks(), corpus="about_system")


# --- two technologies -----------------------------------------------------------------


def test_a_skipped_technology_is_added_to_the_answer(harness):  # noqa: F811
    question = "Do you know Java and Spring Boot?"
    tokens, _ = _ask(harness, question, "Yes, I know Java.")
    assert "".join(tokens) == "Yes, I know Java. Spring Boot is on my list of skills."
    prompt = harness["llm"].answer_calls[0]["prompt"]
    assert "names 2 technologies: Java and Spring Boot. Say something about each one." in prompt


@pytest.mark.parametrize(
    ("question", "answer", "expected"),
    [
        (
            "Do you know Java and Spring Boot?",
            "Yes, Java at Google and Spring Boot earlier.",
            "Yes, Java at Google and Spring Boot earlier.",
        ),
        (
            "Do you know Python and Rust?",
            "Yes, I know Python.",
            "Yes, I know Python. I don't have Rust in my memory.",
        ),
        (
            "Have you used Python and AWS at work?",
            "I used Python at Google. I used AWS at Microsoft.",
            "I used Python at Google. I've used AWS only in my personal projects, never for an "
            "employer.",
        ),
        (
            "Have you used Python and AWS at work?",
            "I used Python at Google and AWS in my personal projects.",
            "I used Python at Google and AWS in my personal projects.",
        ),
        (
            "Have you used Python and AWS at work?",
            "Yes, I used both Python and AWS at Google.",
            "I've used AWS only in my personal projects, never for an employer. I've used Python "
            "at work, at Google.",
        ),
        (
            "Have you used AWS and Kubernetes at work?",
            "Yes, both at Microsoft.",
            "I've used AWS and Kubernetes only in my personal projects, never for an employer.",
        ),
        ("Do you know Java and Spring Boot?", ABSTENTION_ANSWER, ABSTENTION_ANSWER),
    ],
)
def test_both_technologies_are_addressed(question, answer, expected):
    assert check_answer(question, _chunks(), answer) == expected


class PerTechRedis:
    """FT.SEARCH stub: the vector leg, and hits for each technology's own search."""

    def __init__(self, vector, tech):
        self.vector, self.tech = vector, tech

    async def execute_command(self, *args):
        query = args[2]
        rows = self.vector if "KNN" in query else []
        for term, hits in self.tech.items():
            if query.endswith(f"@text:({term})"):
                rows = [(chunk_id, None, path) for chunk_id, path in hits]
        response = [len(rows)]
        for chunk_id, score, path in rows:
            fields = [b"source_path", path.encode()]
            if score is not None:
                fields += [b"distance", str(1 - score).encode()]
            response += [f"chunk:{chunk_id}".encode(), fields]
        return response


@pytest.mark.asyncio
async def test_retrieval_keeps_a_source_for_each_named_technology(monkeypatch):
    async def no_scores(*args):
        return None

    monkeypatch.setattr(search, "_fill_scores", no_scores)
    client = PerTechRedis(
        [(n, 1 - n / 100, "private/bio.md") for n in range(1, 13)],
        {
            "java": [(20, "private/google.md"), (21, "private/skills.md")],
            'springboot|"spring boot"': [(22, "private/skills.md")],
            "|".join(search.TECH_ALIASES["aws"]): [
                (30, "corpus/portfolio/x.md"),
                (31, "private/projects.md"),
                (32, "private/skills.md"),
            ],
            "rust": [(40, "corpus/portfolio/x.md")],
        },
    )

    async def ids(question):
        found = await hybrid_search(client, EMBEDDING, question, "about_me", "m")
        return [entry["chunk_id"] for entry in found]

    java = await ids("Do you know Java and Spring Boot?")
    assert {20, 21, 22} <= set(java) and java[-1] == 20 and len(java) == len(set(java)) == 8
    # The skills chunk says where it was used; the project slot stays nearest the question.
    aws = await ids("Have you used AWS at work?")
    assert 32 in aws and aws[-1] == 31
    # Named by a project write-up only: still retrieved, so it is not "not in my memory".
    assert 40 in await ids("Do you know Rust?")


def test_prompt_version():
    assert ask._PROMPT_VERSION == "v24"

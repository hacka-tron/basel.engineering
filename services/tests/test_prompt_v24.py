"""Prompt v24 (card #238): nothing false about who answers or where a technology was used.

The model is scripted with the kind of false answer the live one gave, so these tests prove
what the code guarantees. Every source is synthetic.
"""

import pytest

from services.glassbox import answer_gate, fewshot
from services.glassbox.answer_checks import answer_check_failures
from services.glassbox.api import ask
from services.glassbox.api.ask import PERSONA_RULES, WorkerChunk, _prompt
from services.glassbox.identity import (
    IDENTITY_REPLY,
    PLAIN_IDENTITY_REPLY,
    false_identity,
    identity_reply,
    is_identity_question,
)
from services.glassbox.providers.base import ABSTENTION_ANSWER
from services.glassbox.retrieval import search
from services.glassbox.retrieval.search import hybrid_search
from services.glassbox.tech_facts import tech_hint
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


def check_answer(question, chunks, answer):
    return answer_gate.check_answer(question, chunks, "about_me", answer)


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
    "are you made by OpenAI?",
    "are you a computer program?",
    "who developed you, Google or OpenAI?",
    "are you fake",
    "are you real or fake",
    "is Basel a bot",
    "which AI are you",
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


@pytest.mark.parametrize(
    ("question", "follow_up"),
    [
        ("are you a bot?", True),
        ("am I talking to a real person?", True),
        ("who made you?", True),
        ("is this real?", False),
        ("is that real?", False),
        ("was that real?", False),
        ("is it Amazon Nova?", False),
        ("is that Google?", False),
        ("is it a program", False),
        ("is this software", False),
    ],
)
def test_after_other_messages_only_questions_about_you_are_identity_questions(question, follow_up):
    assert is_identity_question(question, follow_up=True) is follow_up


FALSE_CLAIMS = [
    "I am an AI system made by Acme.",
    "No, I'm an AI assistant.",
    "I'm just a language model.",
    "I was created by Acme.",
    "This chatbot was made by Acme.",
    "Yes, I'm a real person.",
    "No, I'm not a bot.",
]


@pytest.mark.parametrize("claim", FALSE_CLAIMS)
@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
def test_a_false_identity_claim_is_replaced_and_never_cached(harness, corpus, claim):  # noqa: F811
    # No list of questions covers every way to ask, so the finished sentence is checked.
    harness["llm"] = llm = ScriptedLLM(f"{claim} I answer questions about my work.")
    question = "are you powered by some big company?"
    assert not is_identity_question(question)
    stream = events(harness["post"](question=question, history=None, corpus=corpus))
    assert [data["text"] for name, data in stream if name == "token"] == [PLAIN_IDENTITY_REPLY]
    assert llm.answer_calls and harness["cache"].puts == 0
    (row,) = harness["saved"]
    assert row["answer"] == PLAIN_IDENTITY_REPLY and row["timings"]["identity_replaced"] == 1


@pytest.mark.parametrize(
    "sentence",
    [
        IDENTITY_REPLY,
        PLAIN_IDENTITY_REPLY,
        "I'm an AI version of Basel.",
        "I'm building an AI assistant at work.",
        "I'm the person behind this site.",
        "I'm a person who likes games.",
        "I'm an AI engineer.",
        "The chatbot was built by Basel.",
        "The pipeline was built by a team at Acme.",
    ],
)
def test_honest_and_unrelated_sentences_are_not_false_identity(sentence):
    assert not false_identity(sentence)


# The owner's reply (card #241) opens with "No", so it goes only where "No" is the answer.
ANSWERED_BY_NO = {
    "are you a real person",
    "are you a real person?",
    "are you chatgpt",
    "Hi! Are you human?",
    "are you real",
    "Am I really talking to Basel?",
    "wait, am I actually talking to a real person?",
    "Is this really you?",
    "Are you the real Basel?",
}


@pytest.mark.parametrize("question", [*IDENTITY, "is Basel real?", "is this real?"])
def test_the_owners_reply_goes_only_where_no_is_true(question):
    assert (identity_reply(question) == IDENTITY_REPLY) is (question in ANSWERED_BY_NO)


@pytest.mark.parametrize("reply", [IDENTITY_REPLY, PLAIN_IDENTITY_REPLY])
def test_the_reply_is_honest_and_names_no_false_maker(reply):
    assert "I'm an AI version of Basel" in reply
    for maker in ("Amazon", "OpenAI", "ChatGPT", "Google", "Anthropic", "Nova"):
        assert maker not in reply
    assert ":" not in reply and ";" not in reply  # owner's writing rule
    assert answer_check_failures(reply, "about_me") == []


def test_who_made_you_is_answered():
    assert "engineer who built me" in identity_reply("who made you?")


@pytest.mark.parametrize("corpus", ["about_me", "about_system"])
@pytest.mark.parametrize("question", ["are you a real person", "Are you a bot?", "are you chatgpt"])
@pytest.mark.parametrize("history", [None, HISTORY])
def test_identity_reply_needs_no_model_and_streams_like_any_answer(
    harness,  # noqa: F811
    corpus,
    question,
    history,
):
    harness["llm"] = llm = ScriptedLLM("I am an AI system made by Acme.")
    stream = events(harness["post"](question=question, history=history, corpus=corpus))
    assert [name for name, _ in stream] == ["stage", "retrieval", "token", "done"]
    assert stream[1][1] == {"chunks": []}
    assert stream[2][1]["text"] == identity_reply(question)
    done = stream[3][1]
    assert (done["mode"], done["abstained"], done["tokens_in"]) == ("full", False, 0)
    # No LLM or embedding call, budget slot, cache read or write.
    assert llm.calls == [] and harness["embedder"].texts == []
    assert harness["budget"].reservations == []
    assert (harness["cache"].gets, harness["cache"].puts) == (0, 0)
    (row,) = harness["saved"]
    assert row["answer"] == identity_reply(question) and row["timings"]["identity_reply"] == 1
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
    honest = "you are an AI version of Basel, and Basel built you"
    assert honest in ask.answer_system(None, "are you powered by chatgpt?")
    assert "assistant or an AI" not in ask.answer_system(None, "is there a real person here")
    # In every prompt it changed unrelated answers.
    assert honest not in ask.answer_system(None, "What happens to deleted files?")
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
    # Only the false sentence is replaced, and nothing false was streamed before it.
    rest = " Also in my personal app." if "Also" in false_answer else ""
    assert "".join(tokens) == harness["saved"][0]["answer"] == fact + rest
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


def test_a_yes_about_a_personal_project_becomes_the_fact():
    question = "Have you used Kubernetes at work?"
    assert check_answer(question, _chunks(), "Yes, in my personal project Widgetry.") == (
        "I've used Kubernetes only in my personal projects, never for an employer."
    )
    # Not a work question: the "yes" stays.
    answer = "Yes, in my personal project Widgetry."
    assert check_answer("Have you used Kubernetes?", _chunks(), answer) == answer


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        # Never credited to, or denied for, an employer: the sources can't settle that.
        ("Have you used Python at work?", "Yes, I used Python at Google, and in Widgetry."),
        ("Have you used Python at Microsoft?", "Yes, I used Python at Microsoft."),
        ("Have you used React at Google?", "Yes, I built React dashboards at Google."),
        # Correct sentences about a personal-only technology.
        (
            "Tell me about AWS and your role at Microsoft",
            "I ran AWS in my personal project Widgetry. At Microsoft I built Azure rollouts.",
        ),
        (
            "Have you used AWS at work?",
            "At Microsoft I used Azure, while AWS is what basel.engineering runs on.",
        ),
        (
            "Have you used Kubernetes at work?",
            "I haven't used Kubernetes at Microsoft, but I run it for Widgetry.",
        ),
        ("Have you used AWS?", "I run AWS in production for my own site."),
    ],
)
def test_correct_answers_are_sent_unchanged(question, answer):
    assert check_answer(question, _chunks(), answer) == answer


ONLY_AWS = "I've used AWS only in my personal projects, never for an employer."


@pytest.mark.parametrize(
    ("question", "answer", "expected"),
    [
        ("Have you used AWS?", "I've used AWS at work for five years.", ONLY_AWS),
        ("Have you used AWS?", "Yes, I used AWS professionally for years.", ONLY_AWS),
        (
            "Have you used AWS or Azure at work?",
            "Yes, I've used both AWS and Azure at work. At Microsoft I used Azure.",
            f"{ONLY_AWS} At Microsoft I used Azure.",
        ),
        (
            "React and AWS professionally?",
            "Yes, both professionally. I built React dashboards at Google.",
            f"{ONLY_AWS} I built React dashboards at Google.",
        ),
        (
            "AWS and Azure in production?",
            "Yes, I have used both AWS and Azure in production.",
            ONLY_AWS,
        ),
        # The question names no technology, or another name for one.
        ("Which clouds have you used at work?", "I used AWS at Microsoft.", ONLY_AWS),
        ("Have you used Lambda at work?", "Yes, I used it at Microsoft.", ONLY_AWS),
        ("Have you used amazon web services at work?", "Yes, at Microsoft.", ONLY_AWS),
        # Only the false sentence goes.
        (
            "Tell me about AWS and your role at Microsoft",
            "I used AWS at Microsoft. I build rollouts there.",
            f"{ONLY_AWS} I build rollouts there.",
        ),
    ],
)
def test_only_the_false_sentence_is_replaced(question, answer, expected):
    assert check_answer(question, _chunks(), answer) == expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (
            "My stack at Microsoft was Azure (ARM, Vault), AWS (Lambda, S3), Docker, Kubernetes "
            "(k3s), and Kafka. I use these technologies for rollouts.",
            "My stack at Microsoft was Azure (ARM, Vault), Docker, and Kafka. I use these "
            "technologies for rollouts.",
        ),
        ("I used Azure and AWS at work.", "I used Azure at work."),
        ("At Microsoft, AWS and Azure are my clouds.", "At Microsoft, Azure are my clouds."),
        # In no list, or in a list of personal ones only: the fact, and nothing points to it.
        ("I used AWS and built rollouts at Microsoft.", ONLY_AWS),
        ("I ran AWS pipelines at Microsoft, e.g. for busy queues.", ONLY_AWS),
        (
            "I used AWS and Kubernetes at Microsoft. I use these tools across many regions.",
            "I've used Kubernetes and AWS only in my personal projects, never for an employer.",
        ),
    ],
)
def test_a_personal_only_technology_leaves_a_list_of_others(answer, expected):
    assert check_answer("What's your stack at Microsoft?", _chunks(), answer).strip() == expected


def test_a_work_question_that_names_no_technology_asks_for_the_work_side():
    hint = tech_hint("Which clouds have you used at work?", _chunks())
    assert "AWS only in personal projects, so leave them out." in hint
    assert "Answer with what the sources say I used at work, only the kind of thing" in hint


@pytest.mark.parametrize("abbreviation", ["e.g.", "i.e.", "U.S."])
def test_an_abbreviation_does_not_end_a_sentence(abbreviation):
    gate = answer_gate.AnswerGate("Where?", _chunks(), "about_me")
    assert gate.push(f"I work in {abbreviation} teams") == ""
    assert gate.push(" there. And") == f"I work in {abbreviation} teams there. "


def test_a_personal_project_is_never_placed_in_a_job():
    true = "I know Python. I used it at Google, and I use it to power basel.engineering."
    assert check_answer("Python at work?", _chunks(), true) == true
    answer = "I used Python at Google. At Microsoft, I used Python to power basel.engineering."
    assert check_answer("Python at work?", _chunks(), answer).strip() == "I used Python at Google."


def test_nothing_is_said_about_employers():
    for question in ("do you know python", "Have you used Python at work?", "React at Google?"):
        assert tech_hint(question, _chunks()) == ""


def test_an_experience_and_role_question_gets_both_halves():
    hint = tech_hint("Tell me about your experience with AWS and your role at Microsoft", _chunks())
    assert ONLY_AWS in hint and "No, but" not in hint
    assert "Then answer the rest of the question, about my work at Microsoft." in hint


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
        ("How much AWS experience do you have?", False),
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
            # A retrieved list that lacks it proves nothing, so the code denies nothing.
            "Yes, I know Python.",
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
            "I've used AWS only in my personal projects, never for an employer. Python is on my "
            "list of skills.",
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
    assert {20, 22} <= set(java) and java[-1] == 20 and len(java) == len(set(java)) == 8
    # An employer's file names Java, so the skills list would only suggest one more job.
    assert 21 not in java
    # The skills chunk says where it was used; the project slot stays nearest the question.
    aws = await ids("Have you used AWS at work?")
    assert 32 in aws and aws[-1] == 31
    # Named by a project write-up only: still retrieved, so it is not "not in my memory".
    assert 40 in await ids("Do you know Rust?")


def test_prompt_version():
    assert ask._PROMPT_VERSION == "v36"

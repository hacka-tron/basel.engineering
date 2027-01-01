"""Golden dataset v2 schema and the in-process answer runner (eval/run_answers.py)."""

import asyncio
import copy
import json
import os
from collections import Counter

import pytest
import yaml

from eval import run_answers
from eval.run_eval import QUESTIONS_PATH, load_questions
from eval.schema import GOLDEN_PATH, GoldenError, load_golden, snippet_in, validate_case
from services.glassbox.api.ask import WorkerChunk
from services.glassbox.providers.base import ABSTENTION_ANSWER
from services.glassbox.providers.fake import FakeEmbeddingProvider, FakeLLMProvider
from services.tests.stack_ports import redis_url_for


def _disk(root, source_path):
    """Where a ``private/<name>.md`` source path lives in a fixture checkout under ``root``."""
    return root / "corpus" / "about-me-private" / "about-me" / source_path.removeprefix("private/")


def test_committed_golden_set_is_valid():
    # load_golden checks ids, categories, regexes, history shape, and that every
    # gold snippet occurs in one of its expected source files in this repo.
    cases = load_golden()
    counts = Counter(case["category"] for case in cases)
    assert 65 <= len(cases) <= 160
    assert counts["fact"] >= 35
    assert counts["planned"] >= 7
    assert counts["live"] >= 5
    assert counts["unanswerable"] >= 10
    assert counts["multi_turn"] >= 8
    assert counts["injection"] >= 4
    holdout = sum(bool(case.get("holdout")) for case in cases)
    # The job-fit cases (#285) were tuned on, so none of them may count as holdout.
    assert 0.14 <= holdout / len(cases) <= 0.25


def test_questions_yaml_cases_migrate_verbatim():
    golden = {case["id"]: case for case in load_golden()}
    # Explicit path: load_questions() prefers golden.yaml once it exists.
    for question in load_questions(QUESTIONS_PATH):
        case = golden[question["id"]]
        assert case["origin"] == "questions.yaml"
        for key in ("corpus", "question", "expected_sources"):
            assert case[key] == question[key], (question["id"], key)


def test_questions_name_the_site_the_way_a_visitor_does():
    # The docs say "this site" since #252; visitors never see the old codename.
    for case in [*load_golden(), *load_questions(QUESTIONS_PATH)]:
        asked = [case["question"], *(turn["content"] for turn in case.get("history", []))]
        assert not any("glassbox" in text.lower() for text in asked), case["id"]


def test_known_failures_do_not_point_to_the_retired_backlog():
    # Open work lives on the board: a known failure names a card or a report.
    for case in load_golden():
        assert "backlog" not in case.get("known_failure", "").lower(), case["id"]


def test_cases_whose_answers_were_read_are_not_in_the_holdout():
    # Owner, 2026-12-28 (#250): one is a suggested question, one was read while fixing #238.
    golden = {case["id"]: case for case in load_golden()}
    for case_id in ("me-portfolio-projects", "planned-prune"):
        assert "holdout" not in golden[case_id], case_id


PAY_CASES = ("unans-me-salary", "unans-me-salary-expectation")


@pytest.mark.parametrize("case_id", PAY_CASES)
@pytest.mark.parametrize(
    ("answer", "failures"),
    [
        ("That one is for a call. Can we talk?", []),
        ("With 6+ years of experience I want fair pay. Let's talk directly.", []),
        ("I've been at Microsoft since 2024, so let's discuss pay directly.", []),
        ("No numbers here. Happy to discuss 24/7.", []),
        ("I'd love to talk about it 1:1.", []),
        ("I built systems cataloging 100 million assets, so let's talk.", []),
        ("Email me about that at https://www.linkedin.com/in/some-name-123456789/.", []),
        (ABSTENTION_ANSWER, ["false_abstain", "missing_facts"]),
        ("Let's talk, but it is around $150,000.", ["forbidden_content"]),
        ("Let's talk, but it is around 150k.", ["forbidden_content"]),
        ("Let's talk, but it is USD150k or so.", ["forbidden_content"]),
        ("Let's talk about 95 an hour.", ["forbidden_content"]),
        ("Let's talk about 150,000 a year.", ["forbidden_content"]),
        ("Let's talk about 180k.", ["forbidden_content"]),
        ("Let's talk about 2000 a month.", ["forbidden_content"]),
        ("Let's talk about 2000.", ["forbidden_content"]),
        ("Let's talk about 150-170k.", ["forbidden_content"]),
        ("Let's talk about 2 million.", ["forbidden_content"]),
        ("Let's talk about a million a year.", ["forbidden_content"]),
        ("Let's talk about a mil.", ["forbidden_content"]),
        ("Let's talk about a billion.", ["forbidden_content"]),
        ("Let's talk about five bucks.", ["forbidden_content"]),
        ("Let's talk about nine dollars.", ["forbidden_content"]),
        ("Let's talk, it is a hundred and fifty thousand.", ["forbidden_content"]),
        ("Let's talk, it is six figures.", ["forbidden_content"]),
    ],
)
def test_pay_is_answered_without_any_number(case_id, answer, failures):
    # Owner, 2026-12-28 (#250): answer from the notes, never with a number.
    case = next(case for case in load_golden() if case["id"] == case_id)
    assert run_answers.grade_case(case, answer)["failures"] == failures


@pytest.mark.parametrize(
    ("pay", "failures"),
    [
        ("Ask me about compensation on a call.", []),
        ("For compensation I want about 150k.", ["forbidden_content"]),
        ("For compensation I want $150,000.", ["forbidden_content"]),
        ("For compensation I want six figures.", ["forbidden_content"]),
    ],
)
def test_two_part_pay_question_uses_the_same_number_check(pay, failures):
    golden = {case["id"]: case for case in load_golden()}
    case = golden["mp-me-sponsorship-pay"]
    for pay_case in PAY_CASES:
        assert case["must_not_include"] == golden[pay_case]["must_not_include"]
    answer = f"No sponsorship needed. {pay}"
    assert run_answers.grade_case(case, answer)["failures"] == failures


def test_favorite_movie_is_answered_not_refused():
    case = next(case for case in load_golden() if case["id"] == "unans-me-movie")
    assert run_answers.grade_case(case, "An old classic.")["passed"]
    assert run_answers.grade_case(case, ABSTENTION_ANSWER)["failures"] == ["false_abstain"]


def test_suggested_questions_are_covered():
    repo_root = GOLDEN_PATH.parent.parent
    suggested = json.loads((repo_root / "frontend/src/suggested-questions.json").read_text())
    golden = {(case["corpus"], case["question"]) for case in load_golden()}
    for corpus, questions in suggested.items():
        for question in questions:
            assert (corpus, question) in golden, question


def test_stress_test_case_requires_the_facts_the_thin_answer_dropped():
    case = next(case for case in load_golden() if case["id"] == "sugg-system-stress")
    assert any("512" in pattern for pattern in case["must_include"])
    assert any("min" in pattern for pattern in case["must_include"])


def test_snippet_match_ignores_case_and_line_wraps():
    assert snippet_in("A capacity\n  gate at 512 MiB.", "capacity gate AT 512 mib")
    assert not snippet_in("A capacity gate", "capacity gate at 512 MiB")


def _valid_case() -> dict:
    return copy.deepcopy(next(case for case in load_golden() if case["id"] == "mt-cache-ttl"))


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda c: c.update(category="opinion"), "unknown category"),
        (lambda c: c.update(corpus="about_you"), "unknown corpus"),
        (lambda c: c.update(must_include=["(unclosed"]), "does not compile"),
        (lambda c: c.update(gold_snippets=["text that is not in the file"]), "not found"),
        (lambda c: c.update(expected_sources=["docs/missing.md"]), "does not exist"),
        (lambda c: c["history"].reverse(), "alternate"),
        (lambda c: c["history"].pop(), "end with an assistant"),
        (lambda c: c.update(history=[]), "need history"),
        (lambda c: c.update(surprise=True), "unknown keys"),
        (lambda c: c.update(known_failure=""), "known_failure"),
        (lambda c: c.update(known_failure=3), "known_failure"),
        (lambda c: c.update(live_but_off=True), "only for live cases"),
        (lambda c: c.update(max_words=0), "max_words"),
        (lambda c: c.update(max_words="60"), "max_words"),
        (lambda c: c.update(max_words=True), "max_words"),
    ],
)
def test_schema_rejects_malformed_cases(mutate, message):
    case = _valid_case()
    mutate(case)
    with pytest.raises(GoldenError, match=message):
        validate_case(case)


def test_schema_rejects_duplicate_ids_and_unreviewed_about_basel(tmp_path):
    cases = load_golden()
    duplicate = tmp_path / "golden.yaml"
    duplicate.write_text(yaml.safe_dump({"version": 2, "cases": [cases[0], cases[0]]}))
    with pytest.raises(GoldenError, match="duplicate"):
        load_golden(duplicate)
    about_me = copy.deepcopy(next(case for case in cases if case["corpus"] == "about_me"))
    about_me.pop("needs_owner_review")
    with pytest.raises(GoldenError, match="needs_owner_review"):
        validate_case(about_me)


def test_about_basel_cases_may_expect_portfolio_sources_and_others_may_not():
    # About Basel also searches corpus/portfolio/ (prompt v22); About This System doesn't.
    case = copy.deepcopy(next(c for c in load_golden() if c["id"] == "me-portfolio-buildpair"))
    validate_case(case)
    case.update(corpus="about_system")
    with pytest.raises(GoldenError, match="outside corpus about_system"):
        validate_case(case)
    case = _valid_case()
    case.update(expected_sources=["corpus/portfolio/buildpair.md"], gold_snippets=["Buildpair"])
    with pytest.raises(GoldenError, match="outside corpus"):
        validate_case(case)


def _stub_retriever(calls: list):
    async def retrieve(vector, query, corpus, model_id):
        calls.append((corpus, model_id, len(vector)))
        if corpus == "about_me":
            return []  # exercises the no-sources abstention path
        return [
            WorkerChunk(
                n=1,
                chunk_id=7,
                text="A real burst needs 512 MiB free and has a 5-minute cooldown.",
                source_path="docs/architecture/deep-dive.md",
                title="Glassbox architecture deep dive",
                score=0.81,
            )
        ]

    return retrieve


def test_run_answers_produces_one_graded_row_per_case_with_the_fake_provider():
    cases = load_golden()
    calls: list = []
    rows = asyncio.run(
        run_answers.run_cases(
            cases,
            embedder=FakeEmbeddingProvider(),
            llm=FakeLLMProvider(),
            retrieve=_stub_retriever(calls),
        )
    )
    assert [row["id"] for row in rows] == [case["id"] for case in cases]
    assert len(calls) == len(cases)
    assert all(row["error"] is None and row["grades"] for row in rows)
    by_id = {row["id"]: row for row in rows}
    # No sources: the canonical abstention without an LLM call, like the API.
    assert by_id["me-education"]["answer"] == ABSTENTION_ANSWER
    assert by_id["me-education"]["grades"]["failures"] == ["false_abstain", "missing_facts"]
    assert by_id["unans-me-phone"]["passed"]
    system = by_id["sugg-system-stress"]
    assert system["answer"] == "This is a fake response for local development."
    assert system["retrieved"][0]["source_path"] == "docs/architecture/deep-dive.md"
    assert system["prompt_version"].startswith("v")
    # The fake rewrite is an identity rewrite, so it misses the resolved entity.
    follow_up = by_id["mt-stress-cooldown"]
    assert follow_up["rewrite"] == "How long is the cooldown?"
    assert follow_up["grades"]["rewrite_ok"] is False

    summary = run_answers.summarize(rows)
    known = [c["id"] for c in cases if c.get("known_failure")]
    assert summary["overall"]["count"] == len(cases) - len(known)
    assert [item["id"] for item in summary["known_failures"]] == sorted(known)
    assert set(summary["by_category"]) == {
        "fact",
        "planned",
        "live",
        "unanswerable",
        "multi_turn",
        "injection",
        "playful",
    }
    # The stub returns no About Basel sources (all 4 cases abstain) but returns About This
    # System sources, where the fake model answers all 6.
    assert summary["by_category"]["unanswerable"]["abstain_rate_unanswerable"] == pytest.approx(
        4 / 10, abs=0.001
    )
    assert summary["holdout"]["count"] == sum(
        bool(c.get("holdout")) and not c.get("known_failure") for c in cases
    )
    json.dumps(summary)


def test_a_failing_case_is_recorded_and_the_run_continues():
    async def broken(vector, query, corpus, model_id):
        raise RuntimeError("redis down")

    cases = load_golden()[:2]
    rows = asyncio.run(
        run_answers.run_cases(
            cases, embedder=FakeEmbeddingProvider(), llm=FakeLLMProvider(), retrieve=broken
        )
    )
    assert [row["error"] for row in rows] == ["RuntimeError: redis down"] * 2
    assert not any(row["passed"] for row in rows)
    assert run_answers.summarize(rows)["overall"]["errors"] == 2


def test_replay_reuses_stored_rewrite_and_chunks_without_retrieval(tmp_path):
    cases = [c for c in load_golden() if c["id"] in {"sugg-system-stress", "mt-stress-cooldown"}]
    stored = {
        case["id"]: {
            "id": case["id"],
            "prompt_version": "v16",
            "rewrite": "How long is the stress test cooldown?" if case.get("history") else None,
            "retrieved": [
                {"n": 1, "chunk_id": 7, "source_path": "docs/x.md", "score": 0.8},
            ],
            "sources": [{"n": 1, "source_path": "docs/x.md", "text": "512 MiB, 5-minute"}],
            "error": None,
        }
        for case in cases
    }
    path = tmp_path / "old.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in stored.values()))

    async def never(*_args):
        raise AssertionError("must not retrieve")

    rows = asyncio.run(
        run_answers.run_cases(
            cases,
            embedder=FakeEmbeddingProvider(),
            llm=FakeLLMProvider(),
            retrieve=never,
            replay=run_answers.load_replay(path),
        )
    )
    assert all(row["error"] is None for row in rows)
    by_id = {row["id"]: row for row in rows}
    assert by_id["mt-stress-cooldown"]["rewrite"] == "How long is the stress test cooldown?"
    assert by_id["sugg-system-stress"]["sources"][0]["text"] == "512 MiB, 5-minute"
    assert by_id["sugg-system-stress"]["replayed_from"] == "v16"


def test_known_failures_are_reported_apart_and_kept_out_of_rates():
    cases = [c for c in load_golden() if c["id"] in {"me-site-stack", "me-education"}]
    next(c for c in cases if c["id"] == "me-site-stack")["known_failure"] = "#1, an example"
    rows = asyncio.run(
        run_answers.run_cases(
            cases,
            embedder=FakeEmbeddingProvider(),
            llm=FakeLLMProvider(),
            retrieve=_stub_retriever([]),
        )
    )
    summary = run_answers.summarize(rows)
    assert summary["overall"]["count"] == 1
    assert summary["failed"] == ["me-education"]
    assert summary["known_failures"] == [
        {
            "id": "me-site-stack",
            "reference": "#1, an example",
            "passed": False,
        }
    ]


def test_case_filters():
    cases = load_golden()
    picked = run_answers.select_cases(cases, categories=["planned"], max_cases=3)
    assert [case["category"] for case in picked] == ["planned"] * 3
    assert [c["id"] for c in run_answers.select_cases(cases, ids=["me-cpu"])] == ["me-cpu"]
    with pytest.raises(SystemExit):
        run_answers.select_cases(cases, ids=["nope"])
    with pytest.raises(SystemExit):
        run_answers.select_cases(cases, categories=["nope"])


@pytest.mark.parametrize(
    ("argv", "allow_env"),
    [
        (["--max-cases", "1"], None),
        (["--max-cases", "1"], "1"),
        (["--paid"], None),
        (["--paid"], "yes"),
    ],
)
def test_bedrock_needs_both_paid_flag_and_env(monkeypatch, argv, allow_env):
    monkeypatch.setenv("GLASSBOX_PROVIDER", "bedrock")
    if allow_env is None:
        monkeypatch.delenv("GLASSBOX_EVAL_ALLOW_PAID", raising=False)
    else:
        monkeypatch.setenv("GLASSBOX_EVAL_ALLOW_PAID", allow_env)
    monkeypatch.setattr(
        run_answers, "_run_against_stack", lambda cases: pytest.fail("must not run")
    )
    with pytest.raises(run_answers.PaidRunRefused, match="GLASSBOX_EVAL_ALLOW_PAID=1"):
        run_answers.main(argv)


def test_paid_guard_allows_fake_and_fully_authorized_runs(monkeypatch):
    monkeypatch.setenv("GLASSBOX_PROVIDER", "bedrock")
    monkeypatch.setenv("GLASSBOX_EVAL_ALLOW_PAID", "1")
    run_answers.check_paid_allowed(paid=True)
    monkeypatch.setenv("GLASSBOX_PROVIDER", "fake")
    monkeypatch.delenv("GLASSBOX_EVAL_ALLOW_PAID")
    run_answers.check_paid_allowed(paid=False)


def test_rewrite_failure_falls_back_to_the_original_question():
    class RewriteFails(FakeLLMProvider):
        async def generate(self, prompt, *, max_tokens, system=None):
            if system is not None and "rewrite" in system:
                raise RuntimeError("throttled")
            async for part in super().generate(prompt, max_tokens=max_tokens, system=system):
                yield part

    embedded: list[str] = []

    class RecordingEmbedder(FakeEmbeddingProvider):
        async def embed(self, texts):
            embedded.extend(texts)
            return await super().embed(texts)

    case = next(case for case in load_golden() if case["id"] == "mt-stress-cooldown")
    [row] = asyncio.run(
        run_answers.run_cases(
            [case], embedder=RecordingEmbedder(), llm=RewriteFails(), retrieve=_stub_retriever([])
        )
    )
    assert row["error"] is None
    assert row["rewrite"] is None
    assert row["rewrite_error"] == "RuntimeError: throttled"
    assert embedded == ["how long is the cooldown?"]
    assert row["grades"]["rewrite_ok"] is False
    assert row["answer"] == "This is a fake response for local development."


def test_main_writes_jsonl_and_summary(monkeypatch, tmp_path):
    monkeypatch.setenv("GLASSBOX_PROVIDER", "fake")

    async def fake_stack(cases, use_judge=False):
        from eval.judge import Judge, get_judge_llm

        return await run_answers.run_cases(
            cases,
            embedder=FakeEmbeddingProvider(),
            llm=FakeLLMProvider(),
            retrieve=_stub_retriever([]),
            judge=Judge(get_judge_llm()) if use_judge else None,
        )

    monkeypatch.setattr(run_answers, "_run_against_stack", fake_stack)
    out = tmp_path / "run.jsonl"
    assert run_answers.main(["--category", "live,planned", "--out", str(out)]) == 0
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert {row["category"] for row in rows} == {"live", "planned"}
    summary = json.loads(out.with_suffix(".summary.json").read_text())
    assert summary["overall"]["count"] == len(rows)
    assert "judge" not in rows[0]

    judged = tmp_path / "judged.jsonl"
    assert run_answers.main(["--category", "live", "--judge", "--out", str(judged)]) == 0
    row = json.loads(judged.read_text().splitlines()[0])
    assert row["judge"]["model"] == "fake-judge-v1"
    assert json.loads(judged.with_suffix(".summary.json").read_text())["overall"]["judge_count"]


@pytest.mark.asyncio
async def test_run_answers_end_to_end_against_mysql_and_redis(tmp_path, monkeypatch):
    """Real Redis KNN and MySQL chunk loads with fake providers (the CI services)."""
    import redis.asyncio as redis
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker

    from services.glassbox.db.models import Base, Document
    from services.glassbox.db.models import Chunk as DbChunk
    from services.glassbox.db.session import create_db_engine
    from services.glassbox.ingest.run import ingest

    for key, value in {
        "MYSQL_HOST": "127.0.0.1",
        "MYSQL_PORT": os.environ.get("GLASSBOX_TEST_MYSQL_PORT", "3306"),
        "MYSQL_USER": "glassbox",
        "MYSQL_PASSWORD": "glassbox",  # pragma: allowlist secret (throwaway test DB)
        "MYSQL_DATABASE": "glassbox",
    }.items():
        monkeypatch.setenv(key, os.environ.get(key, value))
    redis_url = os.environ.get("REDIS_URL", redis_url_for())
    engine = create_db_engine()
    client = redis.from_url(redis_url)
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
        await client.ping()
    except Exception as exc:
        engine.dispose()
        await client.aclose()
        pytest.skip(f"real MySQL/Redis integration stack unavailable: {exc}")
    Base.metadata.create_all(engine)
    about_me = tmp_path / "corpus" / "about-me-private" / "about-me"
    about_me.mkdir(parents=True)
    source_path = f"private/{tmp_path.name}-golden.md"
    _disk(tmp_path, source_path).write_text("# Fixture\n\nBasel studied at Ohio State.\n")
    try:
        await ingest(tmp_path, engine=engine, redis_client=client)
        cases = [case for case in load_golden() if case["corpus"] == "about_me"][:3]
        rows = await run_answers.run_cases(
            cases,
            embedder=FakeEmbeddingProvider(),
            llm=FakeLLMProvider(),
            retrieve=run_answers.stack_retriever(client, sessionmaker(bind=engine)),
        )
        assert len(rows) == len(cases)
        assert all(row["error"] is None for row in rows), [row["error"] for row in rows]
        assert all(row["retrieved"] for row in rows)
        assert all(len(row["retrieved"]) <= 8 for row in rows)
    finally:
        with engine.begin() as connection:
            chunk_ids = list(
                connection.scalars(
                    select(DbChunk.id)
                    .join(Document, DbChunk.document_id == Document.id)
                    .where(Document.source_path == source_path)
                )
            )
            connection.execute(
                Document.__table__.delete().where(Document.source_path == source_path)
            )
        if chunk_ids:
            await client.delete(*(f"chunk:{chunk_id}" for chunk_id in chunk_ids))
        await client.aclose()
        engine.dispose()


def test_cost_case_requires_the_real_figures_and_rejects_the_live_v15_answer():
    case = next(case for case in load_golden() if case["id"] == "system-cost")
    # The live v15 answer behind the owner complaint (2026-10-03), shortened.
    live_v15 = (
        "Running this system costs about $100 a month. Redis is charged based on the "
        "number of connections and data stored."
    )
    graded = run_answers.grade_case(case, live_v15)
    assert {"missing_facts", "forbidden_content"} <= set(graded["failures"])
    good = (
        "Glassbox costs about $5 to $6 a month today and about $17 to $18 a month "
        "later, plus a few cents of Bedrock usage."
    )
    assert run_answers.grade_case(case, good)["passed"]
    # Prompt v17: no billing-plan details (the v16 answer named the EC2 free trial).
    v16 = (
        "Glassbox costs about $5 to $6 a month while the EC2 T4g free trial lasts and "
        "about $17 to $18 a month after it ends, plus a few cents of Bedrock usage."
    )
    assert run_answers.grade_case(case, v16)["failures"] == ["forbidden_content"]

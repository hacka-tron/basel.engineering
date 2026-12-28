"""The visitor question set, its scorer and the live audit script (card #237)."""

import http.client
import json
import subprocess
from collections import Counter

import pytest

from eval import ask_live
from eval.visitor import (
    VisitorError,
    answer_hash,
    jargon_terms,
    load_labels,
    load_questions,
    load_verdicts,
    main,
    report,
    score_answer,
    score_rows,
    summarize,
    visitor_cases,
)
from services.glassbox.providers.base import ABSTENTION_ANSWER

QUESTIONS = load_questions()
WORK = {"id": "w", "group": "recruiter", "corpus": "about_me", "split": "dev", "question": "Hi?"}
SITE = WORK | {"id": "s", "group": "casual", "corpus": "about_system", "split": "holdout"}


def test_question_set_has_both_groups_and_a_held_out_third():
    assert len(QUESTIONS) >= 100
    groups = Counter(item["group"] for item in QUESTIONS)
    assert min(groups["recruiter"], groups["casual"]) >= 40
    for group, total in groups.items():
        held = sum(i["group"] == group and i["split"] == "holdout" for i in QUESTIONS)
        assert held >= total / 4
    assert sum(item["split"] == "holdout" for item in QUESTIONS) >= len(QUESTIONS) / 3
    texts = [item["question"].casefold() for item in QUESTIONS]
    assert len(set(texts)) == len(texts)


def test_jargon_counts_only_words_the_visitor_did_not_use():
    answer = "I run it on Kubernetes with Redis and Redis Streams."
    assert jargon_terms("what is this", answer) == ["kubernetes", "redis"]
    assert jargon_terms("why Kubernetes?", answer) == ["redis"]
    assert jargon_terms("hi", "I like storage and rags.") == []


def test_score_answer():
    score = score_answer(WORK, "I'm a backend engineer and I run k3s.")
    assert score == {"words": 8, "abstained": False, "jargon": ["k3s"], "first_person": True}
    assert score_answer(WORK | {"technical": True}, "I run k3s.")["jargon"] == []
    assert score_answer(WORK, ABSTENTION_ANSWER)["abstained"]
    assert not score_answer(WORK, "Basel says I should answer.")["first_person"]
    assert not score_answer(WORK, "It is a website, i.e. disk I/O.")["first_person"]
    assert not score_answer(SITE, "Basel built it. He told me.")["first_person"]


def test_giving_up_does_not_count_as_a_short_first_person_answer():
    long = "I " + "really " * 39
    rows = [{"id": "w", "answer": ABSTENTION_ANSWER}, {"id": "s", "answer": long}]
    overall = report(score_rows([WORK, SITE], rows))["overall"]
    assert (overall["asked"], overall["abstained"], overall["answered"]) == (2, 1, 1)
    assert (overall["words_median"], overall["first_person"]) == (40, 1)


def verdict(answer, **changes):
    return {"answer_hash": answer_hash(answer), "wrong_claims": [], "responsive": True} | {
        "voice": True,
        **changes,
    }


def test_report_counts_per_group_and_split():
    rows = [{"id": "w", "answer": ABSTENTION_ANSWER}, {"id": "s", "answer": "I built it."}]
    labels = {"w": {"expect": "answer"}, "s": {"expect": "explain"}}
    verdicts = {"s": verdict("I built it.", wrong_claims=["a", "b"], voice=False)}
    result = report(score_rows([WORK, SITE], rows, labels, verdicts))
    assert result["overall"]["asked"] == 2
    assert result["groups"]["recruiter"]["wrong_abstain"] == 1
    casual = result["holdout"]["casual"]
    assert (casual["judged"], casual["wrong_claims"], casual["voice_ok"]) == (1, 2, 0)
    assert result["tuning"]["casual"]["questions"] == 0


def test_saying_i_do_not_know_is_right_when_there_is_nothing_to_say():
    rows = [{"id": "w", "answer": ABSTENTION_ANSWER}]
    (score,) = score_rows([WORK], rows, {"w": {"expect": "gap"}})
    assert score["abstained"] and not score["wrong_abstain"]


def test_unasked_questions_are_counted_but_not_scored():
    result = report(score_rows([WORK, SITE], [{"id": "w", "answer": "I am."}]))
    assert (result["overall"]["questions"], result["overall"]["asked"]) == (2, 1)


@pytest.mark.parametrize(
    "rows, verdicts",
    [
        ([{"id": "w", "answer": "new"}], {"w": verdict("old")}),
        ([], {"w": verdict("old")}),
        ([{"id": "w", "answer": "a"}, {"id": "w", "answer": "b"}], None),
        ([{"id": "nope", "answer": "a"}], None),
    ],
)
def test_mismatched_files_are_refused(rows, verdicts):
    with pytest.raises(VisitorError):
        score_rows([WORK], rows, None, verdicts)


def test_labels_must_cover_every_question(tmp_path):
    path = tmp_path / "labels.yaml"
    path.write_text("labels:\n  w: {expect: chat}\n")
    assert load_labels(path, [WORK])["w"]["expect"] == "chat"
    with pytest.raises(VisitorError):
        load_labels(path, [WORK, SITE])
    path.write_text("labels:\n  w: {expect: maybe}\n")
    with pytest.raises(VisitorError):
        load_labels(path, [WORK])


def test_an_incomplete_verdict_is_refused(tmp_path):
    path = tmp_path / "verdicts.jsonl"
    path.write_text(json.dumps({"id": "w", "answer_hash": "x", "wrong_claims": []}) + "\n")
    with pytest.raises(VisitorError):
        load_verdicts(path)


def test_report_never_prints_or_stores_answer_text(tmp_path, capsys):
    secret = "I keep a zebra in the garage."
    answers, out = tmp_path / "answers.jsonl", tmp_path / "out.json"
    answers.write_text(json.dumps({"id": QUESTIONS[0]["id"], "answer": secret}) + "\n")
    assert main(["report", str(answers), "--name", "test", "--out", str(out)]) == 0
    assert json.loads(out.read_text())["overall"]["asked"] == 1
    assert "zebra" not in capsys.readouterr().out + out.read_text()


# --------------------------------------------------------------------- live audit


def live(tmp_path, questions, asker, **options):
    waits = []
    result = ask_live.run(
        questions,
        tmp_path / "out.jsonl",
        asker=asker,
        sleep=waits.append,
        ledger=tmp_path / "ledger.json",
        today=options.pop("today", lambda: "2026-12-28"),
        **options,
    )
    return result, waits


def many(count):
    return [WORK | {"id": f"q{n}"} for n in range(count)]


def test_live_audit_stays_under_the_daily_limit_and_resumes_next_day(tmp_path):
    asked = []

    def asker(question, corpus):
        asked.append(question)
        return {"answer": "ok"}

    # Asking for more than the owner allows does not raise the limit.
    result, waits = live(tmp_path, many(70), asker, limit=500)
    assert len(asked) == ask_live.DAILY_LIMIT < 60
    assert result == {"asked": 59, "left": 11, "stopped": "daily limit"}
    assert waits == [ask_live.WAIT_S] * 59
    assert live(tmp_path, many(70), asker)[0]["asked"] == 0
    assert live(tmp_path, many(70), asker, today=lambda: "2026-12-29")[0]["asked"] == 11
    ids = [json.loads(line)["id"] for line in (tmp_path / "out.jsonl").read_text().splitlines()]
    assert ids == [f"q{n}" for n in range(70)]


def test_live_audit_waits_out_a_release_and_counts_every_try(tmp_path):
    replies = [ask_live.LiveError("down"), ConnectionError("down"), {"answer": "ok"}]

    def asker(question, corpus):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    result, waits = live(tmp_path, many(1), asker)
    assert result["asked"] == 1
    assert waits == [20.0, 7.0, 60.0, 7.0]
    assert json.loads((tmp_path / "ledger.json").read_text()) == {"2026-12-28": 3}


def test_live_audit_gives_up_and_records_nothing(tmp_path):
    def asker(question, corpus):
        raise ask_live.LiveError("down")

    result, _ = live(tmp_path, many(3), asker)
    assert result == {"asked": 0, "left": 3, "stopped": "down"}
    assert not (tmp_path / "out.jsonl").exists()


def test_parse_stream():
    done = b'data: {"mode": "full", "answer_cache": "miss", "total_ms": 5}'
    tokens = [b"event: token", b'data: {"text": "I "}', b"", b'data: {"text": "am."}']
    parsed = ask_live.parse_stream([*tokens, b"event: done", done])
    assert parsed == {"answer": "I am.", "mode": "full", "cache": "miss", "ms": 5}
    with pytest.raises(ask_live.LiveError):
        ask_live.parse_stream(tokens)
    with pytest.raises(ask_live.LiveError):
        ask_live.parse_stream([b"event: error", b'data: {"code": "budget"}'])
    with pytest.raises(ask_live.LiveError):
        ask_live.parse_stream([b"event: done", done.replace(b"full", b"retrieval_only")])


def test_answers_cannot_be_written_where_git_would_commit_them(tmp_path):
    assert ask_live.could_be_committed(ask_live.REPO_ROOT / "eval" / "baselines" / "live.jsonl")
    assert not ask_live.could_be_committed(ask_live.REPO_ROOT / "eval" / "runs" / "live.jsonl")
    assert not ask_live.could_be_committed(tmp_path / "live.jsonl")
    for name, refused in (("basel.engineering", True), ("basel.engineering-docs", False)):
        checkout = tmp_path / name
        subprocess.run(["git", "init", "-q", str(checkout)], check=True)
        url = f"https://github.com/someone/{name}.git"
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "origin", url], check=True)
        assert ask_live.could_be_committed(checkout / "live.jsonl") is refused


def test_a_damaged_count_stops_the_audit(tmp_path):
    ledger = tmp_path / "ledger.json"
    ledger.write_text("")
    with pytest.raises(ValueError):
        ask_live.spend(ledger, "2026-12-28", 59)


def test_a_broken_stream_is_retried(tmp_path):
    replies = [http.client.IncompleteRead(b""), KeyError("text"), {"answer": "ok"}]

    def asker(question, corpus):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    assert live(tmp_path, many(1), asker)[0]["asked"] == 1


def test_visitor_cases_keep_the_holdout_apart():
    tuning, held = visitor_cases(holdout=False), visitor_cases(holdout=True)
    assert {case["id"] for case in tuning} | {case["id"] for case in held} == {
        item["id"] for item in QUESTIONS
    }
    assert not {case["id"] for case in tuning} & {case["id"] for case in held}
    assert all(case["holdout"] for case in held)


@pytest.mark.parametrize(
    ("answer", "nudged"),
    [
        ("That's one for a call. Ask me about my projects instead.", True),
        ("Email me and we'll talk.", True),
        ("I'm a bit of a perfectionist.", False),
        (ABSTENTION_ANSWER, False),
        ("That one is better over the phone.", True),
        ("Give me a call.", True),
        ("Let's set up a call.", True),
        ("Best saved for a video call.", True),
        ("I'd love to cover that in a call.", True),
        ("Ask me by call or at me@example.com.", True),
        ("Let's talk on a call. " + "word " * 24, True),
        ("Let's talk on a call. " + "word " * 25, False),
        ("I have been on-call before and handled it well.", False),
        ("I was on call weekly and never missed a page.", False),
        ("I missed a deadline once, I call it my worst week.", False),
        ("I never make a call without data.", False),
        ("Follow @someone on X.", False),
    ],
)
def test_a_personal_interview_question_wants_a_short_nudge(answer, nudged):
    (score,) = score_rows([WORK], [{"id": "w", "answer": answer}], {"w": {"expect": "nudge"}})
    assert score["nudged"] is nudged
    assert score["wrong_abstain"] is (answer == ABSTENTION_ANSWER)
    summary = summarize([score])
    assert (summary["nudge_expected"], summary["nudged"]) == (1, int(nudged))

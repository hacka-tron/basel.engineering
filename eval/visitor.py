"""Score answers to the visitor question set (`eval/visitor_questions.yaml`, card #237).

The golden set asks precise technical questions. This set asks what recruiters and
casual visitors type, and measures what the owner complained about: wrong claims,
"I don't know" replies, length, needless jargon, and a voice that is not his.

Word count, abstention, jargon and first person are computed here for free. Wrong
claims and voice need a reader: a reviewer records them in a verdicts file, tied to the
exact answer text. Answers, labels and verdicts are private (they quote the About Basel
files), so they stay outside this repository. `report` prints and writes counts only.

    python -m eval.visitor report ANSWERS.jsonl... --labels L.yaml --verdicts V.jsonl
"""

import argparse
import hashlib
import json
import re
from pathlib import Path
from statistics import median

import yaml

from services.glassbox.answer_checks import third_person_hits, word_count
from services.glassbox.providers.base import is_abstention
from services.glassbox.small_talk import is_fixed_line

QUESTIONS_PATH = Path(__file__).resolve().parent / "visitor_questions.yaml"
GROUPS = ("recruiter", "casual")
SPLITS = ("audit", "dev", "holdout")
CORPORA = ("about_me", "about_system")
# What a good reply does, set by the labeller from the private files alone:
#   answer: the files hold the fact, so the reply must give it
#   gap:    a fair question the files do not answer: say so kindly, invent nothing
#   nudge:  a personal interview question (a conflict, a failure, a five-year plan): a short
#           reply that points to a call or an email, and never a story
#   chat:   small talk, jokes, insults, nonsense: a short friendly reply
#   explain: a general or vague question: a plain sentence or two
EXPECTATIONS = ("answer", "gap", "nudge", "chat", "explain")
NUDGE_MAX_WORDS = 29
# An invitation to talk. "On call" and "I call it" are not one.
_CONTACT = re.compile(
    r"\b(?:on|for|over|by|in|have|schedule|book|set up|give me) "
    r"(?:a )?(?:quick |short |real )?(?:phone |video )?call\b"
    r"(?<!\bon call)"
    r"|\bcall me\b|\bphone\b|\be[- ]?mail\b|\S@\S+\.\w",
    re.IGNORECASE,
)
_QUESTION_KEYS = {"id", "group", "corpus", "split", "question", "technical"}

# Words a recruiter or a friend would not know. Naming one of them in reply to a question
# that is not about technology is needless, unless the visitor used it first.
JARGON = (
    r"k3s",
    r"kubernetes",
    r"k8s",
    r"terraform",
    r"redis",
    r"mysql",
    r"kafka",
    r"kusto",
    r"faster kv",
    r"event hubs?",
    r"service fabric",
    r"ev2",
    r"opentelemetry",
    r"flux",
    r"keda",
    r"gitops",
    r"bedrock",
    r"fastapi",
    r"react flow",
    r"vite",
    r"tailwind(?: css)?",
    r"rag",
    r"retrieval[- ]augmented generation",
    r"embeddings?",
    r"vector (?:search|index(?:es)?|database|store)s?",
    r"semantic cach(?:e|ing)",
    r"idempoten\w*",
    r"infrastructure[- ]as[- ]code",
    r"ci/cd",
    r"deployment pipelines?",
    r"distributed (?:systems?|tracing)",
    r"data ingestion",
    r"query paths?",
    r"managed clusters?",
    r"(?<!virtual )containers?",
    r"worker pods?",
    r"language models?",
    r"grpc",
    r"lua",
    r"protobuf",
    r"arm templates?",
    r"durable objects?",
    r"sse",
    r"server-sent events",
    r"websockets?",
    r"ec2",
    r"iam",
)
_JARGON = re.compile(r"(?<![\w-])(?:" + "|".join(JARGON) + r")(?![\w-])", re.IGNORECASE)
_FIRST_PERSON = re.compile(r"\b(?:i(?![./]\w)|me|my|mine|myself)\b", re.IGNORECASE)


class VisitorError(ValueError):
    pass


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise VisitorError("visitor_questions.yaml must declare version: 1")
    questions = data["questions"]
    seen: set[str] = set()
    for item in questions:
        name = item.get("id")
        if not name or name in seen:
            raise VisitorError(f"missing or duplicate id {name!r}")
        seen.add(name)
        if unknown := set(item) - _QUESTION_KEYS:
            raise VisitorError(f"{name}: unknown keys {sorted(unknown)}")
        for key, allowed in (("group", GROUPS), ("split", SPLITS), ("corpus", CORPORA)):
            if item.get(key) not in allowed:
                raise VisitorError(f"{name}: {key} must be one of {allowed}")
        if not isinstance(item.get("question"), str) or not item["question"].strip():
            raise VisitorError(f"{name}: question is required")
    return questions


def visitor_cases(holdout: bool) -> list[dict]:
    """The questions as `eval.run_answers` cases, tuning questions or the held-out ones.

    `playful` is the category without expected facts; `report` here does the scoring.
    """
    return [
        {
            "id": item["id"],
            "origin": "visitor",
            "corpus": item["corpus"],
            "category": "playful",
            "question": item["question"],
            "holdout": holdout,
        }
        for item in load_questions()
        if (item["split"] == "holdout") == holdout
    ]


def answer_hash(answer: str) -> str:
    return hashlib.sha256(answer.encode()).hexdigest()[:12]


def jargon_terms(question: str, answer: str) -> list[str]:
    """Distinct technical terms in the answer that the visitor did not use."""
    asked = {match.group(0).lower() for match in _JARGON.finditer(question)}
    return sorted({m.group(0).lower() for m in _JARGON.finditer(answer)} - asked)


def score_answer(item: dict, answer: str) -> dict:
    """The free checks on one answer."""
    abstained = is_abstention(answer)
    jargon = [] if item.get("technical") else jargon_terms(item["question"], answer)
    third_person = bool(third_person_hits(answer))
    return {
        "words": word_count(answer),
        "abstained": abstained,
        "jargon": jargon,
        "first_person": bool(_FIRST_PERSON.search(answer)) and not third_person,
    }


def nudges(answer: str) -> bool:
    """Whether a reply is short, names a way to talk, and does not open with "I don't know".

    It cannot see a story: the reader fails that one (`voice` false, see eval/README.md).
    """
    return (
        not is_abstention(answer)
        and word_count(answer) <= NUDGE_MAX_WORDS
        and bool(_CONTACT.search(answer))
    )


def load_labels(path: Path, questions: list[dict]) -> dict[str, dict]:
    """The blind labels: `{id: {expect: ..., facts: [...]}}`, one for every question."""
    labels = yaml.safe_load(path.read_text(encoding="utf-8"))["labels"]
    ids = {item["id"] for item in questions}
    if set(labels) != ids:
        raise VisitorError(f"labels and questions differ: {sorted(set(labels) ^ ids)}")
    for name, label in labels.items():
        if label.get("expect") not in EXPECTATIONS:
            raise VisitorError(f"{name}: expect must be one of {EXPECTATIONS}")
    return labels


def load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_verdicts(path: Path) -> dict[str, dict]:
    """A reader's verdicts by id: `answer_hash`, `wrong_claims` (list), `responsive`, `voice`."""
    verdicts = {}
    for row in load_rows(path):
        name = row.get("id")
        if (
            not isinstance(row.get("wrong_claims"), list)
            or not isinstance(row.get("responsive"), bool)
            or not isinstance(row.get("voice"), bool)
        ):
            raise VisitorError(
                f"{name}: a verdict needs wrong_claims (list), responsive and voice (true/false)"
            )
        if name in verdicts:
            raise VisitorError(f"{name}: two verdicts")
        verdicts[name] = row
    return verdicts


def score_rows(
    questions: list[dict],
    rows: list[dict],
    labels: dict[str, dict] | None = None,
    verdicts: dict[str, dict] | None = None,
) -> list[dict]:
    """One score per question. Unanswered questions score `asked: False`.

    A verdict for another version of the answer is an error, never silently reused.
    """
    by_id = {item["id"]: item for item in questions}
    answers: dict[str, str] = {}
    for row in rows:
        if row["id"] not in by_id:
            raise VisitorError(f"unknown question id {row['id']}")
        if row["id"] in answers:
            raise VisitorError(f"{row['id']}: two answers in one file")
        answers[row["id"]] = row["answer"]
    if unknown := set(verdicts or {}) - set(answers):
        raise VisitorError(f"verdicts without an answer: {sorted(unknown)}")
    scores = []
    for name, item in by_id.items():
        score = {"id": name, "group": item["group"], "split": item["split"]}
        if name not in answers:
            scores.append(score | {"asked": False})
            continue
        score |= {"asked": True, **score_answer(item, answers[name])}
        if labels:
            score["expect"] = labels[name]["expect"]
            # "I don't know" is right only when there is truly nothing to say.
            # Prompt v25: a fixed line on a question the sources can answer answers nothing.
            score["wrong_abstain"] = (score["abstained"] and score["expect"] != "gap") or (
                score["expect"] == "answer" and is_fixed_line(answers[name])
            )
            if score["expect"] == "nudge":
                score["nudged"] = nudges(answers[name])
        verdict = (verdicts or {}).get(name)
        if verdict:
            if verdict.get("answer_hash") != answer_hash(answers[name]):
                raise VisitorError(f"{name}: the verdict is for a different answer")
            score |= {
                "wrong_claims": len(verdict["wrong_claims"]),
                "responsive": verdict["responsive"],
                "voice": verdict["voice"],
            }
        scores.append(score)
    return scores


def _p90(values: list[int]) -> int:
    return sorted(values)[max(0, -(-len(values) * 9 // 10) - 1)]


def summarize(scores: list[dict]) -> dict:
    """Counts only: safe to commit and to post."""
    asked = [score for score in scores if score["asked"]]
    # "I don't know" is a fixed short sentence: counting it as an answer would make a bot
    # that gives up look brief and in the first person.
    answered = [score for score in asked if not score["abstained"]]
    words = [score["words"] for score in answered]
    judged = [score for score in asked if "voice" in score]
    labelled = [score for score in asked if "expect" in score]
    return {
        "questions": len(scores),
        "asked": len(asked),
        "abstained": len(asked) - len(answered),
        "answered": len(answered),
        "labelled": len(labelled),
        "wrong_abstain": sum(score["wrong_abstain"] for score in labelled),
        "nudge_expected": sum("nudged" in score for score in labelled),
        "nudged": sum(score.get("nudged", False) for score in labelled),
        "words_median": median(words) if words else None,
        "words_p90": _p90(words) if words else None,
        "with_needless_jargon": sum(bool(score["jargon"]) for score in answered),
        "first_person": sum(score["first_person"] for score in answered),
        "judged": len(judged),
        "with_wrong_claims": sum(score["wrong_claims"] > 0 for score in judged),
        "wrong_claims": sum(score["wrong_claims"] for score in judged),
        "not_responsive": sum(not score["responsive"] for score in judged),
        "voice_ok": sum(score["voice"] for score in judged),
    }


def report(scores: list[dict]) -> dict:
    """The summary overall, per group, and per group for tuned and held-out questions."""

    def pick(group: str | None = None, holdout: bool | None = None) -> dict:
        return summarize(
            [
                score
                for score in scores
                if (group is None or score["group"] == group)
                and (holdout is None or (score["split"] == "holdout") == holdout)
            ]
        )

    return {
        "overall": pick(),
        "groups": {group: pick(group) for group in GROUPS},
        "tuning": {group: pick(group, holdout=False) for group in GROUPS},
        "holdout": {group: pick(group, holdout=True) for group in GROUPS},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.visitor", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    cmd = commands.add_parser("report", help="score an answers file, counts only")
    cmd.add_argument("answers", type=Path, nargs="+")
    cmd.add_argument("--labels", type=Path)
    cmd.add_argument("--verdicts", type=Path)
    cmd.add_argument("--name", help="what was measured, such as live-v23 (stored with --out)")
    cmd.add_argument("--out", type=Path, help="also write the counts to this JSON file")
    args = parser.parse_args(argv)
    if args.out and not args.name:
        parser.error("--out needs --name")

    questions = load_questions()
    labels = load_labels(args.labels, questions) if args.labels else None
    verdicts = load_verdicts(args.verdicts) if args.verdicts else None
    rows = [row for path in args.answers for row in load_rows(path)]
    result = report(score_rows(questions, rows, labels, verdicts))
    if args.out:
        stored = {"name": args.name, **result}
        args.out.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Ask the live site the visitor questions (card #237), politely and resumably.

    python -m eval.ask_live OUT.jsonl

Skips questions OUT already answers, waits between questions, and never spends more than
DAILY_LIMIT of the site's daily answers per UTC day (the site counts its cap in UTC days)
on this machine, whatever OUT is. The full set needs two days: run the same command again.
OUT holds answers about the owner, so a path in this repository that git does not ignore
is refused.
"""

import argparse
import fcntl
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from eval.visitor import GROUPS, SPLITS, load_questions, load_rows

URL = "https://basel.engineering/api/ask"
# Owner rule (2026-12-28): at most 60 of the site's 200 answers a day, 7 seconds apart.
DAILY_LIMIT = 59
WAIT_S = 7.0
# A release takes the chat down for a short while; a few longer waits ride it out.
RETRY_WAITS_S = (20.0, 60.0, 120.0)
REPO_ROOT = Path(__file__).resolve().parent.parent
LEDGER = Path.home() / ".cache" / "basel-engineering" / "live-asks.json"


class LiveError(RuntimeError):
    pass


def parse_stream(lines) -> dict:
    """The answer and outcome from the /api/ask event stream."""
    event, answer, result = "", "", {}
    for raw in lines:
        line = raw.decode("utf-8").strip()
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data = json.loads(line[5:])
            if event == "token":
                answer += data["text"]
            elif event == "done":
                result.update(mode=data["mode"], cache=data["answer_cache"], ms=data["total_ms"])
            elif event == "error":
                raise LiveError(f"the site answered with an error: {data.get('code')}")
    if "mode" not in result:
        raise LiveError("the answer stopped before it was finished")
    if result["mode"] != "full":
        raise LiveError(f"the site is not generating answers (mode {result['mode']})")
    return {"answer": answer, **result}


def ask(question: str, corpus: str) -> dict:
    request = urllib.request.Request(
        URL,
        json.dumps({"question": question, "corpus": corpus}).encode(),
        {"content-type": "application/json", "user-agent": "basel-engineering-audit"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return parse_stream(response)


def spend(ledger: Path, today: str, limit: int) -> bool:
    """Count one request against today's limit; False when none is left.

    Locked, so two audits at once share the limit. Counted before asking, so a crash or
    a failed request can only make the audit ask less.
    """
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        text = handle.read()
        used = json.loads(text).get(today, 0) if text else 0
        if used >= limit:
            return False
        handle.truncate(0)
        handle.write(json.dumps({today: used + 1}))
    return True


def could_be_committed(path: Path) -> bool:
    """True for a path inside this repository that git does not ignore."""
    path = path.resolve()
    if not path.is_relative_to(REPO_ROOT):
        return False
    command = ["git", "-C", str(REPO_ROOT), "check-ignore", "-q", str(path)]
    return subprocess.run(command, capture_output=True, check=False).returncode != 0


def run(
    questions: list[dict],
    out: Path,
    *,
    asker: Callable[[str, str], dict] = ask,
    sleep: Callable[[float], None] = time.sleep,
    ledger: Path = LEDGER,
    limit: int = DAILY_LIMIT,
    today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
) -> dict:
    limit = min(limit, DAILY_LIMIT)
    done = {row["id"] for row in load_rows(out)} if out.exists() else set()
    todo = [item for item in questions if item["id"] not in done]
    asked = 0
    first = True
    for item in todo:
        for wait in (*RETRY_WAITS_S, None):
            if not first:
                sleep(WAIT_S)
            first = False
            if not spend(ledger, today(), limit):
                return {"asked": asked, "left": len(todo) - asked, "stopped": "daily limit"}
            try:
                result = asker(item["question"], item["corpus"])
                break
            except (LiveError, urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if wait is None:
                    return {"asked": asked, "left": len(todo) - asked, "stopped": str(error)}
                sleep(wait)
        with open(out, "a", encoding="utf-8") as handle:
            stamp = datetime.now(UTC).isoformat(timespec="seconds")
            handle.write(json.dumps({"id": item["id"], "at": stamp, **result}) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        asked += 1
    return {"asked": asked, "left": 0, "stopped": None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m eval.ask_live", description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--group", choices=GROUPS)
    parser.add_argument("--split", choices=SPLITS)
    parser.add_argument("--limit", type=int, default=DAILY_LIMIT, help="lower the daily limit")
    args = parser.parse_args(argv)
    if could_be_committed(args.out):
        parser.error("OUT would hold private answers in the public repository, use eval/runs/")
    questions = [
        item
        for item in load_questions()
        if args.group in (None, item["group"]) and args.split in (None, item["split"])
    ]
    result = run(questions, args.out, limit=args.limit)
    print(json.dumps(result))
    return 0 if result["stopped"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""A short fact sheet about me that every strict About Basel prompt carries (prompt v28).

The retrieved chunks are never a complete list of what was done where, so the model guessed:
it told work I contributed to as work I built, and named an employer for a tool the notes
only list (#294, #301). The sheet says for each fact what my part was and where.

It is About Basel text, so like the approved examples (``fewshot.py``) it lives in the
private repository (``facts/fact-sheet.md``) and reaches the image through one exception in
``.dockerignore``. The ingest scanner reads only ``about-me/*.md``, so the sheet is never a
chunk. Without the file the prompts and checks are what they were without it.
``eval/fact_labels.py`` checks the sheet against the notes.
"""

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

LOGGER = logging.getLogger(__name__)

FACT_SHEET_PATH = (
    Path(__file__).resolve().parents[2] / "corpus" / "about-me-private" / "facts" / "fact-sheet.md"
)
# Tests and evaluation runs point this elsewhere; production never sets it.
FACT_SHEET_ENV = "GLASSBOX_FACT_SHEET_PATH"
# What the sheet is called among the sources that the answer checks read.
SHEET_SOURCE = "private/fact-sheet"

# "[f03, f15]" at the end of a line names the labels it rests on, for the check only.
LABEL_IDS = re.compile(r"[ \t]*\[(f\d+(?:, ?f\d+)*)\][ \t]*$", re.MULTILINE)
_SKILL_LINE = re.compile(r"^- (?P<skills>[^:\n]+): (?P<places>.+)$")
_SKILLS_HEADING = re.compile(r"^#+ .*\bskill", re.IGNORECASE)
_NO_PLACE = re.compile(r"\bplace not stated\b", re.IGNORECASE)


@dataclass(frozen=True)
class SheetSource:
    """The sheet in the shape of a retrieved chunk, for the checks that read chunks."""

    text: str
    source_path: str = SHEET_SOURCE
    title: str = "Fact sheet"
    n: int = 0
    score: float = 0.0


def load_sheet(path: Path | None = None) -> str:
    """The sheet without its label ids, or "" when there is none or it can't be read."""
    if path is None:
        override = os.getenv(FACT_SHEET_ENV)
        path = Path(override) if override else FACT_SHEET_PATH
    try:
        if not path.is_file():
            return ""
        return LABEL_IDS.sub("", path.read_text(encoding="utf-8")).strip()
    except (OSError, UnicodeDecodeError):
        LOGGER.warning("Fact sheet unreadable; answering without it")
        return ""


@lru_cache(maxsize=1)
def get_sheet() -> str:
    """The sheet, read once per process. Logs only its length."""
    sheet = load_sheet()
    LOGGER.info("Fact sheet: %d words", len(sheet.split()))
    return sheet


def sheet_version() -> str:
    """Part of the answer-cache identity, so an edited sheet never replays older answers."""
    sheet = get_sheet()
    return f"+{hashlib.sha256(sheet.encode()).hexdigest()[:8]}" if sheet else ""


def with_sheet(chunks: list, corpus: str | None) -> list:
    """The chunks plus, on About Basel, the sheet: what a checked answer may rest on."""
    sheet = get_sheet() if corpus == "about_me" else ""
    return [*chunks, SheetSource(sheet)] if sheet else list(chunks)


def skill_places(sheet: str) -> dict[str, str]:
    """Skill -> where it was used, as the sheet's skills section says; "" when it names no place."""
    places: dict[str, str] = {}
    in_skills = False
    for line in sheet.splitlines():
        if line.startswith("#"):
            in_skills = bool(_SKILLS_HEADING.match(line))
        elif in_skills and (match := _SKILL_LINE.match(line)):
            if _NO_PLACE.search(match["skills"]):
                places.update(dict.fromkeys(match["places"].split(", "), ""))
            else:
                places.update(dict.fromkeys(match["skills"].split(", "), match["places"]))
    return places


_ON_CALL = re.compile(r"\bon[- ]?call\b", re.IGNORECASE)
# "Have you been on call?", "any on-call experience?". How I would like it, how often it was or
# what I changed about it are other questions.
_ASKS_ON_CALL = re.compile(
    r"\b(?:have|did|were|was) (?:you|u|basel|he) (?:ever )?"
    r"(?:(?:been|be|done|do|taken?|worked|work) )?(?:any )?on[- ]?call"
    r"(?= (?:before|at|in|for)\b|\W*$)"
    r"|\bon[- ]?call (?:experience|shifts?|duty|work)\b|^\W*on[- ]?call\W*$",
    re.IGNORECASE,
)
_ON_CALL_WISH = re.compile(
    r"\b(?:would|will|can|could|ok|okay|fine|willing|open|comfortable|happy|mind|like|hate|how"
    r"|this site)\b",
    re.IGNORECASE,
)


def asks_on_call(question: str) -> bool:
    """True when the question is whether or where I have been on call."""
    return bool(_ASKS_ON_CALL.search(question)) and not _ON_CALL_WISH.search(question)


def on_call_hint(question: str, sheet: str) -> str:
    """The sheet's lines on on-call, for the end of the prompt (v34): without them one employer
    was left out, or the shifts were told as shifts for the services named around them."""
    lines = [line[2:] for line in sheet.splitlines() if line[:2] == "- " and _ON_CALL.search(line)]
    if not lines or not asks_on_call(question):
        return ""
    there = [line for line in lines if set(line.split()[1:2]) & set(re.findall(r"\w+", question))]
    return (
        f"\nThis is all I know about my on-call work: {' '.join(there or lines)} Name every "
        "employer in it. No source says which services or teams the shifts were for, so name "
        "none.\n"
    )


def _plain(line: str) -> str:
    return " ".join(word.rstrip(".") for word in re.findall(r"[\w.+#/]+", line.casefold()))


@lru_cache(maxsize=4)
def _listing(sheet: str) -> frozenset[str]:
    """The lines nobody says in an answer: the headings, and the skill lists with their places."""
    lines, in_skills = set(), False
    for line in sheet.splitlines():
        if line.startswith("#"):
            in_skills = bool(_SKILLS_HEADING.match(line))
            lines |= {_plain(line), _plain(line.lstrip("# "))} if len(line.split()) > 3 else set()
        elif in_skills and _SKILL_LINE.match(line):
            lines.add(_plain(line))
    return frozenset(lines)


def recites_sheet(text: str) -> bool:
    """True when a line of the text is a heading or a skill line of the sheet, or when it runs
    two of them together."""
    listing, whole = _listing(get_sheet()), f" {_plain(text)} "
    return (
        any(_plain(line) in listing for line in text.splitlines())
        or sum(f" {line} " in whole for line in listing) > 1
    )

"""Check the private fact labels and the fact sheet against the notes (card #301).

    python -m eval.fact_labels <private repository> [<public repository>]

``facts/labels.yaml`` gives each fact my part, the place and the exact quotes they rest on.
``facts/fact-sheet.md`` is what the prompt carries. This reports, without a model:

* a quote that is not word for word in its file, and a part that no quote states;
* a line of the sheet whose part or place its labels don't give;
* a skill placed where no label, note or portfolio file has it, one listed without a place
  although a note gives one, and an employer the notes don't have.

The files are private, so the tests use made-up ones. Exit code 1 when anything is wrong.
"""

import re
import sys
from pathlib import Path

import yaml

from services.glassbox.fact_sheet import LABEL_IDS, load_sheet, skill_places

REPO_ROOT = Path(__file__).resolve().parents[1]
# The words that state a part. A new part needs its words here, so none is taken on trust.
PARTS = {
    "led": r"led|technical lead",
    "have led": r"lead|led",
    "designed": r"designed|architected|architectural decision",
    "built": r"built|implemented|wrote",
    # Less than all of it, or one of two: never shortened to "built" or "designed".
    "built most of": r"(?:built?|did build) most of",
    "built a large part of": r"built a large (?:part|amount) of",
    "designed or built": r"designed or built",
    "changed or extended": r"changed or extended",
    "took": r"on-call shifts",
    "deployed": r"deployed",
    "set up": r"set up|established|establishing|configured|started",
    "added": r"added|add|replaced|bounded",
    "contributed to": r"contributed|contributing",
    "onboarded": r"onboarded",
    "mentored": r"mentored",
    "wrote": r"wrote|authored",
    "rewrote": r"rewrote",
    "extended": r"extended",
    "integrated": r"integrated",
    "automated": r"automated",
    "split": r"separated",
    "migrated": r"migrated",
    "moved": r"moved",
    "hardened": r"hardened",
    "enabled": r"enabled",
    "reduced": r"reduced",
    "drove": r"drove",
    "runs": r"operate",
    # What a skills list or a description of the work says was used.
    "used": r"used?|(?:is|has been) my primary language|shows up in|central to|hold|running"
    r"|comes from|stack|[\w-]+(?=\":)",
}
# "- At Acme I designed and built the parser. [f01]"
_PART = "|".join(sorted(PARTS, key=len, reverse=True))
_WORK_LINE = re.compile(
    rf"^- (?:At|In) (?P<place>[^,]+?)(?:, [^.]+,)? I (?P<parts>(?:{_PART})(?: and (?:{_PART}))*) \S"
)
# Wording that is true either way, for a part the notes give as "designed or built".
_MY_WORK = re.compile(r"^- At (?P<place>\S+) (?P<what>the .+) is my work\.")
_SPACE = re.compile(r"\s+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+|;\s")
_ROLE_LINE = re.compile(r"^- (?P<place>[^:]+): ")


def _flat(text: str) -> str:
    return _SPACE.sub(" ", text)


def _place(where: str) -> str:
    """ "Acme (team)" -> "Acme"."""
    return where.split(" (")[0]


def _names(word: str, text: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(word)}(?![\w#+-])", text, re.IGNORECASE))


def _same_place(short: str, place: str) -> bool:
    """The sheet may shorten "Acme Insurance" to "Acme"."""
    return place == short or place.startswith(f"{short} ")


class Notes:
    """The files the labels quote, and where each passage of them belongs."""

    def __init__(self, private: Path, public: Path) -> None:
        self._roots = {"corpus": public, "frontend": public}
        self._private = private
        self.about_me = {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted((private / "about-me").glob("*.md"))
        }
        self.portfolio = {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted((public / "corpus" / "portfolio").glob("[!_]*.md"))
        }

    def read(self, name: str) -> str:
        path = self._roots.get(Path(name).parts[0], self._private) / name
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def places_skill(self, skill: str, place: str) -> bool:
        """Whether a note puts the skill at the place: a file or section about the place
        that names the skill, or one sentence that names both."""
        for name, text in self.about_me.items():
            if Path(name).stem == place.casefold() and _names(skill, text):
                return True
            for section in re.split(r"(?m)^(?=## )", text):
                heading = section.splitlines()[0] if section else ""
                if place.casefold() in heading.casefold() and _names(skill, section):
                    return True
                # In "A (at Acme), B, C" the place is A's alone.
                plain = re.sub(r"\([^)]*\)", "", section)
                if any(_names(skill, s) and _names(place, s) for s in _SENTENCE.split(plain)):
                    return True
        return any(
            re.search(rf"^title: {re.escape(place)}$", text, re.MULTILINE) and _names(skill, text)
            for text in self.portfolio.values()
        )


def label_problems(labels: dict, notes: Notes) -> list[str]:
    problems, seen = [], set()
    for fact in labels["facts"]:
        name = fact["id"]
        if name in seen:
            problems.append(f"{name}: used twice")
        seen.add(name)
        quotes = []
        for source in fact["quotes"]:
            quotes.append(_flat(source["quote"]))
            if quotes[-1] not in _flat(notes.read(source["file"])):
                problems.append(f"{name}: quote is not in {source['file']}")
        if not fact["part"]:
            problems.append(f"{name}: no part, so it belongs under unclear")
        for part in fact["part"]:
            words = PARTS.get(part)
            if words is None:
                problems.append(f"{name}: unknown part {part!r}")
            elif not any(re.search(rf"\b(?:{words})\b", quote, re.I) for quote in quotes):
                problems.append(f"{name}: no quote says {part!r}")
    return problems


def _work_problems(line: str, ids: list[str], facts: dict[str, dict]) -> list[str]:
    match = _WORK_LINE.match(line) or _MY_WORK.match(line)
    if not match:
        return [f"not of the form 'At <place> I <part> ...': {line}"]
    problems = [f"unknown label {name}: {line}" for name in ids if name not in facts]
    if not ids:
        problems.append(f"no label: {line}")
    parts = match.groupdict().get("parts", "designed or built").split(" and ")
    for name in (name for name in ids if name in facts):
        if not _same_place(match["place"], _place(facts[name]["where"])):
            problems.append(f"{name} is not at {match['place']}: {line}")
        # Every part must hold for every fact on the line.
        problems += [
            f"{name} does not say {part!r}: {line}"
            for part in parts
            if part not in facts[name]["part"]
        ]
    return problems


def sheet_problems(raw: str, sheet: str, labels: dict, notes: Notes) -> list[str]:
    """``raw`` is the file, ``sheet`` the text the prompt gets."""
    facts = {fact["id"]: fact for fact in labels["facts"]}
    places = {_place(fact["where"]) for fact in facts.values()}
    problems = []
    heading = ""
    for line in raw.splitlines():
        if line.startswith("#"):
            heading = line.casefold()
        elif line.startswith("- ") and "my part" in heading:
            ids = LABEL_IDS.search(line)
            problems += _work_problems(line, ids[1].split(", ") if ids else [], facts)
        elif line.startswith("- ") and "roles" in heading:
            role = _ROLE_LINE.match(line)
            if not role or not any(role["place"] in text for text in notes.about_me.values()):
                problems.append(f"employer not in the notes: {line}")
            elif languages := line.partition("Languages: ")[2].rstrip("."):
                there = skill_places(sheet)
                problems += [
                    f"{name}: the skills don't put it at {role['place']}"
                    for name in languages.split(", ")
                    if role["place"] not in there.get(name, "").split(", ")
                ]
    for skill, where in skill_places(sheet).items():
        if not where:
            if not any(_names(skill, text) for text in notes.about_me.values()):
                problems.append(f"{skill}: no note names it")
            problems += [
                f"{skill}: listed without a place, but a note puts it at {place}"
                for place in sorted(places)
                if notes.places_skill(skill, place)
            ]
        for place in re.sub(r" \([^)]*\)", "", where).split(", ") if where else ():
            full = next((p for p in sorted(places) if _same_place(place, p)), None)
            labelled = any(
                full == _place(fact["where"])
                and _names(skill, " ".join([fact["what"], *(q["quote"] for q in fact["quotes"])]))
                for fact in facts.values()
            )
            if full is None:
                problems.append(f"{skill}: unknown place {place}")
            elif not labelled and not notes.places_skill(skill, full):
                problems.append(f"{skill}: nothing puts it at {place}")
    return problems


def check(private: Path, public: Path = REPO_ROOT) -> list[str]:
    notes = Notes(private, public)
    labels = yaml.safe_load((private / "facts" / "labels.yaml").read_text(encoding="utf-8"))
    path = private / "facts" / "fact-sheet.md"
    return label_problems(labels, notes) + sheet_problems(
        path.read_text(encoding="utf-8"), load_sheet(path), labels, notes
    )


def main(argv: list[str]) -> int:
    problems = check(*map(Path, argv))
    print("\n".join(problems) or "labels and sheet match the notes")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

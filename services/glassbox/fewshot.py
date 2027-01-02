"""Owner-approved few-shot examples for the answer prompts (prompt v18).

The owner signed off a set of example answers (BACKLOG "Next up" item 2). They are
About Basel text, so they live in the private About Basel repo
(`examples/approved-answers.yaml`), never in this public one. The release image
carries that file at `corpus/about-me-private/examples/approved-answers.yaml`
(.dockerignore lets in only it and the `about-me/` Markdown); the ingest scanner
reads only `about-me/*.md`, so the examples are never indexed as corpus.

Each prompt takes a few examples, chosen by id (`STRICT_EXAMPLE_IDS`,
`CASUAL_EXAMPLE_IDS`); any approved item can be listed. A listed id that is
missing is replaced by the remaining `few_shot: true` items of the same route
(casual = the "Casual & personal" category), so a renamed id still yields a full
set. Without the file (CI, local development, a build without the
private repo) or with an unusable one, the prompts use the v17 placeholder
examples, which carry no About Basel facts.

The approved answers are the owner's exact wording: they are used verbatim, never
paraphrased.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import yaml

from services.glassbox.identity import every_sentence_matches
from services.glassbox.invitation import BEST_WORK, PITCH, wants_one_sentence
from services.glassbox.question_parts import CONTRACT_TERMS

LOGGER = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
APPROVED_EXAMPLES_PATH = (
    REPO_ROOT / "corpus" / "about-me-private" / "examples" / "approved-answers.yaml"
)
# Tests point this at a synthetic fixture; production never sets it.
APPROVED_EXAMPLES_ENV = "GLASSBOX_APPROVED_EXAMPLES_PATH"

# The strict prompt (work, skills, this system) gets four of the owner's answer
# shapes: a work-only tech answer, a production "No, but..." answer, an impact
# answer, and a light, honest deflection (why leaving), which since 2026-12-28 names
# no employer (#280). Left out on purpose:
# - the two-sided tech answer (work and a personal project): on the v18 fresh index
#   any two-sided example made Nova Lite invent a work side for a personal project
#   and misattribute a metric, in both runs (the v17 Gotcha); two-sided answers come
#   from the dual-experience rule instead;
# - the freelance answer: the longest one, it pushed list-like system answers to
#   copy whole sources (one follow-ups answer went from 20 to 406 words); the
#   freelance question is answered from the corpus, which has the same wording.
# (Ablations, 2026-10-04/05.)
#
# v19 sign-off round 3: the personal-project Kubernetes answer, right after the
# production one, but only for a question that names Kubernetes (STRICT_EXAMPLE_TOPICS).
# Without it, "Have you worked with / used Kubernetes?" copied the nearest example:
# the work-only Kafka answer's employer ("Yes, I've used Kubernetes in production. At
# <Company>...", an invented claim) or the production answer's wording. Placed before
# the production example it cost "Kubernetes in production?" its "No"; in every strict
# prompt it made "Terraform?" answer from the "learning right now" section instead of
# the project (0/6, against 6/6 without it). Stored-retrieval ablations, 2026-10-05.
STRICT_EXAMPLE_IDS = (
    "rec-tech-kafka",
    "rec-tech-k8s-prod",
    "rec-tech-kubernetes",
    "rec-impact-1",
    "rec-adv-employer",
)
# Examples used only when the question matches the pattern (case-insensitive).
# v20: the pay answer joins pay questions only (now the one of card #241, with _PAY).
# "What do you make at <Company>?" was read as what I build there (a list of systems, 2/2
# replays); with the pay answer next to the question it answers the pay deflection (4/4),
# and "Kubernetes in production?" keeps its "No" because other questions never see it.
STRICT_EXAMPLE_TOPICS = {
    "rec-tech-kubernetes": r"\b(kubernetes|k8s|k3s)\b",
    # v24: "AWS in production?" copied this answer's purpose, which is true of Kubernetes
    # only (9 of 10 model runs), so a work question about anything else goes without it.
    # v33: nor does any other one. "Have you used <a tool no source names>?" copied it as well.
    "rec-tech-k8s-prod": r"\b(kubernetes|k8s|k3s)\b",
}
# The casual prompt gets four fun answers. Favorite color and favorite food are
# deliberately left out, so the eval can check that unseen casual questions take
# the approved tone without copying an example. v19: the favorite-show answer
# replaces the combined "movie or anime" one (owner, 2026-10-05: one topic per
# answer; a show question was answered with the movie).
CASUAL_EXAMPLE_IDS = (
    "rec-fun-lightmode",
    "rec-fun-coffee",
    "rec-fun-show",
    "rec-casual-fun",
)
CASUAL_CATEGORY = "Casual & personal"
# Prompt v19: playful replies to flirty or off-topic personal questions ("Do you love
# me?"), added to the casual prompt only for those questions (api/ask.py
# playful_question). Their own category, so they never fill the strict or casual
# sets; any `few_shot: true` item of the category fills a short set.
PLAYFUL_EXAMPLE_IDS = ("rec-playful-love", "rec-playful-marry")
PLAYFUL_CATEGORY = "Playful & off-topic"
# Not an example: the line the code sends when a visitor asks whether the latest role is
# still on (recent_role.py).
RECENT_ROLE_ID = "rec-is-that-your-job-today"

# Review r1: not "rate limit(er)" or "make ... in your free time"; also "What's your pay?" and
# "How much are you paid?".
_PAY = (
    r"\b(salary|salaries|compensation|earnings|pay range|get paid|are you paid"
    r"|hourly rate|day rate)\b"
    r"|\byour (pay|rate)\b(?!\s*limit)"
    r"|^(?!.*\bfree time\b).*\b(what|how much) do you (make|earn)\b"
)
_KNOWS = (
    r"(?:(?:do|does|have|has|did) (?:you|u|basel) (?:ever |actually )?"
    r"(?:know|knew|use|used|have|worked with|work with|done)(?: any)?|any)"
)
_AI = r"(?:ai|artificial intelligence)(?: tools)?"
_AWS = r"(?:aws|amazon web services)"
_SITE = r"(?:this|the|your|it)(?: (?:web ?site|site|page|thing|chat ?bot|chat|bot))?"
# The whole casual question: "... when the cache misses" or "... so fast" is a technical one.
_ANSWERS = (
    r"(?:answer(?: (?:me|people|visitors|(?:a |my |the |our |peoples )?questions?))?"
    r"|come up with (?:(?:an|the|its|your|ur|these|those|all the) )?(?:answers?|replies))"
)
_PROJECT = r"(?:(?:personal|side) )?project"
_WHICH_PROJECT = rf"(?:what|which)(?: (?:one )?of (?:your|ur|basels))? {_PROJECT}s?"
_AT_WORK = r"(?: (?:in prod(?:uction)?|at work|professionally|in a professional setting))?"


@dataclass(frozen=True)
class Voice:
    """When an answer in the owner's voice (card #241) is used, by the visitor's question."""

    # The whole message asks this, however it is worded: the approved answer is the answer.
    same: str
    # An example of tone for questions this finds anywhere (None: only for ``same``). None is
    # in every prompt: with three of them there, Nova Lite gave an employer a list of tools
    # that belong to personal projects, and with the site answer in every About This System
    # prompt it told a planned feature as built (stored-retrieval runs, 2026-12-29).
    near: str | None = None
    corpus: str = "about_me"


VOICE_EXAMPLES = {
    "rec-tell-me-about-yourself": Voice(
        r"(?:(?:can|could) (?:you|u) )?(?:tell (?:me|us) (?:a (?:little|bit|little bit) )?about "
        r"(?:yourself|you|u|basel)|introduce yourself|describe yourself)",
        r"\babout yourself\b|\bkind of engineer\b",
    ),
    "rec-whats-your-current-role": Voice(
        r"(?:what(?:s| is| was)|tell me about) (?:your|ur|basels) "
        r"(?:day |(?:current|latest|last|most recent|present) )?"
        r"(?:job|role|position|title|job title|occupation|profession)(?: at microsoft)?"
        r"|what (?:do|does) (?:you|u|basel) (?:currently )?do(?: for (?:a living|work))?"
        r"|where (?:do|does) (?:you|u|basel) (?:currently )?work(?: right)?"
        r"|who(?:s| is) (?:your|ur|basels) (?:(?:current|latest|most recent|present) )?employer"
        r"|(?:who|(?:what|which) (?:company|employer)) (?:do|does) (?:you|u|he|basel) "
        r"(?:currently )?work (?:for|at)"
    ),
    "rec-why-should-we-hire-you": Voice(
        r"why should (?:we|i|anyone|someone|a company) (?:hire|pick|choose) (?:you|u|basel)"
        r"|why (?:hire|pick) (?:you|u|basel)|what makes (?:you|u) (?:a good candidate|stand out)",
        r"\bstrengths?\b|\bbring to\b",
    ),
    "rec-do-you-have-experience-with-ai": Voice(
        rf"{_KNOWS} (?:experience (?:with|in|using) )?{_AI}{_AT_WORK}"
        rf"|(?:do (?:you|u) have |any )?{_AI} experience"
        rf"|what(?:s| is) (?:your|basels) experience with {_AI}",
        r"\bmachine learning\b|\bllms?\b",
    ),
    "rec-do-you-know-java-and-spring-boot": Voice(
        rf"(?:{_KNOWS} (?:experience (?:with|in|using) )?)?java (?:and|or) spring(?: ?boot)?"
        r"(?: experience)?"
    ),
    "rec-have-you-used-aws-in-production": Voice(
        rf"(?:{_KNOWS} (?:experience (?:with|in|using) )?)?{_AWS}{_AT_WORK}"
        rf"|(?:do (?:you|u) have |any )?(?:production |professional )?{_AWS} experience{_AT_WORK}"
    ),
    "rec-what-are-your-salary-expectations": Voice(
        r"(?:what(?:s| is| are) )?your (?:expected )?(?:salary|compensation|pay) "
        r"(?:expectations?|requirements?|range)|(?:any )?salary expectations?"
        r"|what(?:s| is) your expected (?:salary|compensation|pay)"
        r"|(?:how much(?: salary| money| pay)?|what (?:salary|money|pay)) (?:do|would) (?:you|u) "
        r"(?:want|expect)(?: to (?:make|earn|be paid))?"
        r"|what (?:do|would) (?:you|u) (?:want|expect) to (?:make|earn|be paid)",
        _PAY,
    ),
    "rec-logistics-freelance": Voice(CONTRACT_TERMS.pattern),
    # The sources name no city, so the model made one up from the latest employer (prompt v32).
    "rec-logistics-location": Voice(
        r"where(?: in the (?:us|usa|states|country|world))? (?:are|r|is) (?:you|u|basel) "
        r"(?:currently )?(?:located|based)"
        r"|(?:what(?:s| is) )?(?:your|ur|basels) (?:current )?location"
    ),
    # "proudest" alone took any project found (prompt v31). "... at work" is another question.
    "rec-fun-fav-project": Voice(
        rf"(?:ask me )?{_WHICH_PROJECT} (?:(?:are|r) (?:you|u)|im|i am|is basel) "
        r"(?:the )?(?:proudest|most proud) of"
        rf"|{_WHICH_PROJECT} is (?:your|ur|basels) favou?rite"
        rf"|(?:what(?:s| is)|tell (?:me|us) about) the {_PROJECT} "
        r"(?:(?:you|u)(?:re| are)|basel is) (?:the )?(?:proudest|most proud) of"
        rf"|(?:what(?:s| is)|which is|tell (?:me|us) about) (?:your|ur|basels) "
        rf"(?:favou?rite|proudest) {_PROJECT}"
        r"(?: (?:that )?(?:(?:you|u)(?:ve| have)|basel has) "
        r"(?:ever )?(?:worked on|built|done|made))?"
    ),
    "cas-how-does-this-website-work": Voice(
        rf"how (?:does|do) {_SITE} (?:actually |really )?"
        rf"(?:work|{_ANSWERS})"
        rf"|how do (?:you|u) (?:actually |really )?{_ANSWERS}"
        r"|(?:ask me )?how this (?:web ?site|site) works"
        r"|what happens (?:when|after|once|if) i (?:hit (?:send|enter)|press (?:send|enter)"
        r"|(?:ask|send|type)(?: (?:you|u|it))?(?: (?:a|my|the|this) (?:question|message)"
        r"| something)?)",
        corpus="about_system",
    ),
}
# The approved answer to each kind of open invitation (invitation.py), then others for a visitor
# who has read it already.
_MORE = ("rec-impact-2", "rec-impact-3")
INVITED = {PITCH: ("rec-why-should-we-hire-you", *_MORE), BEST_WORK: ("rec-impact-1", *_MORE)}
_LIMITS = {
    "strict": len(STRICT_EXAMPLE_IDS),
    "casual": len(CASUAL_EXAMPLE_IDS),
    "playful": len(PLAYFUL_EXAMPLE_IDS),
}
_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Example:
    question: str
    answer: str
    # A regex: the example is used only for questions it matches (None: always).
    topic: str | None = None

    def fits(self, question: str) -> bool:
        return self.topic is None or re.search(self.topic, question, re.IGNORECASE) is not None

    def line(self) -> str:
        return f"Q: {self.question} A: {self.answer}"


@dataclass(frozen=True)
class ExampleSet:
    # "approved" (loaded from the private file) or "placeholder" (v17's examples).
    source: str
    strict: tuple[Example, ...]
    casual: tuple[Example, ...]
    playful: tuple[Example, ...] = ()
    # By id of VOICE_EXAMPLES.
    voice: dict[str, Example] = field(default_factory=dict)
    # The line of RECENT_ROLE_ID.
    recent_role: str = ""
    # By id, those of INVITED.
    invited: dict[str, Example] = field(default_factory=dict)

    def own_answer(self, question: str, corpus: str | None) -> Example | None:
        """The approved answer to this very question, however it is worded, else None."""
        return next(
            (
                example
                for item_id, example in self.voice.items()
                if VOICE_EXAMPLES[item_id].corpus == corpus
                and every_sentence_matches(re.compile(VOICE_EXAMPLES[item_id].same), question)
            ),
            None,
        )

    def invited_answer(
        self, kind: str | None, question: str, said: Sequence[str] = ()
    ) -> Example | None:
        """The approved answer to an open invitation, one not yet ``said`` in the conversation
        if there is one. Asked for one sentence, it is the first: the pitch's has the number."""
        if not kind:
            return None
        short = wants_one_sentence(question)
        known = [self.invited[i] for i in INVITED[PITCH if short else kind] if i in self.invited]
        if short:
            known = [replace(e, answer=re.split(r"(?<=[.!?])\s", e.answer)[0]) for e in known]
        fresh = [e for e in known if not any(e.answer in text for text in said)]
        return next(iter(fresh or known), None)


EMPTY = ExampleSet(source="placeholder", strict=(), casual=())


def _clean(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = _WHITESPACE.sub(" ", value).strip()
    return text or None


def _items(data: object) -> list[dict]:
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def select_examples(data: object) -> ExampleSet:
    """Pick the strict and casual examples from the parsed approved-answers file."""
    # Every approved item can be listed by id (an explicit choice); only items marked
    # `few_shot: true` fill a set that is short of listed ids.
    approved: dict[str, tuple[str, Example, bool]] = {}
    for item in _items(data):
        question, answer = _clean(item.get("question")), _clean(item.get("answer"))
        if not question or not answer:
            continue
        if item.get("draft") is True:
            # v19 review: an answer awaiting the owner's sign-off never goes live.
            continue
        category = item.get("category")
        route = (
            "casual"
            if category == CASUAL_CATEGORY
            else "playful"
            if category == PLAYFUL_CATEGORY
            else "strict"
        )
        item_id = str(item.get("id"))
        approved[item_id] = (
            route,
            Example(question, answer, STRICT_EXAMPLE_TOPICS.get(item_id)),
            item.get("few_shot") is True,
        )

    def pick(route: str, ids: tuple[str, ...]) -> tuple[Example, ...]:
        chosen = [approved[i][1] for i in ids if i in approved]
        for item_id, (item_route, example, few_shot) in approved.items():
            if len(chosen) >= _LIMITS[route]:
                break
            if few_shot and item_route == route and item_id not in ids:
                chosen.append(example)
        return tuple(chosen[: _LIMITS[route]])

    strict, casual = pick("strict", STRICT_EXAMPLE_IDS), pick("casual", CASUAL_EXAMPLE_IDS)
    if not strict and not casual:
        return EMPTY
    playful = pick("playful", PLAYFUL_EXAMPLE_IDS)
    voice = {
        item_id: Example(example.question, example.answer, VOICE_EXAMPLES[item_id].near)
        for item_id, (_, example, _) in approved.items()
        if item_id in VOICE_EXAMPLES
    }
    recent = approved.get(RECENT_ROLE_ID)
    invited = {i: approved[i][1] for ids in INVITED.values() for i in ids if i in approved}
    return ExampleSet(
        "approved", strict, casual, playful, voice, recent[1].answer if recent else "", invited
    )


def load_examples(path: Path | None = None) -> ExampleSet:
    """Read and select the approved examples; the empty (placeholder) set on any problem."""
    if path is None:
        override = os.getenv(APPROVED_EXAMPLES_ENV)
        path = Path(override) if override else APPROVED_EXAMPLES_PATH
    try:
        if not path.is_file():
            return EMPTY
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        LOGGER.warning("Approved examples unreadable; using placeholder examples")
        return EMPTY
    return select_examples(data)


@lru_cache(maxsize=1)
def get_examples() -> ExampleSet:
    """The examples the answer prompts use, loaded once per process.

    The API loads them at startup (api/main.py lifespan); the eval loads them on
    first use. Logs only counts, never example text.
    """
    examples = load_examples()
    if not examples.recent_role:
        # A missing file or item is silent otherwise, and recent_role.py then does nothing.
        LOGGER.warning("Approved example %s is missing", RECENT_ROLE_ID)
    LOGGER.info(
        "Answer examples: %s (%d strict, %d casual, %d playful)",
        examples.source,
        len(examples.strict),
        len(examples.casual),
        len(examples.playful),
    )
    return examples

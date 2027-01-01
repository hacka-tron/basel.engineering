"""Hybrid retrieval over the Redis Search chunk index (RAG plan phase 8).

Two legs run against ``idx:chunks`` with the same corpus and model filters:

* **vector**: HNSW KNN on the question embedding (cosine);
* **lexical**: BM25 full-text search on the ``text`` field (the chunk text,
  headings included), with the question's terms OR-joined.

Their ranked lists are fused with reciprocal rank fusion (RRF), then a
per-document cap and the final size are applied. For About Basel technology
questions ("have you used Redis?") one slot goes to the best professional chunk
that names the technology and one to the best personal-project chunk that does
(:func:`dual_experience_slots`), so an answer can name both sides when the data has both.
"""

import logging
import math
import re
import struct
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from redis.exceptions import ResponseError

from services.glassbox.cache.answer import _model_tag
from services.glassbox.corpora import CORPORA, search_corpora
from services.glassbox.ingest.redis_index import INDEX_NAME, KINDS
from services.glassbox.role_fit import is_role_fit_question

LOGGER = logging.getLogger(__name__)
VECTOR_DIMENSIONS = 512


@dataclass(frozen=True)
class RetrievalConfig:
    """Production retrieval settings for one corpus (measured in the phase 8 report)."""

    top_k: int
    per_document_cap: int
    candidates: int = 20
    # RRF's usual k=60 flattens 20-candidate lists (1/61 vs 1/80); k=10 keeps the top
    # ranks decisive and measured best (About This System chunk recall@8 0.55 -> 0.625).
    rrf_k: int = 10
    lexical_weight: float = 1.0
    dual_experience: bool = False
    # The vector leg's best ``vector_anchor`` chunks are always kept (ordered by
    # fused score like the rest), so lexical noise can't push out a strong semantic hit.
    vector_anchor: int = 0
    # BM25 pool size; None means ``candidates``.
    lexical_candidates: int | None = None


# About Basel (prompt v19): about 85 one-topic chunks (one per section, about 70
# words each), 8 of them plus the dual-experience slots, no per-file cap (8 = top_k)
# and the vector leg's top 4 always kept. With the v18 cap of 2 per file a broad
# question ("What did you work on at YouTube?") lost the answering section of a
# file whose 2 slots were taken; on the same index chunk recall@8 went 0.90 -> 0.96
# and MRR 0.70 -> 0.71 (main's 19 merged chunks: 0.94 and 0.66), at about 560
# source words per prompt instead of about 2,500.
# About This System keeps 8 chunks, at most 3 per file, the
# vector leg's top 4 always among them, and a 10-chunk BM25 pool: common words
# ("google drive ingest") otherwise let planned-work sections crowd out the vector
# leg's best hit (the "Drive was dropped" chunk, vector rank 3).
_SYSTEM = RetrievalConfig(
    top_k=8,
    per_document_cap=3,
    vector_anchor=4,
    lexical_candidates=10,
)
# From 2026-10-09 About Basel also searches the portfolio files, under the same
# settings: a project's chunks compete with the About Basel sections, no separate cap.
RETRIEVAL_CONFIGS: dict[str, RetrievalConfig] = {
    "about_me": RetrievalConfig(top_k=8, per_document_cap=8, vector_anchor=4, dual_experience=True),
    "about_system": _SYSTEM,
    "portfolio": _SYSTEM,
}
# Part of the retrieval-cache key: entries computed by another retrieval mode
# (vector-only before phase 8) are never reused. v2: About Basel also searches the
# portfolio corpus (2026-10-09), so its older entries, which lack project chunks, miss.
# v3: slots per named technology, and the skills chunk that names it (2026-12-28).
# v4: the same slots for job-fit questions, and C# is found. The API also never caches an
# answer whose worker ran another mode, so a rollout cannot store "I haven't used Java".
RETRIEVAL_MODE = "hybrid-v4"

# Where an About Basel chunk's experience comes from: the private file it is in.
PROFESSIONAL = "professional"
PERSONAL_PROJECT = "personal_project"
EXPERIENCE_BY_SOURCE = {
    "private/microsoft.md": PROFESSIONAL,
    "private/google.md": PROFESSIONAL,
    "private/projects.md": PERSONAL_PROJECT,
}
# Says which technologies were used only in personal projects (tech_facts.py).
SKILLS_SOURCE = "private/skills.md"


def experience_of(source_path: str) -> str | None:
    """``professional``, ``personal_project`` or None (bio, skills, personal, other corpora)."""
    return EXPERIENCE_BY_SOURCE.get(source_path)


# ------------------------------------------------------------------ lexical query

# English stopwords plus question words: BM25 would down-weight them anyway, but
# leaving them out keeps the OR query short and stops "what"/"how" matching.
STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because been
    before being below between both but by can could did do does doing done down
    during each few for from further had has have having he her here hers herself him
    himself his how i if in into is it its itself just me more most my myself no nor
    not now of off on once only or other our ours ourselves out over own same she
    should so some such than that the their theirs them themselves then there these
    they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours yourself yourselves
    tell explain describe please ever also much many us let get got
    """.split()
)
# RediSearch's indexer splits TEXT on punctuation (``demo:load:lock`` is indexed as
# demo, load, lock; ``k8s/base`` as k8s, base) and keeps underscores, so query terms
# are word-character runs: an escaped ``demo\:load\:lock`` would be one token that
# was never indexed and would match nothing. Word characters need no escaping.
_TERM = re.compile(r"\w+")
MAX_LEXICAL_TERMS = 24


def lexical_terms(question: str) -> list[str]:
    """The question's search terms: lowercase, no stopwords or 1-character tokens, deduped."""
    terms: list[str] = []
    for term in _TERM.findall(question.casefold()):
        if len(term) < 2 or term in STOPWORDS or term in terms:
            continue
        terms.append(term)
    return terms[:MAX_LEXICAL_TERMS]


def _filters(corpus: str, model_id: str, kinds: Iterable[str] | None) -> str:
    kind_filter = ""
    if kinds is not None:
        kinds = sorted(set(kinds))
        if not kinds or any(kind not in KINDS for kind in kinds):
            raise ValueError(f"kinds must be a non-empty subset of {KINDS}")
        kind_filter = f" @kind:{{{'|'.join(kinds)}}}"
    # About Basel also searches the portfolio files (corpora.SEARCH_CORPORA).
    corpus_tags = "|".join(search_corpora(corpus))
    return f"@corpus:{{{corpus_tags}}} @model:{{{_model_tag(model_id)}}}{kind_filter}"


def knn_query(corpus: str, model_id: str, top_k: int, kinds: Iterable[str] | None = None) -> str:
    """The FT.SEARCH KNN query: corpus and model tags, plus an optional ``kind`` filter."""
    return f"({_filters(corpus, model_id, kinds)})=>[KNN {top_k} @vector $vec AS distance]"


def lexical_query(
    corpus: str, model_id: str, terms: Sequence[str], kinds: Iterable[str] | None = None
) -> str:
    """The FT.SEARCH BM25 query: the same filters, the terms OR-joined on ``text``.

    ``FT.SEARCH`` ANDs bare terms, so a whole question would match nothing.
    """
    if not terms:
        raise ValueError("terms must not be empty")
    return f"{_filters(corpus, model_id, kinds)} @text:({'|'.join(terms)})"


# ------------------------------------------------------------------ the two legs


def _check(corpus: str, top_k: int) -> None:
    if top_k < 1:
        raise ValueError("top_k must be positive")
    if corpus not in CORPORA:
        raise ValueError("unknown corpus")


def _decode(value) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def _rows(response) -> list[tuple[int, dict[str, str]]]:
    rows = []
    for key, fields in zip(response[1::2], response[2::2], strict=True):
        values = {_decode(k): v for k, v in zip(fields[::2], fields[1::2], strict=True)}
        rows.append((int(_decode(key).removeprefix("chunk:")), values))
    return rows


async def search_chunks(
    redis_client,
    embedding: list[float],
    corpus: str,
    model_id: str,
    top_k: int = 8,
    kinds: Iterable[str] | None = None,
) -> list[dict]:
    """The vector leg: chunk ids, cosine similarities and source paths, nearest first.

    ``kinds`` (optional) keeps only chunks whose ``kind`` tag is one of them
    (``redis_index.KINDS``); ``None`` means no kind filter. A key written before
    the ``kind`` field existed matches no kind filter until reconcile rewrites it.
    """
    if len(embedding) != VECTOR_DIMENSIONS:
        raise ValueError(f"embedding must have {VECTOR_DIMENSIONS} float32 values")
    _check(corpus, top_k)
    vector = struct.pack(f"{VECTOR_DIMENSIONS}f", *embedding)
    # Empty results after a provider switch flow to the API's no-sources answer.
    response = await redis_client.execute_command(
        "FT.SEARCH",
        INDEX_NAME,
        knn_query(corpus, model_id, top_k, kinds),
        "PARAMS",
        "2",
        "vec",
        vector,
        "SORTBY",
        "distance",
        "ASC",
        "RETURN",
        "2",
        "distance",
        "source_path",
        "LIMIT",
        "0",
        str(top_k),
        "DIALECT",
        "2",
    )
    return [
        {
            "chunk_id": chunk_id,
            "score": 1 - float(_decode(values["distance"])),
            "source_path": _decode(values.get("source_path", "")),
        }
        for chunk_id, values in _rows(response)
    ]


async def lexical_search(
    redis_client,
    terms: Sequence[str],
    corpus: str,
    model_id: str,
    top_k: int = 20,
    kinds: Iterable[str] | None = None,
) -> list[dict]:
    """The lexical leg: BM25 over ``text``, best first; ``[]`` for no terms.

    An index without the ``text`` field (a worker deployed before the ingest that
    migrates it) raises ``ResponseError``; :func:`hybrid_search` then serves the
    vector leg alone. Keys not yet backfilled simply don't match.
    """
    _check(corpus, top_k)
    if not terms:
        return []
    response = await redis_client.execute_command(
        "FT.SEARCH",
        INDEX_NAME,
        lexical_query(corpus, model_id, terms, kinds),
        "SCORER",
        "BM25",
        "RETURN",
        "1",
        "source_path",
        "LIMIT",
        "0",
        str(top_k),
        "DIALECT",
        "2",
    )
    return [
        {"chunk_id": chunk_id, "source_path": _decode(values.get("source_path", ""))}
        for chunk_id, values in _rows(response)
    ]


# ------------------------------------------------------------------ fusion


def rrf_fuse(
    legs: Sequence[Sequence[dict]], *, k: int = 60, weights: Sequence[float] | None = None
) -> list[dict]:
    """Reciprocal rank fusion: ``sum(weight / (k + rank))`` over the legs, best first.

    Each leg is a ranked list of dicts with ``chunk_id``. The first dict seen for a
    chunk is kept (so put the vector leg first to keep its cosine ``score``), plus
    ``rrf`` (the fused score) and ``ranks`` (1-based rank per leg, None if absent).
    Ties keep the order of first appearance.
    """
    weights = list(weights) if weights is not None else [1.0] * len(legs)
    if len(weights) != len(legs):
        raise ValueError("one weight per leg")
    fused: dict[int, dict] = {}
    for leg_index, leg in enumerate(legs):
        for rank, match in enumerate(leg, start=1):
            entry = fused.get(match["chunk_id"])
            if entry is None:
                entry = fused[match["chunk_id"]] = {
                    **match,
                    "rrf": 0.0,
                    "ranks": [None] * len(legs),
                }
            if entry["ranks"][leg_index] is None:
                entry["ranks"][leg_index] = rank
                entry["rrf"] += weights[leg_index] / (k + rank)
    return sorted(fused.values(), key=lambda entry: -entry["rrf"])


def select_chunks(
    fused: Sequence[dict],
    *,
    top_k: int,
    per_document_cap: int,
    slot_ids: Sequence[int] = (),
) -> list[dict]:
    """The final list: slotted chunks first, then fused order, at most ``per_document_cap``
    chunks per source file and ``top_k`` in all.

    ``slot_ids`` are chunk ids to include first (the dual-experience slots, then the
    vector anchors), still within the per-file cap; an id not in ``fused`` is ignored.
    """
    by_id = {entry["chunk_id"]: entry for entry in fused}
    selected: list[dict] = []
    per_document: dict[str, int] = {}

    def take(entry: dict) -> None:
        selected.append(entry)
        per_document[entry["source_path"]] = per_document.get(entry["source_path"], 0) + 1

    for chunk_id in slot_ids:
        entry = by_id.get(chunk_id)
        if (
            entry is not None
            and len(selected) < top_k
            and per_document.get(entry["source_path"], 0) < per_document_cap
        ):
            take(entry)
    chosen = {entry["chunk_id"] for entry in selected}
    for entry in fused:
        if len(selected) >= top_k:
            break
        if entry["chunk_id"] in chosen:
            continue
        if per_document.get(entry["source_path"], 0) >= per_document_cap:
            continue
        take(entry)
    return selected


# ------------------------------------------------------------------ dual experience

# Technologies a "have you used X?" question can name: canonical name -> spellings
# matched in the question (word-bounded) and searched in chunk text. Each spelling
# is one search token (a multi-word name like "google cloud" would search for the
# generic words). Generic names only; extend when the corpus gains a technology.
TECH_ALIASES: dict[str, tuple[str, ...]] = {
    "redis": ("redis",),
    "python": ("python",),
    "react": ("react", "reactjs"),
    "kafka": ("kafka",),
    "grpc": ("grpc",),
    "kubernetes": ("kubernetes", "k8s", "k3s", "eks", "aks", "gke"),
    "terraform": ("terraform",),
    "docker": ("docker",),
    "typescript": ("typescript",),
    "javascript": ("javascript", "nodejs", '"node js"'),
    "java": ("java",),
    "springboot": ("springboot", '"spring boot"'),
    "angular": ("angular", "angularjs"),
    # "C#" is indexed as the token "c". Without it no chunk is found, and a job-fit
    # answer then denies C# (tech_facts.unused_technology). Quoted, so it is only
    # searched for: a lone "c" in a question does not name C#. "net" is too common.
    "csharp": ("csharp", "dotnet", '"c"'),
    # "go" is too common a word to search for.
    "golang": ("golang",),
    "rust": ("rust",),
    "sql": ("sql", "mysql", "postgres", "postgresql"),
    "aws": (
        "aws",
        "bedrock",
        "ec2",
        "lambda",
        "s3",
        "ecr",
        "dynamodb",
        "cloudformation",
        '"amazon web services"',
    ),
    "azure": ("azure",),
    "gcp": ("gcp",),
    "graphql": ("graphql",),
    "spark": ("spark",),
    "mongodb": ("mongodb",),
    "elasticsearch": ("elasticsearch", "elk"),
    "kusto": ("kusto",),
    "rag": ("rag",),
    "llm": ("llm", "llms"),
    "swift": ("swift",),
    "kotlin": ("kotlin",),
    "android": ("android",),
    "fastapi": ("fastapi",),
    "django": ("django",),
    "flask": ("flask",),
}
# Hyphens count as part of a word, so "rust-belt" or "spark-plug" don't match. A quoted
# alias is a phrase search ("node js"); it is detected by _EXTRA_SPELLINGS instead.
_ALIAS_PATTERNS = {
    name: re.compile(
        r"(?<![\w-])(?:"
        + "|".join(re.escape(alias) for alias in aliases if '"' not in alias)
        + r")(?![\w-])"
    )
    for name, aliases in TECH_ALIASES.items()
}
# Spellings with punctuation, matched in the lowercased question.
_EXTRA_SPELLINGS = {
    "csharp": re.compile(r"(?<![\w-])c#|(?<![\w-])\.net(?![\w-])"),
    # "Have you used Node?": the bare word only at the end, "node" is also a server.
    "javascript": re.compile(r"(?<![\w-])node(?:\.?js(?![\w-])|(?=\W*$))"),
    "react": re.compile(r"(?<![\w-])react-native(?![\w-])"),
    "kubernetes": re.compile(r"(?<![\w-])kube(?![\w-])"),
    "aws": re.compile(r"(?<![\w-])amazon web services(?![\w-])"),
    "springboot": re.compile(r"(?<![\w-])spring[ -]boot(?![\w-])"),
}
# "Go" the language: only the capitalized word, not at the start of the question
# ("Go on..."), matched on the original text.
_GO = re.compile(r"(?<=\s)Go(?![\w-])")
# A question about having used something: an experience verb or phrase, or a
# production/work framing ("Kubernetes in production?").
_EXPERIENCE_CUE = re.compile(
    r"\b(use[ds]?|using|worked|work with|experience[ds]?|familiar|know|knows|proficient|"
    r"skilled|comfortable|built|build|run|ran|deploy(?:ed)?|write|writes|written|wrote|"
    r"code[ds]? in|"
    r"program(?:med)? in|production|professionally|at work|on the job|expert(?:ise)?|"
    r"skills?|your work|did you do|how much \S+ (?:did|do|have) you)\b"
)
# Short bare questions ("Kafka?", "Redis experience") count without a cue.
_SHORT_QUESTION_WORDS = 3


def find_technology(name: str, text: str) -> re.Match | None:
    """Where ``text`` first names a technology (a ``TECH_ALIASES`` name), casefolded."""
    lowered = text.casefold()
    return (
        _ALIAS_PATTERNS[name].search(lowered)
        or (_EXTRA_SPELLINGS[name].search(lowered) if name in _EXTRA_SPELLINGS else None)
        or (_GO.search(text) if name == "golang" else None)
    )


def named_technologies(question: str) -> list[str]:
    """The known technologies (``TECH_ALIASES`` names) a question mentions, any phrasing."""
    return [name for name in TECH_ALIASES if find_technology(name, question)]


def asks_about_use(question: str) -> bool:
    """An experience cue, or a bare "Kafka?": what makes a named thing a "have you used X?"."""
    text = question.casefold()
    return bool(_EXPERIENCE_CUE.search(text)) or len(text.split()) <= _SHORT_QUESTION_WORDS


def tech_question_terms(question: str) -> list[str]:
    """The lexical terms of the technologies a "have you used X?" question names, or [].

    Fires only when the question names a known technology (``TECH_ALIASES``) and
    either has an experience cue, asks about a job that uses it ("Are you a fit for a
    Redis engineer role?") or is at most three words long; a question like
    "Where do you work?" or "What do you do for fun?" names none.
    """
    named = named_technologies(question)
    if not named or not (asks_about_use(question) or is_role_fit_question(question)):
        return []
    return [alias for name in named for alias in TECH_ALIASES[name]]


def dual_experience_slots(fused: Sequence[dict], tech_hits: Sequence[dict]) -> list[int]:
    """The best professional and the best personal-project chunk naming the technology.

    ``tech_hits`` are the chunks whose text matches the technology terms (a lexical
    search for them alone). Each side takes its best chunk by fused rank (chunks
    outside the fused list rank after it, in lexical order). A side the data
    doesn't have gets no slot, so no unrelated chunk is forced in.
    """
    order = {entry["chunk_id"]: index for index, entry in enumerate(fused)}
    ranked = sorted(
        enumerate(tech_hits), key=lambda item: (order.get(item[1]["chunk_id"], math.inf), item[0])
    )
    slots: list[int] = []
    for side in (PROFESSIONAL, PERSONAL_PROJECT):
        for _, hit in ranked:
            if experience_of(hit["source_path"]) == side:
                slots.append(hit["chunk_id"])
                break
    return slots


def supporting_chunk(tech_hits: Sequence[dict], slots: Sequence[int]) -> int | None:
    """One more chunk naming the technology (prompt v24), kept but not placed last.

    The best skills chunk: it says when a technology was used only in personal projects.
    None when an employer's file names it: then the skills list made the model add a job.
    Without a skills chunk or a slot, the best hit of any kind, so the answer step never
    takes a technology the corpus names for one it doesn't.
    """
    if any(experience_of(hit["source_path"]) == PROFESSIONAL for hit in tech_hits):
        return None
    skills = next((h["chunk_id"] for h in tech_hits if h["source_path"] == SKILLS_SOURCE), None)
    if skills is None and not slots and tech_hits:
        return tech_hits[0]["chunk_id"]
    return skills


# ------------------------------------------------------------------ hybrid


async def hybrid_search(
    redis_client,
    embedding: list[float],
    question: str,
    corpus: str,
    model_id: str,
    config: RetrievalConfig | None = None,
    *,
    legs: dict | None = None,
) -> list[dict]:
    """Production retrieval: vector and BM25 legs, RRF, slots, per-document cap.

    Returns ``chunk_id``, ``score`` (cosine similarity to the question, the number
    the diagram shows), ``source_path``, ``rrf`` and ``ranks``. A chunk found only
    by the lexical leg gets its cosine from its stored vector. If the lexical leg
    fails (no ``text`` field yet), the vector leg is served alone. ``legs``, when
    given, receives each leg's raw list (for the retrieval eval).
    """
    config = config or RETRIEVAL_CONFIGS.get(corpus, _SYSTEM)
    vector_leg = await search_chunks(
        redis_client, embedding, corpus, model_id, top_k=config.candidates
    )
    terms = lexical_terms(question)
    tech_terms = tech_question_terms(question) if config.dual_experience else []
    try:
        lexical_leg = await lexical_search(
            redis_client,
            terms,
            corpus,
            model_id,
            top_k=config.lexical_candidates or config.candidates,
        )
        # One search per named technology, so "Java and Spring Boot" finds both.
        tech_hits = [
            await lexical_search(
                redis_client, TECH_ALIASES[name], corpus, model_id, top_k=config.candidates
            )
            for name in (named_technologies(question) if tech_terms else [])
        ]
        fallback = False
    except ResponseError:
        LOGGER.warning("lexical search failed; serving vector results only", exc_info=True)
        lexical_leg, tech_hits, fallback = [], [], True
    fused = rrf_fuse(
        [vector_leg, lexical_leg], k=config.rrf_k, weights=[1.0, config.lexical_weight]
    )
    slots: list[int] = []
    support: list[int] = []
    for hits in tech_hits:
        sides = dual_experience_slots(fused, hits)
        slots += [chunk_id for chunk_id in sides if chunk_id not in slots]
        support.append(supporting_chunk(hits, sides))
    # A tech hit outside both legs can still fill its slot.
    known = {entry["chunk_id"] for entry in fused}
    for hit in (hit for hits in tech_hits for hit in hits):
        if hit["chunk_id"] in (*slots, *support) and hit["chunk_id"] not in known:
            known.add(hit["chunk_id"])
            fused.append({**hit, "rrf": 0.0, "ranks": [None, None]})
    anchors = [
        m["chunk_id"] for m in vector_leg[: config.vector_anchor] if m["chunk_id"] not in slots
    ]
    selected = select_chunks(
        fused,
        top_k=config.top_k,
        per_document_cap=config.per_document_cap,
        # dict.fromkeys: the skills chunk is often an anchor too.
        slot_ids=list(dict.fromkeys([*slots, *support, *anchors])),
    )
    # Fused order, with the dual-experience slots last: the prompt puts sources just
    # before the question, and with a work slot first Nova Lite attributed a work-only
    # technology to the personal project in 7 of 13 tries (0 of 6 with slots last).
    rank = {entry["chunk_id"]: index for index, entry in enumerate(fused)}
    selected = sorted(
        (e for e in selected if e["chunk_id"] not in slots), key=lambda e: rank[e["chunk_id"]]
    ) + [e for e in selected if e["chunk_id"] in slots]
    await _fill_scores(redis_client, selected, embedding)
    if legs is not None:
        legs.update(
            vector=vector_leg,
            lexical=lexical_leg,
            tech_terms=tech_terms,
            slots=slots,
            fallback=fallback,
        )
    return selected


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norms = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norms if norms else 0.0


async def _fill_scores(redis_client, selected: list[dict], embedding: list[float]) -> None:
    missing = [entry for entry in selected if "score" not in entry]
    if not missing:
        return
    async with redis_client.pipeline(transaction=False) as pipeline:
        for entry in missing:
            pipeline.hget(f"chunk:{entry['chunk_id']}", "vector")
        vectors = await pipeline.execute()
    for entry, packed in zip(missing, vectors, strict=True):
        if isinstance(packed, bytes) and len(packed) == VECTOR_DIMENSIONS * 4:
            entry["score"] = _cosine(embedding, struct.unpack(f"{VECTOR_DIMENSIONS}f", packed))
        else:
            entry["score"] = 0.0

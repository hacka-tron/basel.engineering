"""Chat topics and indexed corpora.

``Corpus`` is what ``POST /api/ask`` accepts. ``CORPORA`` includes the portfolio
tag for ingest, the stale sweep, Redis reconcile and the MySQL ``corpus`` ENUMs
(``db/models.py``). About Basel searches the portfolio files too (``SEARCH_CORPORA``).
"""

from typing import Literal, get_args

Corpus = Literal["about_me", "about_system"]
CORPORA: tuple[str, ...] = (*get_args(Corpus), "portfolio")

# The indexed corpora a topic's retrieval searches (owner, 2026-10-09: About Basel
# answers about the owner, the portfolio and freelance work, so it also searches
# the portfolio files). Ingest, the stale sweep and the Redis reconcile still work
# per indexed corpus; only retrieval widens.
SEARCH_CORPORA: dict[str, tuple[str, ...]] = {
    "about_me": ("about_me", "portfolio"),
    "about_system": ("about_system",),
    "portfolio": ("portfolio",),
}


def search_corpora(corpus: str) -> tuple[str, ...]:
    """The indexed corpora that ``corpus`` retrieves from (itself, for an unknown name)."""
    return SEARCH_CORPORA.get(corpus, (corpus,))

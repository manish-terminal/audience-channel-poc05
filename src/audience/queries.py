"""T4: turn a product profile into a short, deterministic list of search queries."""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from pydantic import BaseModel

from audience.profile import short_name
from audience.schemas import Intent, ProductProfile

INTENT_ORDER: list[Intent] = ["troubleshooting", "learning", "comparison", "purchase"]
# Adapters that run keyword-based search. "manual" uses curated files instead.
SEARCH_ADAPTERS = ["hn", "search", "youtube"]


class Query(BaseModel):
    id: str
    text: str
    adapters: list[str]
    seed: Literal["use_case", "problem", "product_name"]
    intent_hint: Intent


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _qid(text: str) -> str:
    return "q_" + hashlib.sha256(text.encode()).hexdigest()[:8]


def build_queries(profile: ProductProfile, max_queries: int = 20) -> list[Query]:
    """Round-robin across intents, deduplicated, capped, and deterministic."""
    buckets: dict[Intent, list[Query]] = {i: [] for i in INTENT_ORDER}
    seen: set[str] = set()

    def add(intent: Intent, text: str, seed: str, adapters: list[str]) -> None:
        key = _norm(text)
        if not key or key in seen:
            return
        seen.add(key)
        buckets[intent].append(
            Query(id=_qid(key), text=key, adapters=adapters, seed=seed, intent_hint=intent)  # type: ignore[arg-type]
        )

    for problem in profile.customer_problems:
        add("troubleshooting", f"{problem} how to fix", "problem", SEARCH_ADAPTERS)
    for uc in profile.use_cases:
        add("troubleshooting", f"{uc} not working", "use_case", SEARCH_ADAPTERS)
        add("learning", f"how to {uc}", "use_case", SEARCH_ADAPTERS)
        add("learning", f"{uc} tips for beginners", "use_case", SEARCH_ADAPTERS)
        add("comparison", f"best app for {uc}", "use_case", SEARCH_ADAPTERS)
    add("purchase", f"is {profile.category} worth paying for", "use_case", SEARCH_ADAPTERS)

    # Product-name queries are keyword-search only (HN, etc.). Without the name, HN
    # returns noise: the old Go POC 07 searched "inkwell" for GIMP.
    name = short_name(profile.name)
    for uc in profile.use_cases:
        add("learning", f"{name} {uc}", "product_name", ["hn"])
    add("troubleshooting", f"{name} problem", "product_name", ["hn"])
    add("comparison", f"{name} alternative", "product_name", ["hn"])

    plan: list[Query] = []
    while len(plan) < max_queries and any(buckets.values()):
        for intent in INTENT_ORDER:
            if buckets[intent] and len(plan) < max_queries:
                plan.append(buckets[intent].pop(0))
    return plan

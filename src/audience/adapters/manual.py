"""T6: curated evidence from a JSONL file (our main source). Always available."""

from __future__ import annotations

import json
from pathlib import Path

from bs4 import BeautifulSoup
from pydantic import BaseModel, ValidationError

from audience.adapters.base import AdapterResult, RawItem
from audience.http import RobotsDisallowed, SourceBlocked, BudgetExhausted
from audience.queries import Query


class ManualLine(BaseModel):
    url: str
    excerpt: str
    title: str | None = None
    published_at: str | None = None
    note: str | None = None  # for our records; never shown as evidence


def load_manual(path: Path) -> AdapterResult:
    if not path.exists():
        return AdapterResult(status="error", errors=[f"manual sources file not found: {path}"])
    items: list[RawItem] = []
    errors: list[str] = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = ManualLine.model_validate_json(line)
        except (ValidationError, ValueError) as e:
            errors.append(f"{path.name} line {n}: skipped ({type(e).__name__})")
            continue
        items.append(
            RawItem(url=row.url, excerpt=row.excerpt, title=row.title,
                    published_at=row.published_at, adapter="manual")
        )
    return AdapterResult(status="ok", items=items, errors=errors)


def page_excerpt(html: str, terms: list[str]) -> tuple[str | None, str]:
    """Title + meta description + up to 3 paragraphs that mention a profile term."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else None
    meta = soup.find("meta", attrs={"name": "description"})
    desc = (meta.get("content") or "").strip() if meta else ""
    lowered = [t.lower() for t in terms if t]
    paras = []
    for p in soup.find_all("p"):
        text = p.get_text(" ", strip=True)
        if text and any(t in text.lower() for t in lowered):
            paras.append(text)
        if len(paras) == 3:
            break
    body = " ".join(([desc] if desc else []) + paras).strip()
    return title, body[:600]


class ManualAdapter:
    name = "manual"

    def __init__(self, path: Path, seed_urls: list[str], terms: list[str]):
        self.path = path
        self.seed_urls = seed_urls
        self.terms = terms

    def collect(self, queries: list[Query], http) -> AdapterResult:
        result = load_manual(self.path)
        curated = {i.url for i in result.items}
        for url in self.seed_urls:
            if url in curated:
                continue
            try:
                title, body = page_excerpt(http.get_html(url), self.terms)
            except (RobotsDisallowed, SourceBlocked, BudgetExhausted) as e:
                result.errors.append(f"seed {url}: {type(e).__name__}")
                continue
            except Exception as e:  # network or parse problem on one seed: record, continue
                result.errors.append(f"seed {url}: {type(e).__name__}")
                continue
            if body:
                result.items.append(RawItem(url=url, excerpt=body, title=title, adapter="manual"))
        return result

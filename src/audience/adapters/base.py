"""Common adapter contract. Adapters return RawItems; they never write findings."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel

from audience.queries import Query

AdapterStatus = Literal["ok", "skipped_no_key", "quota_exhausted", "blocked", "error"]


class RawItem(BaseModel):
    url: str
    excerpt: str
    title: str | None = None
    published_at: str | None = None
    adapter: str
    query_id: str | None = None


class AdapterResult(BaseModel):
    status: AdapterStatus
    items: list[RawItem] = []
    errors: list[str] = []


class SourceAdapter(Protocol):
    name: str

    def collect(self, queries: list[Query], http) -> AdapterResult: ...

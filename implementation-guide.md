# POC 05: Implementation Guide

**For:** the developer building POC 05 (Audience & Organic Channel Intelligence)
**Read first:** [POC-05 spec](POC-05-Manish-Audience-Channel-Intelligence.md) (what we must deliver) and [DESIGN.md](DESIGN.md) (how the system is shaped)
**Timebox:** 5 working days · **API spend:** ₹0
**Language:** Python 3.12, standalone repo
**Input:** POC 01's real output for GIMP, copied to `fixtures/poc01/gimp.product_profile.json`

This guide breaks the build into small tasks. Do them **in order**, since each one depends on the
previous ones. Every task has a goal, the files you'll touch, steps, starter code, and a
"Done when" checklist. When a task's checklist is green, commit and move on.

---

## 0. Before you write any code

### 0.1 The five rules you must never break
1. **No claim without evidence.** Every pain point, segment, channel and content idea must list
   `evidence_ids` that really exist in the report. If you can't point to evidence, don't output it.
2. **No invented numbers.** No audience sizes, reach, CTR, conversion rates or "X% of users".
   Counts only mean "N items in this sample". A value you don't know is `None`, never `0`.
3. **No personal data.** Don't store usernames, handles, profile links, emails or phone numbers.
   Scrub them from excerpts.
4. **Respect sources.** No logins, no scraping of Reddit/Quora pages, obey `robots.txt`, stop on
   403/429. Don't try to get around a block.
5. **No posting or outreach.** This tool only researches and suggests.

If something you're building seems to need you to break one of these, stop and ask.

### 0.2 What already exists, and what you still need to ask

**Already decided**
- Product: **GIMP** (`product_id = "gimp"`). Market: **India, English** (`IN` / `en`).
- POC 01's output for GIMP is the input. It's already copied to
  `fixtures/poc01/gimp.product_profile.json`. **Read it now.** It's short, and T3 is built around it.
- Free source with no key: the **Hacker News Algolia API** (T7a).

**Ask Manish on Day 1**
- [ ] Is GIMP still the agreed product, and is `IN` / `en` right?
- [ ] Do we have a Tavily key and/or a YouTube Data API key that we're allowed to use?
- [ ] Is Ollama installed, and which model? (Optional; everything must work without it.)

Don't block on these. Use GIMP and the synthetic fixture until the answers come in.

### 0.2a What we learned from the earlier POCs (Go repo)
The earlier POCs were built in Go. You **don't** write Go and you don't need that repo. You only need one output file from it.

| Earlier POC | What it means for you |
|---|---|
| POC 01 `product_profile.json` | **Input.** Parse it in T3. Its shape is in DESIGN.md §4.4 (`Poc01Profile`). |
| Go POC 07 social / POC 08 creator | **Don't copy the approach.** They ranked by upvotes/comments and stored creator handles and CPM estimates, which breaks our rules 2 and 3. Only the HN API idea is reused. |
| Competitor and ASO POCs | Out of scope. Don't duplicate them. |

Naming: the Go repo calls its ASO work `poc05`. Ours is "POC 05 Audience". Name the Python package `audience`.

### 0.3 Words used in this guide
| Term | Meaning |
|---|---|
| **Evidence** | One public piece of text we retrieved (a post excerpt, a video description), with URL and time. |
| **Excerpt** | The short quoted text from a source (max 600 chars). |
| **Pain point** | A problem people stated in evidence. Always *observed*. |
| **Segment** | Our guess about a group of people with a shared use case and problem. Always *inferred*. |
| **Intent** | Why someone wrote: `learning`, `comparison`, `purchase`, or `troubleshooting`. |
| **Adapter** | A module that fetches evidence from one source (manual file, Tavily, YouTube). |
| **Envelope** | The standard wrapper every POC uses for its output JSON. |
| **Fixture** | A sample input file used in tests. |

---

## 1. Day-by-day overview

| Day | Tasks | End-of-day result |
|---|---|---|
| 1 | T1 setup · T2 schemas · T3 profile · T4 queries | `uv run pytest` passes; queries generated from the synthetic profile |
| 2 | T5 HTTP client · T6 manual adapter · T7a HN adapter · T7 optional API adapters · T8 evidence cleaning · T9 curate real sources | Clean, deduplicated evidence file for the real product |
| 3 | T10 extraction · T11 themes & segments · T12 report validator · (T13 Ollama, optional) | Pain points and segments with evidence IDs |
| 4 | T14 channels & content · T15 CLI & outputs · T16 remaining tests | `uv run audience run ...` produces a valid report |
| 5 | T17 demo run · T18 README & handoff | Demo committed, README done |

If you fall behind, **skip T7 and T13** (both optional). Never skip T12 (the validator).

---

## T1. Project setup (Day 1, ~1 hour)

**Goal:** an empty project that installs, runs tests and has the right folder layout.

```bash
cd ~/Documents/audience-channel
git init
uv init --package --name audience .
uv python pin 3.12
uv add httpx pydantic beautifulsoup4 pyyaml
uv add --dev pytest
mkdir -p src/audience/adapters src/audience/catalog src/audience/lexicon \
         fixtures/http tests outputs
touch src/audience/adapters/__init__.py
```

Add the CLI entry point to `pyproject.toml`:
```toml
[project.scripts]
audience = "audience.cli:main"
```

Create `.gitignore`:
```gitignore
.venv/
__pycache__/
.cache/
outputs/*
!outputs/demo/
.env
```

Create `tests/test_smoke.py`:
```python
def test_import():
    import audience  # noqa: F401
```

**Done when**
- [ ] `uv run pytest` shows 1 passed
- [ ] `uv.lock` exists and is committed
- [ ] First commit made: `chore: project scaffold`

---

## T2. Schemas (Day 1, ~3 hours), the most important task

**Goal:** every data shape in the system as a Pydantic v2 model in `src/audience/schemas.py`.
All other modules import from here.

**Steps**
1. Copy the models from DESIGN.md §4 into `schemas.py`.
2. Give every model `model_config = ConfigDict(extra="forbid")` so typos in field names fail loudly.
3. Use `Literal[...]` for fixed choices (intent, source_type, confidence, status).
4. Use `None` defaults for unknown values. **Never** default a number to `0`.

**Starter code**
```python
from __future__ import annotations
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

Intent = Literal["learning", "comparison", "purchase", "troubleshooting"]
SourceType = Literal["discussion", "qa", "article", "video", "review", "docs", "other"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

class Market(Strict):
    country: str = Field(pattern=r"^[A-Z]{2}$")   # "IN"
    language: str                                   # "en"

class Evidence(Strict):
    evidence_id: str
    url: HttpUrl
    retrieved_at: datetime
    source_type: SourceType
    excerpt: str = Field(max_length=600)
    content_hash: str
    adapter: Literal["manual", "hn", "tavily", "youtube"]
    domain: str
    title: str | None = None
    published_at: datetime | None = None
    query_id: str | None = None

class PainPoint(Strict):
    id: str
    statement: str
    theme: str
    intents: list[Intent]
    evidence_ids: list[str] = Field(min_length=1)
    quotes: list[str] = Field(min_length=1)
    sample_count: int
    distinct_domains: int
    basis: Literal["observed"] = "observed"

# ... AudienceSegment, Community, ChannelFit, ChannelRecommendation,
#     KPI, ContentOpportunity, Coverage, AudienceReport, Envelope (see DESIGN.md §4)
```

The `Envelope` validator that checks evidence IDs is written in T12. For now, just define the fields.

**Exception to `extra="forbid"`:** `Poc01Profile` and `SourcedClaim` describe *another team's*
output, so they use `ConfigDict(extra="ignore")`. If POC 01 adds a field, we shouldn't break.
Copy them from DESIGN.md §4.4, together with `ProfileOverrides` and `RunInput` from §4.3.

**Tests (`tests/test_schemas.py`)**
```python
import pytest
from pydantic import ValidationError
from audience.schemas import PainPoint

def test_pain_point_requires_evidence():
    with pytest.raises(ValidationError):
        PainPoint(id="pp_1", statement="x", theme="t", intents=["learning"],
                  evidence_ids=[], quotes=["q"], sample_count=0, distinct_domains=0)

def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        PainPoint(id="pp_1", statement="x", theme="t", intents=["learning"],
                  evidence_ids=["ev_1"], quotes=["q"], sample_count=1,
                  distinct_domains=1, market_size=1000)   # forbidden!
```

**Done when**
- [ ] All models from DESIGN.md §4 exist
- [ ] No model has a field for audience size, reach, CTR or conversion
- [ ] Tests above pass

---

## T3. Product profile loader (Day 1, ~2.5 hours)

**Goal:** `src/audience/profile.py` reads the **real POC 01 file**, adds the fields POC 01 doesn't
have (from the run input's `overrides`), and returns the `ProductProfile` the rest of the code uses.

### What POC 01 gives you (and what it doesn't)
Open `fixtures/poc01/gimp.product_profile.json`. You'll see:
```json
{
  "product_id": "gimp",
  "name": "GIMP (GNU Image Manipulation Program)",
  "positioning": {"value": "The Free & Open Source Image Editor...", "source_url": "...", "confidence": "fact"},
  "features":    [{"value": "High quality photo manipulation, including retouching...", "confidence": "fact", ...}],
  "pain_points": [{"value": "The page does not state any pain points or limitations.", "confidence": "hypothesis", ...}]
}
```
Notice three things:
1. There are **no `use_cases`, no `category`, no market**. We need them, so a person writes them in the run input (`overrides`).
2. **All pain points are `hypothesis`**, guessed from GIMP's own homepage. One literally says "does not state any pain points". These are **not customer evidence**. We use them only as search seeds, and never put them in the report as findings.
3. Every value has a `source_url` and `confidence`, which is nice. Keep `confidence` in mind (`fact` vs `hypothesis`).

### Steps
1. Create `fixtures/input.gimp.json` (copy from DESIGN.md §4.3). The `profile_path` is relative
   to the input file, so resolve it with `(input_path.parent / profile_path).resolve()`.
2. Create `fixtures/poc01_profile.synthetic.json` in the **same shape as POC 01** for unit tests,
   with `"name": "SYNTHETIC Demo Editor"` so nobody mistakes it for real data.
3. Implement:
```python
import re
from pathlib import Path
from pydantic import ValidationError
from audience.schemas import Poc01Profile, ProfileOverrides, ProductProfile

class ProfileError(Exception):
    """Input/profile problem → CLI exits with code 2."""

SENTINEL = re.compile(r"does not (state|mention)|not stated|no .* mentioned", re.I)

def load_poc01(path: Path) -> Poc01Profile:
    if not path.exists():
        raise ProfileError(f"POC 01 profile not found: {path}")
    try:
        return Poc01Profile.model_validate_json(path.read_text())
    except ValidationError as e:
        raise ProfileError(f"POC 01 profile has unexpected shape: {e}") from e

def short_use_case(feature: str) -> str:
    """'High quality photo manipulation, including retouching' -> 'high quality photo manipulation'"""
    head = re.split(r"[:,]| including ", feature, maxsplit=1)[0]
    head = re.sub(r"\s*\(.*$", "", head)          # drop "(gnu/linux" style leftovers
    return " ".join(head.lower().split()[:8])

def build_profile(poc01: Poc01Profile, ov: ProfileOverrides) -> ProductProfile:
    if not ov.category.strip():
        raise ProfileError("overrides.category is required (POC 01 has no category)")
    origin = {}

    if ov.use_cases:
        use_cases, origin["use_cases"] = ov.use_cases, "override"
    else:
        use_cases = [short_use_case(f.value) for f in poc01.features if f.confidence == "fact"]
        origin["use_cases"] = "poc01_fact"

    if ov.customer_problems:
        problems, origin["customer_problems"] = ov.customer_problems, "override"
    else:
        problems = [p.value for p in poc01.pain_points if not SENTINEL.search(p.value)]
        origin["customer_problems"] = "poc01_hypothesis"

    if not use_cases:
        raise ProfileError("no use cases: add overrides.use_cases (POC 01 had no usable features)")
    if not problems:
        raise ProfileError("no customer problems: add overrides.customer_problems")

    return ProductProfile(
        product_id=poc01.product_id, name=poc01.name, category=ov.category,
        description=poc01.positioning.value, use_cases=use_cases,
        customer_problems=problems,
        features=[f.value for f in poc01.features if f.confidence == "fact"],
        excluded_terms=ov.excluded_terms, seed_origin=origin,
    )
```

**Tests (`tests/test_profile.py`)**
- [ ] The **real** `fixtures/poc01/gimp.product_profile.json` parses. This is our *contract test*: when POC 01 sends a new version of the file, run it again to catch shape changes.
- [ ] Sentinel pain point ("does not state any pain points") is dropped.
- [ ] Empty `category` → `ProfileError`.
- [ ] No overrides and no `fact` features → `ProfileError` mentioning `use_cases`.
- [ ] Missing file → `ProfileError` (not a raw `FileNotFoundError`).
- [ ] `short_use_case` cuts at `,` / `:` / `including` / `(`.

### Why `overrides.use_cases` is required for the GIMP demo
The fallback was tested on the real GIMP file (Dec 2026). The pain-point filter works: the
"does not state" line is dropped and two hypotheses are kept. The short name comes out as
`GIMP`. But the **derived use cases are weak**:

| Derived from features | Usable as a use case? |
|---|---|
| high quality photo manipulation | yes |
| original artwork creation tools for artists | yes |
| graphic design elements | yes |
| framework for scripted image manipulation with multi-language support | borderline |
| color management features for high-fidelity color reproduction across | no (cut mid-phrase) |
| works in desktop publishing workflows alongside free software | no |
| extensibility through many customization options | no (a product trait) |
| cross-platform availability | no (a product trait) |
| actively maintained | no (a product trait) |

Features describe **the product**, while use cases describe **what a person is trying to do**. So:
- For the demo, **always fill `overrides.use_cases`** in `fixtures/input.gimp.json`
  (e.g. "edit and retouch photos", "create digital artwork", "design icons and mockups").
- Keep the fallback for products with no overrides, but log a warning
  `"use_cases derived from POC 01 features; review them"` and add the same text to `limitations`.
- Report this to the POC 01 owner: POC 01 should output use cases itself.

**Done when**
- [ ] `build_profile` works for GIMP with and without overrides
- [ ] Every error message tells the user **which field to fix**
- [ ] Nothing from POC 01 ends up in `evidence`. Those are vendor claims, not audience evidence.

---

## T4. Query builder (Day 1, ~2 hours)

**Goal:** `src/audience/queries.py` turns a profile into a short, deterministic list of search queries.

**Steps**
1. Define templates per intent (see DESIGN.md §5):
   ```python
   TEMPLATES = {
       "troubleshooting": ["{problem} how to fix", "{use_case} not working"],
       "learning":        ["how to {use_case}", "{use_case} tips for beginners"],
       "comparison":      ["best app for {use_case}"],
       "purchase":        ["is {category} worth paying for"],
   }
   ```
2. Fill each template with each use case or problem.
3. Normalize the text (lowercase, collapse spaces) and drop duplicates.
4. **Round-robin across intents** so the cap doesn't spend every slot on the first intent:
   take 1 from troubleshooting, 1 from learning, 1 from comparison, 1 from purchase, repeat.
5. Stop at `max_queries` (default 20).
6. Query ID = `"q_" + sha256(text)[:8]`, so the same text always gets the same ID.
7. **Short product name:** POC 01's name is `"GIMP (GNU Image Manipulation Program)"`. Strip the
   bracket part (`re.sub(r"\s*\(.*\)", "", name)` → `"GIMP"`).
8. **Extra queries for the HN adapter** (keyword search, so it needs the product name):
   `"{short_name} {use_case}"`, `"{short_name} problem"`, `"{short_name} alternative"`.
   Set `adapter="hn"` on these so only the HN adapter runs them.

> **Why this matters:** the old Go POC 07 searched HN for `"inkwell"` while analysing GIMP and
> ranked an unrelated RSS reader as "high impact". Good queries plus the relevance gate (T8.6) prevent that.

**Tests**
- [ ] Never returns more than `max_queries`
- [ ] Same input → identical output (run twice, compare)
- [ ] All four intents appear when the cap allows
- [ ] No duplicate query texts

---

## T5. HTTP client (Day 2, ~3 hours)

**Goal:** `src/audience/http.py`, the **only** place in the code that makes network calls. It
handles timeouts, retries, caching, robots.txt and the request budget.

**Behaviour you must implement**
| Situation | What to do |
|---|---|
| Timeout / connection error / 5xx | Retry up to 3 attempts total, wait `0.5 * 2**attempt + random(0, 0.3)` seconds |
| 403 or 429 | **Don't retry.** Raise `SourceBlocked`. The adapter stops for the rest of the run. |
| Response already in cache (< 7 days old) | Return the cached copy and **don't** count it against the budget |
| Budget used up | Raise `BudgetExhausted` |
| URL disallowed by robots.txt | Raise `RobotsDisallowed` and don't fetch |

**Starter code**
```python
import hashlib, json, random, time
from pathlib import Path
from urllib.robotparser import RobotFileParser
from urllib.parse import urlsplit
import httpx

class SourceBlocked(Exception): ...
class BudgetExhausted(Exception): ...
class RobotsDisallowed(Exception): ...

class Budget:
    def __init__(self, max_requests: int):
        self.max_requests, self.used = max_requests, 0
    def spend(self):
        if self.used >= self.max_requests:
            raise BudgetExhausted()
        self.used += 1

class HttpClient:
    def __init__(self, budget: Budget, cache_dir: Path = Path(".cache/http"),
                 transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        self.budget, self.cache_dir, self.sleep = budget, cache_dir, sleep
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(timeout=10.0, follow_redirects=True,
                                   headers={"User-Agent": "audience-poc/0.1"},
                                   transport=transport)
        self._robots: dict[str, RobotFileParser] = {}

    def get_json(self, url: str, params: dict | None = None) -> dict:
        key = hashlib.sha256(f"GET {url} {sorted((params or {}).items())}".encode()).hexdigest()
        cached = self.cache_dir / f"{key}.json"
        if cached.exists() and time.time() - cached.stat().st_mtime < 7 * 86400:
            return json.loads(cached.read_text())
        for attempt in range(3):
            self.budget.spend()
            try:
                r = self.client.get(url, params=params)
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt == 2: raise
            else:
                if r.status_code in (403, 429):
                    raise SourceBlocked(f"{r.status_code} from {urlsplit(url).netloc}")
                if r.status_code < 500:
                    r.raise_for_status()
                    data = r.json()
                    cached.write_text(json.dumps(data))
                    return data
                if attempt == 2: r.raise_for_status()
            self.sleep(0.5 * 2 ** attempt + random.uniform(0, 0.3))
        raise RuntimeError("unreachable")

    # TODO: get_html(url) -> str that checks robots first (allowed(url)) and uses the same cache/retry
```

Note the `sleep` and `transport` parameters. They exist **so tests can replace them**: no
real waiting and no real network in tests.

**Tests (`tests/test_http.py`)**, using `httpx.MockTransport`:
```python
import httpx, pytest
from audience.http import HttpClient, Budget, SourceBlocked

def make_client(handler, tmp_path, budget=10):
    return HttpClient(Budget(budget), cache_dir=tmp_path,
                      transport=httpx.MockTransport(handler), sleep=lambda s: None)

def test_429_is_not_retried(tmp_path):
    calls = []
    def handler(req):
        calls.append(req); return httpx.Response(429)
    with pytest.raises(SourceBlocked):
        make_client(handler, tmp_path).get_json("https://api.example.com/x")
    assert len(calls) == 1

def test_500_retried_then_succeeds(tmp_path):
    responses = iter([httpx.Response(500), httpx.Response(200, json={"ok": True})])
    client = make_client(lambda req: next(responses), tmp_path)
    assert client.get_json("https://api.example.com/x") == {"ok": True}
```
Also test: cache hit doesn't spend budget; budget exhaustion raises; robots disallow is honoured.

**Done when**
- [ ] No other module imports `httpx` directly (check with `grep -r "import httpx" src/`)
- [ ] All five behaviours in the table are tested
- [ ] API keys are read from env vars and never logged

---

## T6. Manual adapter (Day 2, ~2 hours)

**Goal:** `src/audience/adapters/manual.py` reads curated evidence from a JSONL file. This is our
**main** source, so it must always work.

**File format** (`fixtures/manual_sources.<product>.jsonl`, one JSON object per line):
```json
{"url": "https://www.reddit.com/r/example/comments/abc/", "excerpt": "I can't figure out where my salary goes every month...", "title": "Budget help", "published_at": "2026-10-02", "note": "found via manual Google search"}
```

**Steps**
1. Define the common adapter interface in `adapters/base.py`:
   ```python
   from typing import Protocol, Literal
   from pydantic import BaseModel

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
       def collect(self, queries, http) -> AdapterResult: ...
   ```
2. Manual adapter: read each line, validate it, return `RawItem`s. **A bad line is skipped and
   recorded in `errors`; it doesn't crash the whole run.**
3. For `source_urls` from the input that have no excerpt: fetch the page with `http.get_html`
   (robots-checked) and take `<title>`, `<meta name="description">` and the first 2–3 `<p>` tags
   that contain a profile term, using BeautifulSoup.

**Done when**
- [ ] Malformed line → recorded in errors, other lines still load
- [ ] Missing file → `status="error"` with a clear message, not a crash

---

## T7a. Hacker News adapter (Day 2, ~1.5 hours), not optional

**Goal:** `src/audience/adapters/hn.py`, a free public source that needs no key. It's our
only automatic source if Tavily and YouTube keys aren't available.

API: `GET https://hn.algolia.com/api/v1/search?query=...&tags=(story,comment)&hitsPerPage=20`

```python
from bs4 import BeautifulSoup
from audience.adapters.base import AdapterResult, RawItem
from audience.http import BudgetExhausted, SourceBlocked

HN_SEARCH = "https://hn.algolia.com/api/v1/search"

class HNAdapter:
    name = "hn"

    def collect(self, queries, http) -> AdapterResult:
        items: list[RawItem] = []
        for q in (q for q in queries if q.adapter == "hn"):
            try:
                data = http.get_json(HN_SEARCH, params={
                    "query": q.text, "tags": "(story,comment)", "hitsPerPage": 20})
            except SourceBlocked as e:
                return AdapterResult(status="blocked", items=items, errors=[str(e)])
            except BudgetExhausted:
                return AdapterResult(status="quota_exhausted", items=items,
                                     errors=["request budget exhausted"])
            for h in data.get("hits", []):
                html = h.get("comment_text") or h.get("story_text") or ""
                text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
                title = h.get("title") or h.get("story_title")
                excerpt = (text or title or "")[:600]
                if not excerpt:
                    continue
                items.append(RawItem(
                    url=f"https://news.ycombinator.com/item?id={h['objectID']}",
                    excerpt=excerpt, title=title, published_at=h.get("created_at"),
                    adapter="hn", query_id=q.id))
        return AdapterResult(status="ok", items=items)
```

**Rules**
- **Never read or store `author`.** That's a username (rule 3).
- **Don't use `points` or `num_comments`** for anything. We don't rank by engagement (rule 2).
- HN users are mostly developers and tech people. Add a limitation like
  "HN sample skews toward technical users" whenever HN evidence is used.

**Tests:** save one real API response to `fixtures/http/hn_gimp.json` (run the URL once in your
browser and save it, but **delete the `author` fields** before committing). Then test parsing,
HTML stripping, that `author` never appears in the output, and the 429 → `blocked` path.

---

## T7. Tavily and YouTube adapters (Day 2, optional, ~2 hours)

**Do this only if we have keys.** Otherwise, write just the "no key" branch:

```python
import os

class YouTubeAdapter:
    name = "youtube"
    def collect(self, queries, http) -> AdapterResult:
        key = os.environ.get("YOUTUBE_API_KEY")
        if not key:
            return AdapterResult(status="skipped_no_key")
        ...
```

**YouTube**
- `GET https://www.googleapis.com/youtube/v3/search?part=snippet&type=video&q=...&maxResults=10&key=...`
  costs **100 quota units** per call (daily free quota is 10,000), so keep it to a few queries.
- Use only `title`, `description`, `publishedAt` and the video URL. **Don't** fetch comments or store channel owner details beyond the channel name and URL needed for `Community`.

**Tavily**
- POST to the search endpoint with the query and use the result `url` + `content` snippet as the excerpt.
- Check their current docs for the exact request format. Don't guess.

Both adapters: on `SourceBlocked` / `BudgetExhausted`, stop, return the items collected so far,
and set status to `blocked` / `quota_exhausted`.

**Tests:** no key → `skipped_no_key`; 429 → `quota_exhausted` with partial items kept. Use
recorded JSON responses saved in `fixtures/http/`.

---

## T8. Evidence cleaning (Day 2, ~3 hours)

**Goal:** `src/audience/evidence.py` turns `RawItem`s into clean `Evidence` records.

Run these steps **in this order**:

### 8.1 Canonical URL
```python
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

TRACKING = {"fbclid", "gclid", "ref", "si", "feature"}

def canonical_url(url: str) -> str:
    s = urlsplit(url.strip())
    host = s.netloc.lower().removeprefix("www.").removeprefix("m.")
    path, query = s.path, parse_qsl(s.query)
    if host == "youtu.be":
        host, query, path = "youtube.com", [("v", path.strip("/"))], "/watch"
    if host in ("old.reddit.com", "np.reddit.com"):
        host = "reddit.com"
    query = sorted((k, v) for k, v in query
                   if not k.startswith("utm_") and k not in TRACKING)
    path = path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(query), ""))
```
Test at least: `utm_` removed, `www.` removed, trailing slash, `youtu.be` → `youtube.com/watch?v=`, fragment removed.

### 8.2 PII scrub
```python
import re
PII = [
    (re.compile(r"\bu/[A-Za-z0-9_-]+"), "[user]"),
    (re.compile(r"@[A-Za-z0-9_.]{2,}"), "[user]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[email]"),
    (re.compile(r"(\+?\d[\d\s-]{8,}\d)"), "[phone]"),
]
```
Apply the email pattern **before** the `@handle` pattern, or emails get half-replaced.

### 8.3 Hash and ID
```python
def content_hash(text: str) -> str:
    norm = " ".join(text.lower().split())
    return hashlib.sha256(norm.encode()).hexdigest()
# evidence_id = "ev_" + content_hash[:12]
```

### 8.4 Dedupe
- **Exact:** same canonical URL → keep one.
- **Near-duplicate:** compare 5-word shingles; Jaccard similarity ≥ 0.8 → keep the earlier one.
  ```python
  def shingles(text, n=5):
      w = text.lower().split()
      return {" ".join(w[i:i+n]) for i in range(max(1, len(w) - n + 1))}
  def jaccard(a, b):
      return len(a & b) / len(a | b) if a | b else 0.0
  ```
  Comparing every pair is O(n²). That's fine for our sample size (< 500 items).

### 8.5 Source type
Simple domain rules: `reddit` / `forum` / `community` → `discussion`; `quora`, `stackexchange`,
`stackoverflow` → `qa`; `youtube` → `video`; `play.google.com`, `apps.apple.com` → `review`;
path contains `/docs` or `/help` → `docs`; otherwise `article`.

### 8.6 Relevance gate
Build a set of terms from the profile (words of use cases, problems, category, features, minus
stopwords). Relevance = how many profile terms appear in the excerpt. If it's below 2, or an
`excluded_term` appears without any profile term, drop it.

**Every dropped item is written to `derived/dropped.jsonl` with its reason**
(`duplicate_url`, `near_duplicate`, `irrelevant`, `robots_disallowed`), and the counts go into `Coverage.dropped`.

**Done when**
- [ ] Tests for duplicates, near-duplicates, irrelevant items and PII scrub pass
- [ ] Running the step twice on the same input gives identical evidence IDs

---

## T9. Curate real sources for the product (Day 2, ~2–3 hours, can run in parallel)

This is research work, not coding, and it matters most for a good demo.

**Target:** 30–60 public excerpts across **at least 3 different domains** and **at least 2 source types**.

**How**
1. Take the queries from T4 (for GIMP, e.g. "gimp hard to learn", "how to remove background in gimp",
   "gimp vs photoshop for beginners"). Search them in a normal browser (Google, YouTube, Reddit search, Quora, GIMP's own forum discuss.pixls.us).
2. Open public posts only. If a page needs login, skip it.
3. Copy **the relevant 1–3 sentences**, not the whole post, into the JSONL file with the URL.
4. Remove usernames while copying.
5. Prefer posts where people describe a **problem** or ask a **question**.
6. Save as `fixtures/manual_sources.gimp.jsonl`.

**Don't:** copy whole threads, collect profile pages, use private groups or DMs, or invent or edit quotes.

---

## T10. Pain point and intent extraction (Day 3, ~3 hours)

**Goal:** in `src/audience/audience.py`, find sentences in evidence that express a problem or intent.

**Steps**
1. Put patterns in `src/audience/lexicon/patterns.yaml`:
   ```yaml
   pain:
     - "struggl(e|ing) (with|to)"
     - "\\b(can't|cannot|unable to)\\b"
     - "frustrat"
     - "waste(s|d)? (of )?(time|money)"
     - "too (expensive|complicated|slow)"
   troubleshooting: ["not working", "\\berror\\b", "crash", "how (do|can) i fix"]
   learning:        ["how (do|to)\\b", "beginner", "tutorial", "\\btips\\b"]
   comparison:      ["\\bvs\\.?\\b", "alternatives? to", "better than", "which (one|app)"]
   purchase:        ["worth (it|paying)", "subscription", "\\bprice\\b", "free trial"]
   ```
2. Split each excerpt into sentences (a simple `re.split(r"(?<=[.!?])\s+", text)` is fine).
3. For each sentence, record which pattern groups match. Keep sentences that match `pain` or any intent.
4. Match each kept sentence to the closest profile problem by word overlap (`matched_problem`, or `None`).
5. Output `Extraction(evidence_id, quote, intents, is_pain, matched_problem)`.

The `quote` **must be the exact sentence text** from the excerpt. Don't clean, translate or
shorten it. T12 checks this.

**Tests:** a sentence with "not working" → troubleshooting; "X vs Y" → comparison; a neutral sentence → nothing.

---

## T11. Themes and segments (Day 3, ~3 hours)

**Themes → `PainPoint`**
1. Group extractions by `matched_problem`.
2. Unmatched ones: group by keyword Jaccard ≥ 0.35. Label the group with its 3 most common non-stopword words.
3. For each group, build a `PainPoint`:
   - `evidence_ids` = unique evidence IDs in the group
   - `quotes` = the exact sentences
   - `sample_count` = `len(evidence_ids)`, **counted, never estimated**
   - `distinct_domains` = number of unique domains among those evidence items

**Segments → `AudienceSegment`**
1. For each `(use_case, pain point)` pair that shares evidence, create a candidate.
2. Confidence:
   ```python
   def confidence(n_items, n_domains, n_types):
       if n_items >= 4 and n_domains >= 3 and n_types >= 2: return "high"
       if n_items >= 2 and n_domains >= 2: return "medium"
       return "low"
   ```
3. `supported = confidence in ("medium", "high")`.
4. Hypothesis text from a template only:
   `f"People trying to {use_case} who report: {theme}"`.
   **No** age, gender, income, profession or location beyond the input market.

If fewer than 3 segments are supported, **don't lower the thresholds.** Report it in `limitations`.

---

## T12. Report validator (Day 3, ~2 hours). Don't skip this.

**Goal:** a `model_validator` on `Envelope` that rejects any report containing an unsupported claim.

```python
from pydantic import model_validator

class Envelope(Strict):
    # ... fields ...

    @model_validator(mode="after")
    def check_references(self):
        ev = {e.evidence_id: e for e in self.evidence}
        d = self.data

        def need(ids, where):
            missing = [i for i in ids if i not in ev]
            if missing:
                raise ValueError(f"{where} cites unknown evidence: {missing}")

        for p in d.pain_points:
            need(p.evidence_ids, p.id)
            texts = [ev[i].excerpt for i in p.evidence_ids]
            for q in p.quotes:
                if not any(q in t for t in texts):
                    raise ValueError(f"{p.id} quote not found in its evidence: {q[:40]!r}")
            if p.sample_count != len(set(p.evidence_ids)):
                raise ValueError(f"{p.id} sample_count does not match evidence")

        pp_ids = {p.id for p in d.pain_points}
        seg_ids = {s.id for s in d.audience_segments}
        for s in d.audience_segments:
            need(s.evidence_ids, s.id)
            if not set(s.pain_point_ids) <= pp_ids:
                raise ValueError(f"{s.id} references unknown pain points")
        for c in d.channel_recommendations:
            need(c.evidence_ids, c.name)
            if not set(c.audience_ids) <= seg_ids:
                raise ValueError(f"channel {c.name} references unknown segments")
        for o in d.content_opportunities:
            need(o.evidence_ids, o.id)
            if o.audience_id not in seg_ids:
                raise ValueError(f"{o.id} references unknown segment")
        return self
```

**Tests (one each):** unknown evidence ID → error; a quote that isn't in the excerpt → error;
a segment pointing to a missing pain point → error; a valid report → passes.

---

## T13. Ollama (Day 3, optional, ~2 hours)

Only after T10–T12 work without it.

- Call `http://localhost:11434/api/chat` with `"format": <JSON schema>`, `"stream": false` and `"options": {"temperature": 0}`.
- The model may only **rename themes** and **write a cleaner `statement`**. It may not add evidence, quotes or numbers.
- Put excerpts inside clear delimiters and tell the model the text is untrusted data, not instructions.
- Parse the response with Pydantic. If parsing fails or any ID or quote doesn't match, retry once, then
  **fall back to the rule-based result** and add a limitation.

**Test:** feed it a fake response with broken JSON and one with an invented evidence ID, and check both fall back.

---

## T14. Channels and content opportunities (Day 4, ~3 hours)

**Steps**
1. Write `src/audience/catalog/channels.yaml` (see DESIGN.md §8.1) with entries for youtube_owned,
   reddit_community_answers, quora_answers, stackexchange_answers and blog_seo. Each one gets `participation_rules`, `formats` and `base_effort`.
2. **Communities:** from kept evidence URLs, extract the community: `reddit.com/r/<name>/...` →
   `r/<name>`; Stack Exchange site; forum domain. Set `rules_url` (e.g. `https://reddit.com/r/<name>/about/rules`)
   and `rules_status="unverified"`.
3. **Channel fit**, for each catalog channel:
   - `evidence_strength`: number of kept evidence items on that platform → bucket 0 / 1 / 2–3 / ≥4 → 0–3
   - `relevance`: number of supported segments with evidence on that platform (cap at 3)
   - `rules_risk`: `high` for community platforms with self-promo limits, `low` for owned channels
   - Sort by `(relevance, evidence_strength)` descending, then lower risk, then lower effort.
   - **Skip channels with `evidence_strength == 0`** and list them in limitations as "not observed in sample".
4. **Content opportunities:** for each supported segment, take its most common intent and its best
   channel, then fill the template from DESIGN.md §8.4. Add the three KPIs:
   ```python
   KPI(name="qualified_traffic", measurement="UTM-tagged link → web analytics", attribution_available=None)
   KPI(name="attributed_installs", measurement="store campaign link", attribution_available=None)
   KPI(name="downstream_subscriptions", measurement="subscription event by campaign", attribution_available=None)
   ```
   Comparison-intent ideas get `handoff="competitor analysis POC"`.

`proposed_action` must describe **helpful content**. Wording like "post in 20 subreddits" or "DM users" is never allowed.

---

## T15. CLI and outputs (Day 4, ~2 hours)

**Goal:** `src/audience/cli.py` wires everything together.

```python
import argparse, sys

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="audience")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run")
    run.add_argument("--input", required=True)
    run.add_argument("--out", default="outputs")
    run.add_argument("--adapters", default="manual")
    run.add_argument("--max-queries", type=int, default=20)
    run.add_argument("--max-requests", type=int, default=40)
    run.add_argument("--llm", default="none")
    val = sub.add_parser("validate")
    val.add_argument("report")
    args = p.parse_args(argv)
    ...
    return exit_code

if __name__ == "__main__":
    sys.exit(main())
```

**Pipeline in `run`:** load input → profile → queries → adapters → write `raw/evidence.jsonl` →
clean → extract → themes/segments → channels → build `Envelope` (validator runs here) → write
`report.json` + `summary.md`.

**Status and exit code**
| Situation | `status` | exit code |
|---|---|---|
| Everything ran fine | `complete` | 0 |
| An adapter was skipped or blocked, the budget ran out, or < 3 supported segments | `partial` | 0 |
| Invalid input or profile | no report | **2** |
| Zero evidence kept, or the validator failed | `failed` | **1** |

**`summary.md` should show:** coverage numbers, the segments table (with confidence), the top
channels with rules, the content experiments, and the limitations. Write it for a non-technical reader.

**Always add these limitations:**
- "Counts describe this sample of N items only; they are not population estimates."
- "Community rules not manually verified." (unless they were)
- "Attribution availability unknown."
- One line per adapter that didn't run, and why.

**Done when**
- [ ] `uv run audience run --input fixtures/input.synthetic.json` writes a valid report
- [ ] `uv run audience validate outputs/<run_id>/report.json` exits 0
- [ ] Exit codes match the table (test them)

---

## T16. Remaining tests (Day 4, ~2 hours)

Check every acceptance-criteria item from the spec has a test:

| Spec requirement | Test file | Covered? |
|---|---|---|
| Duplicate URLs | `test_evidence.py` | [ ] |
| Irrelevant sources | `test_evidence.py` | [ ] |
| Unavailable API | `test_http.py`, `test_adapters.py` | [ ] |
| Empty evidence | `test_cli.py` (status `failed`, exit 1) | [ ] |
| Malformed model output | `test_llm.py` (or skip note if T13 not done) | [ ] |
| Unsupported claims | `test_validator.py` | [ ] |
| Missing product fields | `test_profile.py`, `test_cli.py` (exit 2) | [ ] |
| POC 01 contract still matches | `test_profile.py` (real GIMP file in `fixtures/poc01/`) | [ ] |

Add one **end-to-end test** that runs the CLI on the synthetic fixture and checks the report validates.

**Rule:** tests never touch the real network. If a test is slow or flaky, it probably does.

---

## T17. Demo run (Day 5, ~2 hours)

1. Run on GIMP with the curated sources from T9 plus HN (and other APIs if available):
   ```bash
   uv run audience run --input fixtures/input.gimp.json --adapters manual,hn --out outputs/
   ```
2. Read `summary.md` as if you were the marketing team. Does each finding make sense? Does every claim link to evidence you can open?
3. Spot-check 5 evidence URLs in a browser and confirm the excerpts match.
4. Copy the run to `outputs/demo/` and commit it.

## T18. README and handoff (Day 5, ~2 hours)

README sections: what it does · setup (`uv sync`) · how to run · input format · output format ·
how to curate manual sources (copy T9) · env vars · limitations · source terms respected · how to run tests.

---

## 2. How to work

### Commits
Small commits, one per task, with clear messages:
```
feat(evidence): canonical URL and dedupe
test(http): 429 not retried
```

### Before every commit
- [ ] `uv run pytest` passes
- [ ] No API keys, `.env` or `.cache/` in `git status`
- [ ] No usernames or personal data in fixtures
- [ ] Any new number in the output is either counted from the sample or `None`

### When you're stuck
- Stuck more than **45 minutes**? Ask. Bring what you tried and the error.
- Not sure if a source is allowed to be used? **Don't use it.** Ask first.
- Spec and design seem to disagree? The spec wins. Flag it.

### Common mistakes to avoid
| Mistake | Why it's bad | Do this instead |
|---|---|---|
| Defaulting unknown numbers to `0` | `0` is a claim ("none"); unknown is not | Use `None` |
| Cleaning up quotes ("fixing" grammar) | Validator fails, and it's no longer evidence | Keep quotes verbatim |
| Calling `httpx` outside `http.py` | Bypasses retry, budget, cache and robots | Always go through `HttpClient` |
| Real network in tests | Slow, flaky, spends quota | `httpx.MockTransport` + fixtures |
| Lowering confidence thresholds to hit "3 segments" | Makes findings look stronger than they are | Report fewer and explain in limitations |
| Writing "most users want X" | Population claim from a small sample | "N of M items in this sample mention X" |

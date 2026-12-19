# POC 05 — Audience & Organic Channel Intelligence: Design

Status: draft v0.2 · Owner: Manish · Source spec: [POC-05-Manish-Audience-Channel-Intelligence.md](POC-05-Manish-Audience-Channel-Intelligence.md)

**Stack:** Python 3.12 (as per spec), a standalone repo. **Input:** a copy of the real POC 01
output, `product_profile.json`, stored at `fixtures/poc01/<product_id>.product_profile.json`. **Default demo product:** `gimp`
(the most complete data set). See §13 for how this POC relates to the existing Go code.

## 1. Goals and non-goals

**Goal:** given one real product profile and a market, produce an evidence-backed report of
who might want the product, what problems they state, where they gather, and which helpful
content experiments are worth running. Every finding points to evidence IDs, and inferred
findings are labelled as inferred.

**Non-goals (hard limits):**
- No competitor comparison (other POC) and no ASO keyword work.
- No audience sizes, engagement predictions or conversion forecasts. Counts only ever mean
  "N items in *this sample*".
- No personal profiles: no usernames, handles, avatars or author links are stored.
- No publishing, posting, DMs or outreach automation.
- No platform APIs we don't hold credentials for (e.g. Reddit). No logins, paywalls or
  getting around robots.txt.

## 2. Architecture

```mermaid
flowchart TD
  IN[input.json<br/>product_id, market, goal, source URLs] --> P[profile.py<br/>load + validate POC01 profile]
  P --> Q[queries.py<br/>bounded query plan]
  Q --> C{collector<br/>budget + cache}
  C --> A1[adapters/manual.py<br/>curated URLs & excerpts]
  C --> A2[adapters/search.py<br/>Tavily, optional]
  C --> A3[adapters/youtube.py<br/>Data API v3, optional]
  C --> A4[adapters/hn.py<br/>HN Algolia, free, no key]
  A1 & A2 & A3 & A4 --> RAW[(raw/evidence.jsonl<br/>untouched permitted evidence)]
  RAW --> E[evidence.py<br/>canonicalize · dedupe · classify · relevance]
  E --> AN[audience.py<br/>pain points · intent · themes · segments]
  AN -->|optional| LLM[Ollama<br/>JSON-schema output]
  LLM -->|validated or discarded| AN
  AN --> CH[channels.py<br/>communities · channel fit · content experiments]
  CH --> R[schemas.py / cli.py<br/>envelope → report.json + summary.md]
```

**Design principles**
1. **Stages are pure functions over files.** Each stage reads the previous stage's JSON and
   writes its own, so any stage can be re-run, inspected or tested alone. Stage 3 onward
   never touches the network.
2. **Raw and derived data are kept apart.** `raw/` holds only what was retrieved, with
   provenance. Findings live only in `derived/` and `report.json`.
3. **Rules first, model optional.** The rule-based path is the reference. Ollama can add
   to it but never replace it, and its output has to pass the same evidence checks.
4. **Fail toward `partial`.** If a source is unavailable, the run records reduced coverage
   instead of crashing.

## 3. Repository layout

```text
src/audience/
  __init__.py
  cli.py            # typer/argparse entrypoint: `audience run|validate|summarize`
  config.py         # RunConfig: budgets, adapters enabled, llm mode, paths
  schemas.py        # all Pydantic models + envelope
  profile.py        # POC01 → ProductProfile adapter, manual fallback
  queries.py        # query plan builder
  http.py           # shared HTTPX client: timeout, retry, backoff, cache, robots, budget
  adapters/
    base.py         # SourceAdapter protocol, AdapterResult
    manual.py
    hn.py           # Hacker News Algolia API (public, no key)
    search.py       # Tavily
    youtube.py
  evidence.py       # canonical URL, hashing, dedupe, source_type, relevance
  audience.py       # extraction, intent, themes, segments
  llm.py            # Ollama client + schema-validated calls (optional)
  channels.py       # channel catalog scoring, communities, content opportunities
  catalog/channels.yaml   # curated channel rules (human-maintained)
  lexicon/patterns.yaml   # pain/intent phrase patterns
fixtures/
  profile.synthetic.json  # marked "synthetic": true
  profile.<product>.json  # the real product (from POC01)
  manual_sources.<product>.jsonl
  http/                   # recorded responses for adapter tests
tests/
outputs/<run_id>/         # gitignored except one committed demo run
.cache/http/              # gitignored
README.md  pyproject.toml  uv.lock
```

## 4. Data contracts (schemas.py)

All models use `model_config = ConfigDict(extra="forbid")`. Missing values are `None`, never `0`.

### 4.1 Envelope (shared across POCs)
```python
class Market(BaseModel):
    country: str            # ISO 3166-1 alpha-2, e.g. "IN"
    language: str           # BCP 47, e.g. "en" / "hi"

class Envelope(BaseModel, Generic[T]):
    schema_version: Literal["1.0"] = "1.0"
    product_id: str
    run_id: str             # f"{product_id}-{utc:%Y%m%dT%H%M%SZ}-{short_hash}"
    generated_at: datetime  # UTC, serialized ISO 8601 with Z
    market: Market
    status: Literal["complete", "partial", "failed"]
    evidence: list[Evidence]
    limitations: list[str]
    data: T                 # AudienceReport for this POC
```

### 4.2 Evidence
```python
SourceType = Literal["discussion", "qa", "article", "video", "review", "docs", "other"]

class Evidence(BaseModel):
    evidence_id: str        # "ev_" + content_hash[:12]  (stable across reruns)
    url: HttpUrl            # canonical URL
    retrieved_at: datetime
    source_type: SourceType
    excerpt: str            # ≤ 600 chars, PII-scrubbed, verbatim otherwise
    content_hash: str       # sha256 of normalized excerpt
    # extensions (allowed by "evidence records" contract? → confirm; else move to sidecar)
    adapter: Literal["manual", "hn", "tavily", "youtube"]
    query_id: str | None
    published_at: datetime | None
    title: str | None
    domain: str
```
> Open point: the shared contract lists six evidence fields. The extra fields above stay in
> `raw/evidence.jsonl` and are left out of the envelope if other POCs validate strictly.

### 4.3 Input
```python
class ProfileOverrides(BaseModel):
    """Things POC 01 does not provide; filled by a human in the run input."""
    category: str                       # REQUIRED, e.g. "image editor"
    use_cases: list[str] = []           # if empty → derived from POC01 features
    customer_problems: list[str] = []   # if empty → derived from POC01 pain_points
    excluded_terms: list[str] = []      # name collisions, e.g. ["gimp mask", "gimp suit"]

class RunInput(BaseModel):
    product_id: str
    profile_path: Path                  # relative to the input file, e.g. poc01/gimp.product_profile.json
    overrides: ProfileOverrides
    market: Market
    marketing_goal: str                 # e.g. "grow organic adoption among hobby photographers"
    source_urls: list[HttpUrl] = []     # optional user-provided seeds
    synthetic: bool = False
```

Example `fixtures/input.gimp.json`:
```json
{
  "product_id": "gimp",
  "profile_path": "poc01/gimp.product_profile.json",
  "overrides": {
    "category": "image editor",
    "use_cases": ["edit and retouch photos", "create digital artwork", "design icons and mockups"],
    "customer_problems": ["hard to learn", "missing features compared to paid editors"],
    "excluded_terms": ["gimp mask", "gimp suit"]
  },
  "market": {"country": "IN", "language": "en"},
  "marketing_goal": "grow organic adoption among hobby photographers and designers"
}
```
The `use_cases` and `customer_problems` above are **search seeds written by a person**, not
findings. The report says so in `limitations`.

### 4.4 Product profile (consumed, not owned)

**What POC 01 actually writes** (Go model `internal/models/product.go`):
```python
class SourcedClaim(BaseModel):          # mirrors the Go struct exactly
    value: str
    source_url: str
    confidence: Literal["fact", "hypothesis"]

class Poc01Profile(BaseModel):          # extra="ignore" here: we don't own this contract
    product_id: str
    name: str
    website_url: str
    fetched_at: datetime
    positioning: SourcedClaim
    pricing: list[SourcedClaim] = []
    features: list[SourcedClaim] = []
    pain_points: list[SourcedClaim] = []
```

**What the rest of POC 05 uses**, built by `profile.build_profile(poc01, overrides)`:
```python
class ProductProfile(BaseModel):
    product_id: str
    name: str                           # poc01.name
    category: str                       # overrides.category (POC 01 has none)
    description: str                    # poc01.positioning.value
    use_cases: list[str]                # overrides.use_cases or derived (below), ≥1
    customer_problems: list[str]        # overrides.customer_problems or derived (below), ≥1
    features: list[str]                 # poc01.features where confidence == "fact"
    excluded_terms: list[str]
    seed_origin: dict[str, Literal["override", "poc01_fact", "poc01_hypothesis"]]
```

Mapping rules:
- **use_cases**: if not overridden, take `features` with `confidence == "fact"`, cut each at the
  first `:` / `,` / ` including`, lowercase, keep ≤ 8 words. Example: *"High quality photo
  manipulation, including retouching…"* → `high quality photo manipulation`. Tested on the real GIMP file: only 3 of 9 derived
  items are real use cases. The rest are product traits ("actively maintained", "cross-platform
  availability"). So the fallback logs a warning and adds a limitation, and **the demo input
  always sets `overrides.use_cases`**.
- **customer_problems**: if not overridden, take `pain_points`, but **drop sentinel entries**
  like *"The page does not state any pain points"* (regex `does not (state|mention)|not stated|no .* mentioned`).
  All of these are `hypothesis` read from the vendor's homepage, so they are used **only as query
  seeds, never as evidence or findings**.
- POC 01 claims never enter `envelope.evidence`. Our evidence comes only from audience sources.
- Missing `category`, or `use_cases` or `customer_problems` ending up empty → `ProfileError` → exit 2.

**Known POC 01 contract gaps** (recorded in `limitations`, reported to the POC 01 owner):
no use cases, no category, no target market, no shared envelope (`schema_version`, `run_id`,
`status`, `evidence`), and pain points are vendor-page hypotheses rather than customer evidence.

### 4.5 Report data
```python
Intent = Literal["learning", "comparison", "purchase", "troubleshooting"]
Basis  = Literal["observed", "inferred"]

class PainPoint(BaseModel):
    id: str                      # "pp_<slug>"
    statement: str               # normalized problem statement
    theme: str
    intents: list[Intent]
    evidence_ids: list[str]      # ≥1, all must exist in envelope.evidence
    quotes: list[str]            # verbatim substrings of the cited excerpts
    sample_count: int            # distinct evidence items in this run
    distinct_domains: int
    basis: Literal["observed"] = "observed"

class AudienceSegment(BaseModel):
    id: str                      # "seg_<n>"
    use_case: str
    pain_point_ids: list[str]
    evidence_ids: list[str]
    confidence: Literal["low", "medium", "high"]
    hypothesis: str              # "People who … and struggle with …"
    basis: Literal["inferred"] = "inferred"
    supported: bool              # meets the support threshold (§7.4)

class Community(BaseModel):
    id: str
    platform: str                # "youtube", "reddit", "quora", "stackexchange", "forum:<domain>"
    name: str                    # e.g. "r/xyz", channel name, forum section
    url: HttpUrl
    audience_ids: list[str]
    evidence_ids: list[str]
    rules_url: HttpUrl | None
    rules_status: Literal["verified_manual", "unverified", "unavailable"]

class ChannelRecommendation(BaseModel):
    name: str
    audience_ids: list[str]
    rationale: str
    participation_rules: list[str]
    suggested_format: str
    effort: Literal["low", "medium", "high"]
    evidence_ids: list[str]
    fit: ChannelFit              # ordinal sub-scores, see §8

class KPI(BaseModel):
    name: Literal["qualified_traffic", "attributed_installs", "downstream_subscriptions"]
    measurement: str             # e.g. "UTM-tagged link → web analytics"
    attribution_available: bool | None   # None = unknown
    baseline: None = None        # never invented
    target: None = None

class ContentOpportunity(BaseModel):
    id: str
    topic: str
    intent: Intent
    channel: str
    audience_id: str
    proposed_action: str         # helpful content; never "post in N communities"
    kpis: list[KPI]
    evidence_ids: list[str]
    handoff: str | None          # e.g. "comparison angle → POC competitor team"

class Coverage(BaseModel):
    queries_planned: int
    queries_executed: int
    requests_used: int
    request_budget: int
    adapters: dict[str, Literal["ok", "skipped_no_key", "quota_exhausted", "blocked", "error"]]
    evidence_retrieved: int
    evidence_kept: int
    dropped: dict[str, int]      # {"duplicate_url":…, "near_duplicate":…, "irrelevant":…, "robots_disallowed":…}

class AudienceReport(BaseModel):
    coverage: Coverage
    audience_segments: list[AudienceSegment]
    pain_points: list[PainPoint]
    communities: list[Community]
    channel_recommendations: list[ChannelRecommendation]
    content_opportunities: list[ContentOpportunity]
```

**Cross-field validators on the envelope** (these are the "unsupported claims" guard):
- every `evidence_ids` entry anywhere in `data` resolves to an `Evidence` in `envelope.evidence`;
- every `PainPoint.quotes[i]` is a substring of one of its cited excerpts;
- `pain_point_ids`, `audience_ids` and `audience_id` resolve within the report;
- `sample_count == len(set(evidence_ids))`;
- no numeric field named like `*_size`, `reach`, `ctr`, `conversion*` appears anywhere (schema
  makes this impossible already; a test enforces it).

## 5. Query generation (queries.py)

Input is profile + market + goal. Output is `QueryPlan(queries: list[Query])` with a hard cap
(`max_queries`, default 20).

```python
class Query(BaseModel):
    id: str; text: str; adapter: str
    seed: Literal["use_case", "problem", "seed_url"]
    intent_hint: Intent
```

Templates (filled for each use case or problem, in the market language):

| intent | template examples |
|---|---|
| troubleshooting | `"{problem}" how to fix`, `{use_case} not working` |
| learning | `how to {use_case}`, `{use_case} tips for beginners` |
| comparison | `best app for {use_case}`, `{category} alternatives` (only a few; competitor depth belongs to another POC) |
| purchase | `is {category} app worth it`, `{category} app subscription` |

Rules: deduplicate by normalized text, append `excluded_terms` as negatives where the adapter
supports them, round-robin across intents so the cap doesn't consume every template of the
first intent, and order deterministically (same input gives the same plan).

**Product-name queries for community search:** adapters like HN search by keyword, so generic
queries return noise. For those adapters, also add `{name} {use_case}` and `{name} problem`,
using a short name (`GIMP`, not the full POC 01 name). Then the relevance gate (§7.1) must still pass.
The existing Go `poc07-social` search for GIMP ran the query `"inkwell"` and ranked an unrelated
RSS reader as "high impact". The relevance gate is what stops that from happening here.

## 6. Collection (adapters + http.py)

### 6.1 Adapter protocol
```python
class SourceAdapter(Protocol):
    name: str
    def available(self) -> AdapterStatus: ...          # key present? quota left?
    def fetch(self, q: Query, budget: Budget) -> AdapterResult: ...

class AdapterResult(BaseModel):
    status: AdapterStatus
    items: list[RawItem]      # url, title, excerpt, published_at, adapter, query_id
    errors: list[str]
```

| Adapter | Source | Notes |
|---|---|---|
| `manual` | `fixtures/manual_sources.<product>.jsonl` + `input.source_urls` | Always available. A curated line is `{url, excerpt, title?, published_at?, note?}`. For a seed URL with no excerpt, the page is fetched once (robots-checked) and `<title>`, meta description and the first relevant paragraphs are pulled out with BeautifulSoup. **This is the primary path for Reddit, Quora and similar sites**: a person pastes the public excerpt and URL. |
| `hn` | Hacker News Algolia API `https://hn.algolia.com/api/v1/search` | Public, no key, free. Search with `tags=(story,comment)`. Excerpt = `title` + `story_text`/`comment_text` (HTML stripped with BeautifulSoup). The `author` field is **never stored**. URL = `https://news.ycombinator.com/item?id=<objectID>`. `points`/`num_comments` are **not used** for ranking. Good for tech-leaning audiences only, which the report says. |
| `search` | Tavily (if `TAVILY_API_KEY`) | Returns URL + snippet. The snippet becomes the excerpt; we don't scrape the target page beyond that unless robots allows and it's a permitted public page. |
| `youtube` | YouTube Data API v3 (if `YOUTUBE_API_KEY`) | `search.list` (100 units) → `videos.list` (1 unit) for title, description and publishedAt only. Comments are **off by default** (personal-data risk). Quota counted locally. |

### 6.2 HTTP policy (http.py)
- `httpx.Client(timeout=10s, follow_redirects=True, headers={"User-Agent": "audience-poc/0.1"})`. Generic UA, no contact details.
- Retry only on timeout, connection error and 5xx: max 3 attempts, backoff `0.5·2^n + jitter`.
- **403 / 429 / quota error → no retry**: mark the adapter `blocked` / `quota_exhausted`,
  stop that adapter for the run, continue with the others, and set run status to `partial`.
- `robots.txt` checked with `urllib.robotparser` before any page fetch (cached per host).
- Disk cache `.cache/http/<sha256(method+url+params)>.json` with TTL (default 7 days). Cache
  hits don't use up the budget.
- `Budget(max_requests=40, per_adapter={...})`: a global request counter. When it runs out,
  the remaining queries are recorded as not executed and the status becomes `partial`.
- Secrets come only from env vars and are never logged or written to outputs.

## 7. Evidence normalization and analysis

### 7.1 evidence.py
1. **Canonical URL**: lowercase scheme and host, drop `www.`, strip fragment, drop tracking params
   (`utm_*`, `fbclid`, `gclid`, `ref`, `si`, `feature`), sort the remaining params, drop trailing `/`.
   Special cases: `youtu.be/ID` and `m.youtube.com` → `youtube.com/watch?v=ID`; `old.`/`np.`
   reddit → `reddit.com`; AMP paths → canonical where it's clear.
2. **PII scrub**: remove `u/name`, `@handle`, emails and phone numbers from excerpts, replacing them with `[user]` etc.
3. **Exact dedupe**: same canonical URL → keep the earliest retrieval and merge `query_id`s.
4. **Near-dup / syndication**: 5-word shingle Jaccard ≥ 0.8 between excerpts → keep one
   (prefer the original domain or the earliest `published_at`) and record `near_duplicate`.
5. **content_hash** = sha256 of the excerpt after lowercasing and collapsing whitespace.
   `evidence_id = "ev_" + hash[:12]`.
6. **source_type** from domain/path rules (`reddit|forum|community` → discussion, `quora|stackexchange`
   → qa, `youtube` → video, `play.google|apps.apple` → review, `/docs|/help` → docs, else article).
7. **Relevance gate**: score = overlap of excerpt tokens with profile terms (use cases, problems,
   category, features). Below the threshold, or containing an `excluded_term` without a
   profile term → drop as `irrelevant`. Dropped items stay in `derived/dropped.jsonl`
   with a reason, which keeps coverage auditable.

### 7.2 Pain-point and intent extraction (audience.py, rule path)
- `lexicon/patterns.yaml` holds regex families such as:
  - pain: `struggl(e|ing) (with|to)`, `can't|cannot|unable to`, `frustrat`, `hate (that|when)`,
    `waste(s|d)? (time|money)`, `too (expensive|complicated|slow)`
  - troubleshooting: `not working`, `error`, `crash`, `how (do|can) i fix`
  - learning: `how (do|to)`, `beginner`, `tutorial`, `tips`
  - comparison: `\bvs\.?\b`, `alternative(s)? to`, `better than`, `which (one|app)`
  - purchase: `worth (it|paying)`, `subscription`, `price`, `free trial`, `recommend.*app`
- Each match yields `(evidence_id, sentence, intent[], matched_problem?)`, where
  `matched_problem` is the profile problem with the highest token overlap. The sentence is
  kept as a verbatim quote.

### 7.3 Themes
- Rule path: group extractions by `matched_problem`. Unmatched extractions are clustered by
  keyword Jaccard (single-link, threshold 0.35), and each cluster is labelled by its top
  distinctive terms.
- Model path (optional): the clusters and quotes go to Ollama, which may only propose a
  `theme` label and `statement`. It can't add evidence.
- `sample_count`, `distinct_domains` are counted, never estimated.

### 7.4 Segments (always `basis="inferred"`)
- Candidate = `(use_case × theme)` pairs that share evidence.
- Confidence rubric (fixed and documented in the report's limitations):
  - **high**: ≥ 4 distinct evidence items, ≥ 3 distinct domains, ≥ 2 source types
  - **medium**: ≥ 2 items from ≥ 2 domains
  - **low**: anything else
- `supported = confidence in {medium, high}`. The acceptance target is ≥ 3 supported segments
  *if the evidence permits*. If fewer qualify, the report says so instead of lowering the bar.
- The hypothesis text is templated (`"People trying to {use_case} who report {theme}"`). There
  are no demographic attributes, by construction.

### 7.5 LLM integration (llm.py, optional)
- `--llm none|ollama:<model>`; default `none`.
- Calls use Ollama `format=<JSON schema>` and temperature 0. The response is parsed with Pydantic.
- **Prompt-injection handling**: excerpts go inside clearly delimited data blocks, the system
  prompt says the content is untrusted data, and the model can only return IDs and labels.
  Each returned `evidence_id` must be in the input set and each quote must be a verbatim
  substring. Anything else is dropped.
- Malformed JSON or a failed validation → one retry → fall back to the rule output and add a
  limitation such as `"LLM output rejected for N batches"`.

## 8. Channels and content (channels.py)

### 8.1 Channel catalog (`catalog/channels.yaml`, curated by hand)
```yaml
- name: youtube_owned
  platform: youtube
  ownership: owned
  formats: [how-to video, short explainer]
  participation_rules: ["Publish on the product's own channel", "Follow YouTube spam & deceptive practices policy"]
  base_effort: high
- name: reddit_community_answers
  platform: reddit
  ownership: community
  participation_rules: ["Read each subreddit's rules before posting", "Disclose affiliation", "No link drops; answer the question in-thread", "Many subs restrict self-promotion"]
  base_effort: medium
- name: quora_answers
- name: blog_seo
- name: stackexchange_answers
- name: niche_forum:<domain>   # generated from observed domains
```
Platform rules here are a **summary to check manually**. For a community found in evidence,
`rules_url` gets filled with the conventional rules location (e.g. `/r/x/about/rules`) and
`rules_status="unverified"` until a person confirms it.

### 8.2 Communities
These are derived only from evidence URLs (subreddit path, forum section, YouTube channel of a
video, Stack Exchange site) and are never searched for directly. Each community needs at least
one kept evidence item.

### 8.3 Channel fit (ordinal, no fake precision)
```python
class ChannelFit(BaseModel):
    relevance: Literal[0,1,2,3]       # supported segments with evidence on this platform
    evidence_strength: Literal[0,1,2,3]  # count bucket: 0, 1, 2–3, ≥4 items
    rules_risk: Literal["low","medium","high"]   # community + self-promo limits → higher
    effort: Literal["low","medium","high"]
```
Ranking is lexicographic: `(relevance, evidence_strength, -rules_risk, -effort)`. Channels with
`evidence_strength == 0` aren't recommended; they go into limitations as "not observed in sample".

### 8.4 Content opportunities
For each supported segment × its dominant intent × the best-ranked channel where it was observed:

| intent | suggested format | proposed_action pattern |
|---|---|---|
| troubleshooting | FAQ / help article, short fix video | "Publish a step-by-step guide on {theme}; answer existing threads where it genuinely helps, with disclosure" |
| learning | tutorial, beginner series | "Create a beginner guide to {use_case}" |
| comparison | neutral explainer | content idea only; `handoff="competitor POC"` |
| purchase | pricing/value explainer | "Clarify what's free vs paid for {use_case}" |

Each opportunity carries the three KPIs with `measurement` filled (UTM link, store campaign
link, subscription event), `attribution_available=None` unless the input says otherwise, and
`baseline/target = null`. Target: 3 experiments if evidence permits.

## 9. CLI and outputs

```bash
uv run audience run --input fixtures/input.<product>.json \
    --adapters manual,youtube,search --max-queries 20 --max-requests 40 \
    --llm none --out outputs/
uv run audience validate outputs/<run_id>/report.json
```

Run directory:
```text
outputs/<run_id>/
  input.json          # copy of validated input
  queries.json
  raw/evidence.jsonl  # retrieved items before derivation
  derived/evidence.json  derived/dropped.jsonl  derived/extractions.json
  report.json         # Envelope[AudienceReport], validated before write
  summary.md          # human summary: coverage, segments, channels, experiments, limitations
  run.log
```

Status and exit codes:

| Situation | status | exit |
|---|---|---|
| All adapters ok, budget not exhausted | complete | 0 |
| Some adapter blocked or skipped, budget hit, or < 3 supported segments | partial | 0 |
| Invalid input / profile missing required fields | — (no report) | 2 |
| Zero evidence kept, or report fails validation | failed (report written with empty data) | 1 |

Limitations are always populated, for example: sample size and source mix, adapters not used,
"counts describe this sample only", "community rules not manually verified", "attribution
unavailable".

## 10. Test plan (pytest, offline)

All network access is mocked with `httpx.MockTransport` or recorded fixtures in `fixtures/http/`.

| Acceptance item | Test |
|---|---|
| duplicate URLs | `test_canonical_url_variants` (utm, youtu.be, trailing slash, www) collapse to one; `test_near_duplicate_syndication` |
| irrelevant sources | `test_relevance_gate_drops_offtopic`; dropped item appears in coverage with reason |
| unavailable API | no key → `skipped_no_key`; 429 → `quota_exhausted`, no retry, status `partial`; 5xx → retried 3× with backoff (time patched) |
| empty evidence | zero kept → status `failed`, exit 1, empty data lists, limitations explain it |
| malformed model output | invalid JSON, unknown evidence_id and non-substring quote → each rejected, fallback to rules |
| unsupported claims | envelope validator rejects dangling evidence_id, fabricated quote, segment with no evidence |
| missing product fields | profile without `use_cases` → exit 2 with a clear message |
| extras | query cap and determinism; robots disallow honoured; PII scrub; cache hit doesn't spend budget; schema has no size/metric fields; end-to-end run on synthetic fixture produces a valid report (golden file) |

## 11. Delivery plan

| Day | Deliverable |
|---|---|
| 1 | Repo scaffold (uv, pyproject, lock), `schemas.py`, `profile.py` + POC01 mapping, `queries.py`, tests for profile and queries |
| 2 | `http.py` (retry, cache, robots, budget), manual adapter + curated source file for the real product, optional YouTube and Tavily adapters, `evidence.py` + dedupe tests |
| 3 | Lexicon, extraction, themes, segments, envelope validators, optional Ollama path |
| 4 | Channel catalog, communities, ranking, content opportunities, CLI, summary.md, remaining tests |
| 5 | Real-product demo run committed to `outputs/`, README (setup, limitations, source terms), handoff notes |

## 12. Open questions

1. **Product:** defaulting to `gimp` (only product with profile + competitor report). Confirm it, or
   name the company product to use. Note `data/inkspace/` looks like a typo duplicate of `inkscape`.
2. **Market:** defaulting to `IN` / `en`. Confirm.
3. **API access:** are Tavily or YouTube keys available and permitted for this use? If not, the
   manual adapter is the only collection path, and curating 30–60 public excerpts becomes Day 2 work.
4. **Ollama:** which local model, if any? (Design works without one.)
5. **Evidence extension fields:** can the shared evidence record carry `adapter`, `domain`,
   `title`, or should they stay in a sidecar?
6. **Attribution:** is there any existing UTM / store-campaign / subscription-event tracking to
   reference in KPIs?

## 13. Relationship to the earlier POCs (Go `growth-intelligence` repo)

| Topic | Decision |
|---|---|
| Language | POC 05 is Python as the spec says, in this folder, **separate** from the Go repo. |
| Integration | **Files only.** POC 01's `data/<id>/product_profile.json` is copied into `fixtures/poc01/` and read from there. We write only our own `outputs/<run_id>/report.json`. No code dependency on the Go repo. |
| POC 01 contract | Parsed with `Poc01Profile` (§4.4), which mirrors the Go struct. A contract test runs against the real `data/gimp/product_profile.json` so we notice if POC 01 changes shape. |
| POC 07 social / POC 08 creator (Go) | Not reused. They rank by upvotes/comments, use a hand-set `relevance` number, and POC 08 stores creator handles, subscriber counts and *estimated CPM*. POC 05 rules forbid engagement-metric ranking and personal profiles. We take only the idea of the HN Algolia API. |
| POC 04 competitor / POC 05-ASO (Go) | Out of scope for us (the spec says don't duplicate). Comparison-intent ideas get `handoff="competitor POC"`. |
| Numbering | The Go repo uses `poc05` for ASO. Our POC 05 is audience; call the package `audience` and refer to it as "POC 05 Audience" to avoid confusion. |
| Envelope | POC 01–12 outputs don't use the shared envelope. We do, and list the gap as a limitation. |
| Secrets | The Go repo's `.env.example` contained what looks like a real API key. It must be revoked and blanked. POC 05 reads keys only from env vars and never copies `.env` files. |

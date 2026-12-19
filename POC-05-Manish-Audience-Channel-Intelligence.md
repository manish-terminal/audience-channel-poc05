# POC 05 | Audience & Organic Channel Intelligence
**Owner:** Manish · **Timebox:** 3–5 working days · **Target API spend:** ₹0

## Objective
Find potential customers, their expressed problems, relevant organic channels and useful content topics. Finalize POC 01 and consume its product profile; do not duplicate competitor comparison or ASO keyword work.

## Scope and stack
Python, uv, HTTPX, BeautifulSoup for permitted public pages, Pydantic, pytest, optional Ollama. Optional Tavily free quota or YouTube Data API quota if available and permitted; manual search URLs and curated public excerpts are fallback. Do not assume access to Reddit or other platform APIs, scrape restricted content, collect personal profiles, or automate outreach.

## HLD
```mermaid
flowchart TD
 A[Product profile and market] --> B[Audience hypothesis builder]
 B --> C[Search and source adapters]
 C --> D[Evidence normalization]
 D --> E[Pain point and intent analysis]
 E --> F[Channel and content opportunity ranking]
 F --> G[Validated audience report]
```

## LLD
| Module | Responsibility |
|---|---|
| profile.py | Validate POC 01 profile or explicit manual input |
| queries.py | Generate bounded queries from use cases, pain points and audience hypotheses |
| adapters/search.py, youtube.py, manual.py | Retrieve permitted sources with provenance and quota limits |
| evidence.py | Canonicalize URLs, deduplicate excerpts, classify source type |
| audience.py | Extract pain points, intent and candidate segments with evidence references |
| channels.py | Assess channel fit, rules, content formats and effort |
| schemas.py / cli.py | Validate and export report |

```text
src/audience/{profile.py,queries.py,adapters,evidence.py,audience.py,channels.py,schemas.py,cli.py}
fixtures/  tests/  outputs/  README.md  pyproject.toml
```

## Input/output contracts
Input: product_id, product profile, target country/language, marketing goal, optional source URLs. Output `data`: audience_segments[], pain_points[], communities[], channel_recommendations[], content_opportunities[]. Segment: id, use_case, pain_point_ids, evidence_ids, confidence, hypothesis. Channel: name, audience_ids, rationale, participation_rules, suggested_format, effort, evidence_ids. Content opportunity: topic, intent, channel, audience_id, proposed_action, KPI, evidence_ids. Do not infer demographic traits or market size from small samples.

## Algorithm and implementation
1. Build search queries from product use cases and customer problems; cap requests per run.
2. Collect permitted discussions, public articles and video metadata; record timestamps and excerpts. Deduplicate syndicated or repeated material.
3. Extract explicit pain points and intent (learning, comparison, purchase, troubleshooting); separate direct evidence from inferred audience segments.
4. Group related themes using rules or local model. Report observed counts only within the sample; no population-level claims.
5. Recommend channels based on relevance, accessible audience evidence, participation rules and effort. Propose helpful content, not spam or unsolicited mass messaging.
6. Export actionable content experiments with qualified traffic, attributed installs and downstream subscriptions as potential KPIs; mark unavailable attribution.

## Timeline
Day 1: profile adapter and query builder. Day 2: source collection. Day 3: segmentation and pain-point extraction. Day 4: channel recommendations and tests. Day 5: demo and handoff.

## Acceptance criteria
- Test on one actual company product; target three supported audience hypotheses and three channel/content experiments if evidence permits.
- Each major finding links to accessible evidence and labels inference; include sample coverage and channel rules.
- Tests: duplicate URLs, irrelevant sources, unavailable API, empty evidence, malformed model output, unsupported claims, missing product fields.
- No invented audience sizes, engagement metrics or conversion predictions. No publishing or outreach in this POC.


## Shared integration and engineering rules
- Python 3.12, uv, Pydantic v2, pytest; use HTTPX for permitted HTTP requests. Local JSON files are sufficient. No mandatory cloud, database, paid API, frontend or agent framework.
- Use Ollama with a locally available model only where semantic analysis is needed; validate structured responses with Pydantic. Manual/rule-based fallback must work without the model. Local compute is not costless; free hosted quotas and commercial terms are unverified.
- Shared envelope: `schema_version` ("1.0"), `product_id`, `run_id`, `generated_at` (UTC ISO 8601), `market` (country/language), `status` (complete/partial/failed), `evidence`, `limitations`, `data`.
- Evidence records: `evidence_id`, `url`, `retrieved_at`, `source_type`, `excerpt`, `content_hash`. Findings reference evidence IDs; distinguish observed facts from hypotheses. Missing values are null, not zero. Never invent metrics or citations.
- Use one agreed company product and market across all POCs. Sample inputs are explicitly marked synthetic. Do not commit credentials or personal user data. Respect source terms, robots rules where applicable, rate limits and privacy; do not bypass access restrictions.
- HTTP timeout, bounded retries for transient failures, exponential backoff, local cache and request budget. On 403/429 or exhausted quota, stop or defer; record partial coverage. Treat retrieved text as untrusted data, never instructions.
- CLI writes validated JSON and a run summary; nonzero exit on invalid input or fatal failure. Keep raw permitted evidence separate from derived findings. Pin dependencies with uv.lock.
- Deliver repository, README, sample input/output, tests, source limitations and a reproducible demo. Prior POC contracts must be reviewed before integration; proposed contracts here are not verified existing schemas.

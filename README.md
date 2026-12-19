# POC 05: Audience & Organic Channel Intelligence

Finds where a product's potential users state problems, which public channels they use, and
which helpful content experiments are worth testing. Every finding cites evidence IDs, and
inferences are labelled as inferences. Rule-based; no paid APIs; no posting or outreach.

## Setup
```bash
uv sync
uv run pytest            # offline; never touches the network
```

## Run
```bash
# Offline, using curated sources (needs fixtures/manual_sources.gimp.jsonl)
uv run audience run --input fixtures/input.gimp.json --adapters manual --out outputs/

# Hacker News search (public API, no key; needs network)
uv run audience run --input fixtures/input.gimp.json --adapters manual,hn --out outputs/

# Check a report against the contract
uv run audience validate outputs/<run_id>/report.json
```

Exit codes: `0` ok (complete or partial), `1` failed (no evidence, or report failed validation),
`2` invalid input or profile.

## Input
`fixtures/input.gimp.json`. `profile_path` is relative to the input file and points at POC 01's
output (`fixtures/poc01/gimp.product_profile.json`). POC 01 has no use cases, category or market, so
they go in `overrides`. Without `overrides.use_cases`, use cases are guessed from POC 01 features and
a warning is recorded.

## Output (`outputs/<run_id>/`)
- `report.json`: the validated envelope (`schema_version` 1.0)
- `summary.md`: a readable summary for the team
- `raw/evidence.json`: retrieved items, before cleaning
- `derived/`: cleaned evidence, dropped items with reasons, extractions
- `queries.json`, `profile.json`, `input.json`: what this run used

## Sources and limits
- **manual**: curated public excerpts in `fixtures/manual_sources.<product>.jsonl`. Our main source.
- **hn**: Hacker News via the public Algolia API. Never stores authors; never ranks by points.
- **search / youtube**: not implemented in this build. Requested without a key, they are reported as `skipped_no_key`.
- Respects robots.txt, stops on 403/429, uses a 7-day cache, and has a per-run request budget (cache hits don't count).
- Relevance gate: an excerpt must mention the product name, plus at least two profile terms.

## Known limits
- Counts describe the sample only, not the population.
- Intent and pain labels are keyword rules and can be wrong. Spot-check the quotes.
- Theme labels are rough.
- Channel rules are summaries in `src/audience/catalog/channels.yaml` and are not verified.
- HN skews technical.

# CodePilot AI — Adaptive Conversational Context Management

**Implementation status snapshot:** 7 December 2026  
**Purpose:** technical progress report and presentation evidence plan  
**Repository revision:** use the value shown by `git rev-parse --short HEAD` when preparing the final submission.

## Summary

CodePilot has a repository indexing and evidence-grounded question-answering workflow. The conversational extension stores per-repository conversations and independent strategy histories, rewrites clear follow-up references for the Complete CodePilot path, and retrieves older relevant turns as conversation-only context in the Hybrid and Complete paths. This increment adds incremental, versioned summaries of older turns, deterministic context allocation, exact message and same-file code deduplication, commit-safe exact-query evidence reuse, stage-level traces, usage rollups, and ablation controls. Summary facts retain source-turn references and a verbatim quote validated against the source transcript. Summaries and memories are explicitly not repository evidence; source citations continue to come from indexed repository chunks.

## Phase implementation status

| Phase | Status at this checkpoint | Evidence / limitation |
|---|---|---|
| 1 Persistent conversation infrastructure | Complete | Conversation/turn/message/usage persistence; migrations 0008–0010. |
| 2 Context-aware query rewriting | Complete | Complete CodePilot only; conservative gate and usage ledger. |
| 3 Semantic conversation-memory retrieval | Complete | Conversation/repository/approach scoped memory with commit provenance. |
| 4 Adaptive conversation summarization | Implemented, unit verified | Incremental, versioned, transcript-validated facts and cost/savings fields; provider-backed quality still unmeasured. |
| 5 Context deduplication and evidence reuse | Implemented with limits | Exact within-file duplicate-code removal and exact-query reuse guarded by commit plus active chunk IDs; semantic overlap handling remains MMR heuristic. |
| 6 Dynamic token allocation | Implemented heuristic | Intent-based deterministic allocator and explicit reserves; thresholds not empirically calibrated. |
| 7 Integrated adaptive pipeline | Integrated and unit verified | Visible stage trace; full live failure/concurrency validation remains. |
| 8 Accounting and observability | Implemented for recorded calls | Auxiliary usage aggregates and shared-cost reconciliation; component token categories and configured-rate cost are estimates. |
| 9 Frontend consolidation | Implemented | Ablations, context/summarization inspectors, stage traces, and cumulative metrics; accessibility review/screenshots pending. |
| 10 Multi-turn experiment framework | Implemented starter | Scenario runner, normalized cited-file scoring with labels, and descriptive repeat-run analyzer; no labeled study data collected. |
| 11 Ablation studies | Exploratory repeated study completed; quality validation pending | Seven conditions (full plus six component removals), 3 randomized replicates each, paired descriptive analysis, raw exports and reviewer-rating templates. Results are in [PHASE_11_ABLATION_RESULTS.md](PHASE_11_ABLATION_RESULTS.md); no independent quality labels or reviewer ratings were supplied. |
| 12 Research/production hardening | Documentation prepared; validation incomplete | Method/limitations/run instructions are documented. Live repeated runs, security/accessibility review, and deployment validation remain. |

These statuses intentionally distinguish code from research validation. Do not describe Phase 12 as production-validated: its documentation is prepared, but live repeated experiments and broader operational review remain.

## Method and provenance

- Repository evidence comes from indexed code chunks and citation validation.
- Conversation history, summaries, and semantic memories can resolve references and carry user decisions, but must never be presented as repository source evidence.
- Summary facts are accepted only when the cited source turn exists and the normalized quote occurs in that source transcript (or in an already validated prior fact).
- Summaries are append-only versions keyed by conversation and strategy branch; original turn records are retained.
- The Complete CodePilot allocator prioritizes summary/memory for dependent follow-ups and recent whole-turn groups, removes exact duplicate role/content messages, and records tokens before/after, duplicates, omitted messages, remaining repository budget, and utilization.
- The Traditional and Hybrid branches remain controls with their intended distinct context behavior; the allocator is applied to Complete CodePilot only.
- Human answer quality and evidence quality are not auto-scored. File/chunk precision/recall require supplied ground truth; no labels or results are inferred by the runner.

## Verification performed

- `./.venv/bin/python -m compileall -q app models migrations tests` — passed.
- `./.venv/bin/python -m pytest tests/unit -q` — 104 passed; one existing AnyIO/Pytest deprecation warning.
- `cd frontend && npm run build` — passed.
- `./.venv/bin/python -m compileall -q app models migrations tests scripts` — passed.
- `git diff --check` — passed.
- `docker --context desktop-linux compose up --build -d api` — succeeded.
- The API started with Alembic migration `0011_conversation_summaries` applied and `GET /health` returned `{"status":"ok"}`.
- The live Phase 11 study completed 210 turns across 21 condition runs at repository commit `512514a36aeb40d2ae468dc3bdb7acedcb2d7df2`. The exact results and exclusions are in [PHASE_11_ABLATION_RESULTS.md](PHASE_11_ABLATION_RESULTS.md). No independent quality labels or reviewer scores were provided, so no answer-quality gains are claimed.
- Browser capture was unavailable in this run. Insert real screenshots from the populated `localhost:5173` origin using the checklist in `deliverables/README.md`; do not use mock screenshots.

## Reproducible multi-turn run

1. Confirm the API is healthy. The scenario is preconfigured for completed `eshwar004/CodePilot` at commit `512514a36aeb40d2ae468dc3bdb7acedcb2d7df2`; update its repository UUID to test another repository.
2. Run `./.venv/bin/python scripts/run_conversation_experiment.py datasets/conversations/context_followups.json`.
3. The included ten-turn scenario uses one Complete CodePilot branch so the summary threshold can be reached without tripling the demo calls. It repeats one standalone retrieval query to exercise commit-safe evidence reuse. The runner submits each prompt in sequence and exports exact API responses to `evaluation_runs/<scenario>-<timestamp>/results.json`, metric rows in `metrics.csv`, and a reviewer-rating template.
4. To summarize multiple CSV runs, run `./.venv/bin/python scripts/analyze_conversation_runs.py evaluation_runs/*/metrics.csv --output evaluation_runs/repeat-summary.json`. Preserve raw runs. Record repository commit SHA, model/pricing configuration, and run timestamp with any chart. Do not infer answer correctness without human labels.

## Limitations and next steps

1. Add retry/failure/rollback integration coverage for summaries and their usage-ledger rows.
2. Extend evidence reuse with file-level change invalidation if indexing later supports partial commit snapshots; current cache requires the same full commit and active chunk IDs.
3. Tune context allocation only from repeated, predeclared experiments; publish settings and unfavorable outcomes.
4. Follow [ABLATION_PROTOCOL.md](ABLATION_PROTOCOL.md) to run the full pipeline and six single-component ablations in randomized repeated order; preserve all raw outcomes and completed reviewer ratings.
5. Build a curated multi-turn dataset with independently labeled relevant files and human-rated answer/citation quality.
6. Run at least several repeated trials per condition on the same repository commit and report dispersion, not just one timing.
7. Complete accessibility, responsive, security, and end-to-end review. Capture real screenshots of app state, citations, summary provenance, and evaluation output.

## Presentation claims supported now

Supported: persistent branch-specific history; conservative rewriting; scoped semantic memory; source-attributed summaries; exact message and same-file code deduplication; budget allocation and stage trace; exact-query evidence cache guarded by commit/chunk validation; switchable ablations; API-backed scenario exports and descriptive repeat-run analysis.

Not supported yet: claims that the new strategy improves accuracy, lowers cost, wins an ablation, or is statistically superior; claims of a production security audit or fully validated Phase 12; or any quality score that lacks independent labels. Expected relevant paths score cited files, not retrieved/ranked/selected candidate files; those need independent labels and result-path instrumentation.

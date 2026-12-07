# Adaptive Conversation Context Roadmap

This file tracks the 12-phase conversational-context roadmap. Status reflects code present and locally verified as of 2026-12-07; partial items are not research-complete.

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | Persistent conversation infrastructure and conversational baselines | Complete |
| 2 | Context-aware query rewriting | Complete |
| 3 | Semantic conversation-memory retrieval | Complete |
| 4 | Adaptive conversation summarization | Implemented and unit verified; provider-backed multi-turn benefit still needs measurement |
| 5 | Context deduplication and repository evidence reuse | Exact message/code dedup and exact-query cache with commit/chunk validation; overlap detection remains heuristic |
| 6 | Dynamic token-budget allocation | Implemented deterministic question-aware allocation and overflow metrics; thresholds are configurable heuristics, not empirically tuned |
| 7 | Integrated adaptive pipeline | Integrated for Complete CodePilot with visible stage trace and stage skips; external provider/error-path integration still needed |
| 8 | Token, cost, and observability accounting | All persisted provider calls roll up by stage; component token breakdowns remain estimates; cost is estimated, not billed |
| 9 | Frontend consolidation | Ablation selector, summary/context/evidence inspectors, execution trace, costs, and usage trend added; full accessibility review remains |
| 10 | Multi-turn experimental framework | Scenario runner exports API responses, cited-file metrics when labels exist, and CSV; repeated-run descriptive analyzer added |
| 11 | Ablation studies | Complete for an exploratory single-scenario study: 3 randomized replicates across 7 conditions, paired descriptive analysis, raw responses, and reviewer templates; independent quality labels/ratings remain pending |
| 12 | Research analysis and production hardening | Reproduction/reporting guidance and explicit limitations documented; security review, populated screenshots, and live repeated runs remain |

The application changes and local checks do not establish that conversational quality improves. Phase 11 now has provider-backed exploratory measurements for one scenario; independent quality ratings and broader scenarios are still absent. Phase 12 is documented and prepared, not fully validated in a deployed production setting.

## Phase 1 — Conversation infrastructure and conversational baselines

### Delivered

- Added PostgreSQL/SQLAlchemy entities for conversations, approach-specific threads, turns, assistant messages, and per-call usage records. Cascades and uniqueness constraints cover repository deletion, one thread per approach, one result per approach per turn, turn numbering, idempotency keys, and usage attempt records.
- Added Alembic migration `0008_conversation_infrastructure`.
- Added conversation APIs for create, list, read, rename, delete, submit turn, read turn, and cumulative metrics.
- Each conversation belongs to a completed repository and captures the repository commit, token budget, model, selected approach/mode, and sliding-window setting.
- Normal mode executes the selected approach. Comparison mode executes all three approaches with independent assistant histories. The user question is stored once on the canonical turn; each approach has an independent response thread.
- Experiment 1 receives all previous turns; if the resulting prompt and repository evidence exceed the configured budget, it returns an explicit overflow failure rather than silently truncating history.
- Experiment 2 receives the latest configured number of whole turns (default: 4; `CONVERSATION_SLIDING_WINDOW_TURNS`, valid 1–50). Failed assistant turns do not split the window.
- Experiment 3 uses its existing repository query pipeline with full available conversation history. Semantic memory, summaries, deduplication, and adaptive allocation are not claimed or implemented.
- API usage callbacks persist started, completed, and failed provider-call records. Calls with available provider usage use those tokens; fallback estimates are marked estimated. Costs use configured per-million rates, account for cached chat input, and remain unavailable when usage or pricing is unknown. Query embeddings shared by Experiments 1 and 2 in comparison mode are charged once in the shared-cost bucket; other embedding calls are attributed to the approach that made them.
- Turns use idempotency keys and a database lock to reject duplicate active submissions. Approach errors are isolated; successful branch responses remain persisted if another branch fails. API response includes per-approach status and errors.
- Ask CodePilot now supports repository selection, create/select/search/rename/delete conversation, persistent history, follow-up questions, approach selection, comparison mode, per-turn results and metrics, cumulative metrics, source citations, loading/error states, and an API-call usage inspector. Comparison turns refresh while approaches execute so partial results can appear.
- The Evaluation page and its single-turn experiment contract are unchanged.
- Fenced code blocks in answers have a compact code display and copy control. Full Markdown rendering and syntax highlighting are deferred.

### Verification

- `python -m compileall -q app models migrations tests` — passed.
- `python -m pytest tests/unit -q` — 71 passed.
- `npm run build` in `frontend/` — passed.
- Applied migrations `0001`–`0008` successfully to a disposable PostgreSQL 16/pgvector database from empty state.
- Repeated `0008` upgrade from revision `0007` with the conversation tables absent; all Phase 1 tables were created and Alembic reached head.
- Ran a PostgreSQL-backed service lifecycle check with fake (non-billable) strategies: conversation/branch creation, independent full vs sliding-window history, six-turn persistence, idempotent retry, partial branch failure, cumulative metrics, and cascade deletion passed.
- A SQLite `Base.metadata.create_all()` attempt is not a valid migration check here: the existing PostgreSQL full-text index uses `to_tsvector`. It failed for that unrelated dialect reason.

### Known limits and follow-up

- The turn submission endpoint runs synchronously until all selected approaches finish; the frontend polls the persisted turn during that request. A browser disconnect does not cancel server-side work, and retrying the same idempotency key returns the existing turn.
- The current assistants persist responses and structured citations, but rich Markdown features beyond fenced code blocks are not present.
- No multi-user authentication/ownership was introduced; this retains the existing trusted-local-workspace security model.
- Provider-reported usage is only available when the provider returns it. Failed calls can be billable even if no response usage arrives; those cost totals remain unavailable rather than being inferred.
- The Phase 1 migration was applied to the user's active Compose database by rebuilding the API; the database volume and existing rows were retained. Phase 2 uses the existing JSON metrics and usage-record fields, so it adds no database migration.
- Browser integration and real OpenAI calls were not executed in this environment. Full PostgreSQL API tests should be run against a disposable database before using this with important data.

## Phase 2 — Context-aware query rewriting

### Delivered

- Added `ConversationQueryRewriter` for the Complete CodePilot conversational approach. The Traditional and Hybrid baselines continue to retrieve with the original question.
- A deterministic gate skips provider calls when there is no history, the question is self-contained, or it clearly signals a topic change. It calls the rewriter for clear pronoun references and short follow-up fragments.
- The rewrite prompt resolves references using prior turns, preserves exact identifiers/paths and intent, treats transcript content as untrusted, and returns only a standalone retrieval query. It does not produce the answer.
- The original user question remains the question sent to answer generation. The standalone query is used for retrieval, adaptive retrieval, and evidence sufficiency; answer generation still sees the original question and conversation context.
- The rewrite input is guarded by `CONVERSATION_QUERY_REWRITE_INPUT_TOKEN_LIMIT` (default 4000; valid 256–32000). Oversized history, unavailable keys, provider errors, or invalid model output retain the original retrieval query and report a visible `failed` outcome; no silent history truncation occurs.
- Rewrite status, original question, actual retrieval query, reason, latency, input/output tokens, and whether token counts are estimated are persisted in the assistant message metrics and returned by the conversation API. The billable rewrite call is separately recorded in the existing API usage ledger with cached tokens, request ID, pricing config, and estimated cost when known.
- Ask CodePilot exposes each turn's rewrite decision and query in an expandable inspector, adds rewrite status/token/latency rows to comparison, and summarizes cumulative rewriting token, latency, and cost overhead. Missing provider usage or pricing remains `N/A`.
- Single-turn API behavior and the Evaluation page are unchanged; query rewriting is confined to conversational Complete CodePilot.

### Verification

- `python -m compileall -q app models migrations tests` — passed.
- `python -m pytest tests/unit -q` — 81 passed, 1 existing AnyIO/Pytest deprecation warning.
- `npm run build` in `frontend/` — passed.
- Rewriter unit tests cover self-contained questions, no-history/topic-change skips, pronoun resolution, provider usage fields, provider failure fallback, and over-limit history without truncation.
- Response serialization coverage confirms rewrite metadata is included in conversation turn responses.
- Query orchestrator regression test confirms the rewritten retrieval query is used for repository search while the original question remains the answer-generation query.
- Phase 2 adds no schema migration. PostgreSQL end-to-end API calls with a live provider were not run; provider calls are mocked in tests.
- Rebuilt the local Compose API and verified `/health` returns `ok`; Alembic remains at `0008_conversation_infrastructure`.

### Known limits

- The deterministic gate is intentionally conservative and may skip a context-dependent follow-up that contains no clear reference marker. No LLM classifier is used for every turn, avoiding unnecessary calls and overhead.
- If the recent transcript exceeds the configured rewrite input limit, the system uses the original question and reports the failure. Semantic memory narrows older context but does not summarize an oversized recent window.
- Phase 3 now retrieves older relevant turns for the Hybrid and Complete CodePilot branches. Existing persisted turns are not automatically backfilled into the vector memory index.
- The model call and estimated token/cost accounting depend on provider response usage and configured pricing. Failed calls without usage can be billable, so their cost remains unavailable.

## Phase 3 — Semantic conversation-memory retrieval

### Delivered

- Added `ConversationMemory`, one vector-backed record per completed Hybrid or Complete CodePilot turn, carrying the conversation ID, repository ID, approach, source turn, source repository commit, bounded Q&A excerpt, embedding vector, and embedding model.
- Added Alembic migrations `0009_conversation_memory` and `0010_memory_excerpt`. Memories cascade with conversation, repository, or source-turn deletion. A scoped B-tree index isolates conversation/repository/approach and a uniqueness constraint prevents duplicate turn memories. Long memories are stored as visibly marked bounded excerpts.
- Hybrid and Complete CodePilot branches now use the latest configured whole-turn window plus up to three older semantically relevant memories. Traditional RAG remains a full-history control. Query vectors include the current question and bounded recent branch history; retrieval filters to the same conversation, repository, branch, and turns older than the recent window.
- Retrieval uses exact cosine-distance ordering over the scoped memories and the configured minimum similarity threshold (`CONVERSATION_MEMORY_MIN_SIMILARITY`, default 0.45); the limit is configurable with `CONVERSATION_MEMORY_TOP_K` (default 3). Exact ordering avoids approximate vector-index filtering errors on small, heavily scoped conversation collections.
- Memories are supplied as conversational context only. They are explicitly labeled as not repository evidence; repository citations continue to come from indexed source chunks. The commit SHA is shown for provenance, not treated as proof that the old answer is current.
- Successfully completed Hybrid and Complete CodePilot turns are embedded and persisted for later retrieval. Embedding calls are recorded with provider usage when available, estimated pricing, and latency in the existing conversation usage ledger. Comparison branches get distinct query vectors because their histories differ.
- Retrieval or indexing failures are isolated from answer generation; the turn continues without unavailable memories and records the memory stage outcome. Ask CodePilot exposes retrieval/index status, latency, matched turn text, similarity, and source commit in a separate “Conversation memory” inspector.
- Added unit coverage for approach/repository/conversation-scoped retrieval construction, similarity thresholding, bounded memory excerpts, context provenance, embedding usage, serialization, and embedding cost pricing.

### Verification

- `python -m compileall -q app models migrations tests` — passed.
- `python -m pytest tests/unit -q` — 87 passed, 1 existing AnyIO/Pytest deprecation warning.
- `npm run build` in `frontend/` — passed.
- `git diff --check` — passed.
- Applying migration `0009` initially exposed an overlong Alembic revision ID; it was shortened before reapplying. Migrations `0009` and `0010` are applied to the local Compose database, Alembic is at head, `conversation_memories` and `content_truncated` are present, and `/health` returns `ok`.

### Known limits

- Turns saved before this phase are not backfilled into the semantic memory table. New completed turns are indexed as they occur; existing transcript text remains available under the Traditional full-history branch.
- The memory model makes billable embedding calls for successful branch answers and eligible memory searches. Their costs are visible in per-stage usage; unknown provider usage or pricing stays unavailable.
- Memory relevance is limited by the embedding model and configured similarity threshold. A memory can be retrieved as conversational context but cannot support a repository-code citation.

## Phase 4–12 implementation checkpoint (2026-12-07)

- **Phase 4:** incremental summaries retain original turns, source role, source turn, and quote; outputs are checked against source transcript text. Summaries are versioned per branch. Triggering considers unsummarized turn count, source-history token count, configured threshold, and a token-budget pressure threshold. Summary usage/cost and net prompt tokens removed after estimated summary overhead are reported.
- **Phase 5:** conversation context removes exact role/content duplicates. Repository context selection removes exact duplicate code within the same path, while preserving copies from separate paths; it reports duplicate chunks and estimated redundant code tokens. Exact repeated standalone retrieval can reuse ranked chunk references only for the same conversation branch, exact normalized query, same commit, and fully active chunk IDs. Missing/stale references cause a cache miss.
- **Phase 6:** Complete CodePilot keeps required prompt/output reserves, budgets recent conversation and memory by intent class, preserves whole recent turns, then leaves the remainder for repository evidence. The allocator reports omitted history and overflow. Current intent classes use deterministic rules and require future calibration.
- **Phase 7:** completed Complete CodePilot turns expose stage status and latency for memory retrieval/indexing, summary, rewrite, evidence-cache lookup, retrieval, ranking, adaptive retrieval, context selection, and generation. Skipped/disabled stages include a status and reason where applicable.
- **Phase 8:** cumulative analytics now aggregate persisted API usage rows, including auxiliary calls, by branch. Shared query embeddings are counted once. Estimated combined cost reconciles branch and shared entries when all rates/usages are known; otherwise it remains unavailable. Per-prompt component token categories are estimates; provider usage is authoritative for total call tokens.
- **Phase 9:** the conversation UI includes the six ablation presets, summary source attribution and cost, allocation counters, a stage trace, API-call details, and cumulative costs. Browser screenshots remain real-capture tasks, not generated placeholders.
- **Phase 10:** runner path normalization rejects repository escapes and scores unique cited paths only when expected relevant paths are supplied. No expected labels means `N/A`, while empty predictions against supplied labels yield zero. A CSV analyzer reports mean, median, standard deviation, range, and sample counts; it makes no significance claim.
- **Phase 11:** the runner completed 21 condition runs (3 replicates × 7 conditions) and 210 turns on one repository snapshot. All runs completed; stage-status checks confirm the ablations were active. Paired cost, token, and latency results are recorded in [PHASE_11_ABLATION_RESULTS.md](PHASE_11_ABLATION_RESULTS.md). The result is exploratory and descriptive; independent quality labels/ratings and multiple scenarios are still required for quality conclusions.
- **Phase 12:** implementation and reproducibility documentation records methodology and boundaries. Live provider trials, broad security/accessibility checks, and production operations remain external validation items.

## Remaining validation

- Run the scripted multi-turn scenarios against a configured provider and database, then repeat each scenario enough times to characterize variance. Live calls can incur API charges and were not run during implementation.
- Review accessibility and responsive behavior in a browser with keyboard and screen-reader checks; add real screenshots from the running application to the presentation/report.
- Review authentication, deployment secrets, rate limits, retention, and operational recovery before exposing this trusted-local-workspace app to other users.
- Calibrate the intent classes, token allocator, summary trigger, and memory threshold from measured runs. The current settings are documented heuristics.
- Add explicit expected relevance labels for each evaluation question if chunk/file retrieval metrics are required; citation-path metrics do not substitute for retrieved/ranked/selected file ground truth.

Local unit and frontend build checks verify implementation consistency, not research effectiveness or production readiness.

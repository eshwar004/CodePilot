# Phase 11 — Exploratory ablation results

**Study:** `context_followups`, three randomized replicates, seed 42  
**Repository snapshot:** `512514a36aeb40d2ae468dc3bdb7acedcb2d7df2`  
**Models:** `gpt-4o-mini`, `text-embedding-3-small`  
**Pricing configuration:** `openai-standard-2026-12-06`

## Design and completion

The study compared the full Complete CodePilot pipeline with six single-component ablations. Each condition ran the same 10-turn scenario in a fresh conversation; condition order was shuffled within each replicate. The scenario includes follow-up questions and repeats one standalone retrieval query. The valid study completed **21/21 condition runs and 210/210 user turns**. All results use the same repository commit. Raw API responses, per-turn metrics, reviewer templates, randomized run manifest, and analyzer output are preserved under [`evaluation_runs/ablations/context_followups-20261206T202716411019Z/`](../evaluation_runs/ablations/context_followups-20261206T202716411019Z/).

## Descriptive comparison

Values below are the mean across 30 matched question-turn observations per condition (10 questions × 3 scenario replicates). “Paired difference vs full” is condition minus full, matched by study, replicate, question/turn, and approach. Negative values mean the ablation had a lower observed value. Cost is estimated from the configured rates, not an invoice.

| Condition | Mean total tokens | Mean estimated cost / turn | Mean server latency | Δ tokens vs full | Δ cost / turn vs full | Δ latency vs full |
|---|---:|---:|---:|---:|---:|---:|
| Full pipeline | 4,573.6 | $0.00085380 | 5,923.8 ms | Reference | Reference | Reference |
| Disable query rewriting | 4,574.0 | $0.00080026 | 5,121.5 ms | +0.4 | −$0.00005354 | −802.2 ms |
| Disable semantic memory | 4,604.2 | $0.00084567 | 5,815.1 ms | +30.6 | −$0.00000813 | −108.7 ms |
| Disable summaries | 4,625.4 | $0.00080665 | 5,271.3 ms | +51.8 | −$0.00004715 | −652.5 ms |
| Disable history deduplication | 4,530.6 | $0.00084515 | 5,653.7 ms | −42.9 | −$0.00000866 | −270.1 ms |
| Fixed window (no dynamic allocation) | 4,604.9 | $0.00084832 | 5,617.7 ms | +31.4 | −$0.00000549 | −306.0 ms |
| Disable evidence reuse | 4,572.7 | $0.00084847 | 5,812.5 ms | −0.9 | −$0.00000533 | −111.3 ms |

The valid study’s combined estimated API cost was **$0.17545**. This excludes costs from the earlier interrupted and invalidated runs and from the schema pilot.

## Implementation checks visible in the run data

- Every condition recorded 30 completed turns and zero failed approach results.
- Full-pipeline summaries updated once per replicate; `no_summary` recorded the disabled status on all 30 turns.
- `no_rewrite` recorded rewriting disabled on all 30 turns; `no_memory` recorded memory disabled on all 30 turns.
- The exact-query evidence cache recorded three hits in each enabled condition (one repeated query per replicate). `no_evidence_reuse` recorded 18 disabled lookups and 12 context-dependent skips.
- `fixed_window` recorded dynamic allocation disabled on all 30 turns.
- Pricing was available for all 30 turn rows in each condition.

## Interpretation limits

These are descriptive results from one repository and one 10-turn scenario. Three scenario replicates do not establish a general quality or causal claim. Latency and cost differences are small and may vary with provider service, caching, and prompt content; the observed faster/lower-cost ablations do not prove those components are unnecessary.

The scenario supplied no independent expected relevant-file labels, so cited-file precision/recall/F1 are unavailable. Human answer-correctness, evidence-grounding, citation-correctness, and abstention fields remain blank for independent review. This study therefore compares execution behavior, tokens, and estimated cost; it does **not** establish that one condition answers better.

The first two exploratory attempts are retained separately and marked invalid in their manifests: one exposed a duplicate usage-attempt key for memory search/indexing, and the next exposed a provider-rejected strict summary schema. Neither is included in the results above.

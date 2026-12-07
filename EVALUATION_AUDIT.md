# CodePilot AI evaluation audit

## Source audit

- `app/services/evaluation/strategies.py` runs three independent approaches: semantic Top-K, keyword plus semantic retrieval with reciprocal-rank fusion and weighted ranking, and the complete adaptive CodePilot flow.
- `app/services/evaluation/orchestrator.py` runs strategies serially, persists each result, keeps failed results, records the repository commit, and computes the shared embedding cost once per run.
- `models/evaluation.py` stores run and per-strategy history. `frontend/src/pages/Evaluation.tsx` renders the current run and its per-strategy results.
- Before this change, latency fields covered retrieval, generation, and total; ranking and context selection were not stored. The complete pipeline omitted its first retrieval call from the reported retrieval duration.
- Retrieval metrics were selected from whichever ground truth happened to be supplied. File ranges were compared using incompatible units (chunks versus ranges), and path normalization did not handle repository-root prefixes consistently.
- A strategy failure is persisted with a failed status and error details. No experiment skip condition was implemented; the result contract now recognizes `skipped` so a skipped strategy cannot be mistaken for success or failure.
- The failure shown in the supplied evaluation output was caused by passing generation-layer `EvidenceCitation` objects to a response field requiring API-layer `QueryEvidenceResponse` objects. The evaluation boundary now validates and converts those objects.
- The 12-page screenshot report is available at `/Users/eshwarboora/Downloads/ss.pdf` and has now been visually reviewed. This checkout still contains no report-generation script or raw experiment-log artifact, so the PDF can be inspected but not regenerated from its original source.

## Metric and timing definitions

- Retrieval candidates are the deduplicated pre-fusion candidate pool where the strategy exposes it. Ranked chunks are the strategy's post-ranking set. Selected chunks are the final context sent to the answer generator.
- Chunk precision, recall, and F1 compare each of those sets to supplied expected chunk IDs. File metrics compare the unique paths at each stage with expected relevant paths (or the file paths in expected ranges). Missing ground truth returns `null`/“N/A”; it is not treated as zero.
- Expected paths normalize separators, redundant `.` segments, repository extraction roots, and unique repository-root prefixes. Duplicate paths are compared once.
- Answer correctness, evidence grounding, citation correctness, and appropriate abstention are populated only from explicit human-verified labels. A reference answer is preserved and shown for review; the system does not claim that lexical overlap or a successful response proves correctness.
- Stage latency is measured in milliseconds with `perf_counter()`: retrieval includes source search, ranking includes fusion/weighted ranking, context selection includes fitting selected evidence to the answer-prompt budget, and generation includes answer-model calls. Total is the sum of these non-overlapping stages. For adaptive retrieval, additional retrieval and sufficiency/dependency work are included in the retrieval/adaptive stage, while its separately timed ranking is subtracted. Failed runs have no fabricated stage timings.
- API cost uses configured model rates and reported answer tokens. Shared query embedding cost is reported once per evaluation. Sufficiency-checker usage is excluded where the provider does not report its token counts.

## Findings from the 12-page screenshot report

- The PDF contains evaluation screenshots for all three strategies across multiple questions. Most shown runs completed; at least one Hybrid strategy failed. The report preserves that failure, but the screenshot-level failure detail does not include the underlying server exception.
- On page 1, the Complete CodePilot AI column reports retrieval latency of 1099.2 ms and generation latency of 4196.7 ms, but total latency of 5323.7 ms. Those stages sum to 5295.9 ms, a 27.8 ms discrepancy. The Traditional and Hybrid columns sum to their displayed totals (within 0.1 ms rounding for Traditional). This establishes a real report inconsistency for that run.
- The same page displays `N/A` for file precision and recall while file paths are visible in the expected-files input. The screenshot alone cannot establish whether those paths were submitted for that specific run or entered after it; rerun and inspect the persisted request/results to determine which.
- The PDF is screenshots only. No report-generation script or raw run artifact is present in this checkout, so the screenshots can be audited visually but not reproduced from their original source data. Use the corrected persisted API values and dashboard for new evaluations.

## Remaining report limitation

Existing PDF screenshots are historical outputs and are not retroactively changed by the implementation fixes. The source PDF is available at `/Users/eshwarboora/Downloads/ss.pdf`; no original report generator or raw run export was supplied. The task attachment also ends mid-sentence in its dependency-discovery section, so any requirements after that point were unavailable.

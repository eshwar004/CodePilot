# CodePilot conversational ablation protocol

## Conditions

Use the full Complete CodePilot pipeline as the reference, then disable one component at a time:

| Preset | Component removed |
|---|---|
| `full` | None; reference condition |
| `no_rewrite` | Follow-up query rewriting |
| `no_memory` | Semantic conversation-memory retrieval and indexing |
| `no_summary` | Incremental conversation summaries |
| `no_dedup` | Exact duplicate conversation-history removal |
| `fixed_window` | Dynamic token allocation; uses the fixed recent-turn window |
| `no_evidence_reuse` | Commit-validated exact-query evidence reuse |

Each condition must use a fresh conversation, identical scenario, repository commit, model, token budget, environment and provider settings. Within each replicate the condition order is shuffled with a recorded seed. Turns within the scenario stay in the same order because their follow-up references depend on earlier turns. Do not run the conditions in comparison mode: the study isolates Complete CodePilot.

## Measures

- Automatically recorded: success/failure, retrieved/ranked/selected chunk counts, stage latencies, input/output tokens, estimated API cost, and whether each ablated stage ran, was skipped, or reused evidence.
- Cited-file precision/recall/F1 are reported only when the scenario has independently prepared `expected_relevant_files` for a turn. These scores describe cited paths; they are not retrieval/ranking ground truth.
- `human_ratings_template.csv` is emitted with each run. Reviewers should score answer correctness, evidence grounding, and citation correctness from 1 (poor) to 5 (strong). Score appropriate abstention as 1 when abstaining was warranted and 0 when it was not; leave blank when abstention was not applicable. Record reviewer notes. Ideally have two reviewers score independently and report agreement before adjudicating disagreements.
- API cost is a configured-rate estimate, not an invoice. A missing cost remains unavailable and must not be treated as zero.

## Reproduction

Inspect the plan without contacting the API:

```bash
./.venv/bin/python scripts/run_ablation_study.py datasets/conversations/context_followups.json --replicates 3 --seed 42 --dry-run
```

Run the repeated study only after confirming the configured provider and budget. The default plan makes 21 full scenario runs (3 replicates × 7 conditions); the included scenario has 10 turns, so that is 210 turn submissions, plus any internal model/embedding calls:

```bash
./.venv/bin/python scripts/run_ablation_study.py datasets/conversations/context_followups.json --replicates 3 --seed 42
```

The runner writes raw responses and per-run metrics under a timestamped `evaluation_runs/ablations/` directory, plus a study manifest and blank human-rating templates. Analyze the numeric measures and completed rating sheets together:

```bash
./.venv/bin/python scripts/analyze_conversation_runs.py evaluation_runs/ablations/<study>/runs/*/metrics.csv evaluation_runs/ablations/<study>/runs/*/human_ratings_template.csv --output evaluation_runs/ablations/<study>/summary.json
```

The analyzer reports per-condition descriptive summaries and paired condition-minus-full differences by replicate, turn, question, approach, and metric. It does not run significance tests or establish causality. Preserve the raw JSON, CSVs, seed, code revision, provider/model configuration, repository commit, expected-file labels, and completed reviewer ratings with any report. Do not select or omit runs based on their results.

## Interpretation limits

Ablations estimate the effect of removing one component from this specific pipeline under the chosen scenario and settings. A change in latency, tokens, or cited-file score does not by itself prove better user-perceived quality. The current scenario exercises follow-up references, older context, and a repeated standalone query, but it is a small demonstration dataset. Use multiple independently authored scenarios and repeated runs before drawing research conclusions.

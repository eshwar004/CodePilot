#!/usr/bin/env python3
"""Summarize repeated conversation experiment CSVs without inventing significance."""
from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path


METRICS = ("input_tokens", "output_tokens", "estimated_api_cost_usd", "retrieval_ms",
           "total_tokens", "ranking_ms", "context_selection_ms", "generation_ms", "server_turn_ms",
           "cited_file_precision", "cited_file_recall", "cited_file_f1",
           "answer_correctness_1_5", "evidence_grounding_1_5", "citation_correctness_1_5",
           "appropriate_abstention_0_1")


def summarize(paths: list[Path]) -> dict:
    values: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    status_counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    stage_counts: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    paired_values: dict[tuple[str, str, str, str, str, str, str], float] = {}
    run_ids: set[str] = set()
    replicate_ids: set[str] = set()
    for path in paths:
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                run_ids.add(row.get("run_id", ""))
                condition = row.get("ablation_preset") or "unspecified"
                approach = row.get("approach", "unknown")
                if row.get("status") is not None:
                    status_counts[(condition, approach)][row.get("status") or "unknown"] += 1
                    for stage_name in ("summary_status", "memory_status", "rewrite_status",
                                       "evidence_reuse_status", "context_allocation_status"):
                        stage_counts[(condition, approach, stage_name)][row.get(stage_name) or "unknown"] += 1
                replicate = row.get("study_replicate") or ""
                if replicate:
                    replicate_ids.add(f"{row.get('study_id', '')}:{replicate}")
                for metric in METRICS:
                    try:
                        value = float(row[metric])
                    except (KeyError, TypeError, ValueError):
                        continue
                    values[(condition, approach, metric)].append(value)
                    if replicate:
                        pair_key = (row.get("study_id", ""), replicate, row.get("turn_number", ""),
                                    row.get("question", ""), approach, condition, metric)
                        paired_values[pair_key] = value
    result = {}
    for (condition, approach, metric), samples in sorted(values.items()):
        result.setdefault(condition, {}).setdefault(approach, {})[metric] = {
            "n": len(samples), "mean": statistics.fmean(samples),
            "median": statistics.median(samples),
            "stdev": statistics.stdev(samples) if len(samples) > 1 else None,
            "min": min(samples), "max": max(samples),
        }
    differences: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    indexed = {(study, rep, turn, question, approach, condition, metric): value
               for (study, rep, turn, question, approach, condition, metric), value in paired_values.items()}
    for (study, rep, turn, question, approach, condition, metric), value in indexed.items():
        if condition == "full":
            continue
        baseline = indexed.get((study, rep, turn, question, approach, "full", metric))
        if baseline is not None:
            differences[(condition, approach, metric)].append(value - baseline)
    paired = {}
    for (condition, approach, metric), samples in sorted(differences.items()):
        paired.setdefault(condition, {}).setdefault(approach, {})[metric] = {
            "n_paired": len(samples), "mean_difference_vs_full": statistics.fmean(samples),
            "median_difference_vs_full": statistics.median(samples),
            "stdev_difference": statistics.stdev(samples) if len(samples) > 1 else None,
        }
    rendered_status = {}
    for (condition, approach), counts in sorted(status_counts.items()):
        rendered_status.setdefault(condition, {})[approach] = dict(sorted(counts.items()))
    rendered_stages = {}
    for (condition, approach, stage_name), counts in sorted(stage_counts.items()):
        rendered_stages.setdefault(condition, {}).setdefault(approach, {})[stage_name] = dict(sorted(counts.items()))
    return {"runs": len(run_ids), "study_replicates": len(replicate_ids), "status_counts": rendered_status,
            "stage_status_counts": rendered_stages, "groups": result,
            "paired_differences_vs_full": paired,
            "interpretation": "Descriptive and paired differences only; this report does not claim significance or causal effects. Quality metrics are scored only where independent expected-file labels were supplied."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_files", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = summarize(args.csv_files)
    rendered = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

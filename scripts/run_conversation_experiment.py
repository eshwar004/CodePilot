#!/usr/bin/env python3
"""Run a JSON multi-turn conversation scenario and export returned API metrics.

Example: python scripts/run_conversation_experiment.py datasets/conversations/demo.json
The script records actual server responses. It does not assign human quality scores.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
import posixpath

ABLATION_PRESETS = ("full", "no_rewrite", "no_memory", "no_summary", "no_dedup", "fixed_window", "no_evidence_reuse")


def request_json(base: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        base.rstrip("/") + path, data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=900) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} for {path}: {detail}") from exc


def normalize_repo_path(value: str) -> str | None:
    """Normalize a repository-relative path; reject paths escaping the repo."""
    path = posixpath.normpath(str(value).replace("\\", "/").strip())
    if path in {"", "."} or path == ".." or path.startswith("../") or path.startswith("/"):
        return None
    return path


def file_level_metrics(predicted_paths: list[str], expected_paths: list[str] | None) -> dict:
    """Score unique normalized paths, leaving metrics unavailable without labels."""
    predicted = {path for item in predicted_paths if (path := normalize_repo_path(item))}
    if expected_paths is None or not expected_paths:
        return {"status": "unavailable_no_ground_truth", "precision": None, "recall": None, "f1": None,
                "predicted_files": sorted(predicted), "expected_files": []}
    expected = {path for item in expected_paths if (path := normalize_repo_path(item))}
    if not expected:
        return {"status": "unavailable_invalid_ground_truth", "precision": None, "recall": None, "f1": None,
                "predicted_files": sorted(predicted), "expected_files": []}
    overlap = len(predicted & expected)
    precision = overlap / len(predicted) if predicted else 0.0
    recall = overlap / len(expected)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"status": "scored", "precision": precision, "recall": recall, "f1": f1,
            "predicted_files": sorted(predicted), "expected_files": sorted(expected)}


def save_run_artifacts(output: Path, manifest: dict, rows: list[dict], rating_rows: list[dict]) -> None:
    (output / "results.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    if rows:
        metric_fields = list(rows[0])
    else:
        metric_fields = ["run_id"]
    rating_fields = ["run_id", "study_id", "study_replicate", "ablation_preset", "turn_number", "approach", "question",
                     "answer", "evidence_json", "answer_correctness_1_5", "evidence_grounding_1_5",
                     "citation_correctness_1_5", "appropriate_abstention_0_1", "reviewer_notes"]
    for filename, fields, data in (("metrics.csv", metric_fields, rows),
                                   ("human_ratings_template.csv", rating_fields, rating_rows)):
        temporary = output / f".{filename}.tmp"
        with temporary.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(data)
        temporary.replace(output / filename)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--base-url", default=os.getenv("CODEPILOT_API_URL", "http://localhost:8000"))
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation_runs"))
    parser.add_argument("--conversation-id", help="Continue an existing conversation instead of creating one")
    parser.add_argument("--ablation-preset", choices=ABLATION_PRESETS, default="full",
                        help="Ablation to persist on a newly created conversation")
    parser.add_argument("--study-replicate", type=int,
                        help="Replicate number used to pair ablation conditions during analysis")
    parser.add_argument("--study-id", help="Study identifier used to isolate paired analyses")
    parser.add_argument("--run-tag", help="Optional stable artifact directory suffix for a study runner")
    args = parser.parse_args()
    scenario = json.loads(args.scenario.read_text())
    repo_id = scenario["repository_id"]
    mode = scenario.get("mode", "comparison")
    budget = int(scenario.get("token_budget", 6000))
    conversation_id = args.conversation_id
    if conversation_id and args.ablation_preset != "full":
        raise ValueError("Ablation presets are immutable per conversation; create a fresh conversation for each condition")
    if not conversation_id:
        created = request_json(args.base_url, "/api/conversations", {
            "repository_id": repo_id, "title": scenario.get("title", args.scenario.stem),
            "mode": mode, "approach": scenario.get("approach", "experiment_3"),
            "token_budget": budget, "ablation_preset": args.ablation_preset,
        })
        conversation_id = created["id"]
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output_dir / f"{args.scenario.stem}-{args.run_tag or run_id}"
    output.mkdir(parents=True, exist_ok=True)
    rows, rating_rows, all_turns = [], [], []
    run_error = None
    turn_failures = []
    manifest = {
        "run_id": run_id, "scenario": scenario, "conversation_id": conversation_id,
        "ablation_preset": args.ablation_preset, "study_id": args.study_id,
        "study_replicate": args.study_replicate,
        "repository_commit_sha": None, "started_at_utc": run_id,
        "human_labels": scenario.get("human_labels", {}),
        "quality_metrics": "not scored unless human labels are supplied; no scores are inferred",
        "status": "running", "error": None, "turn_failures": turn_failures, "turns": all_turns,
    }
    for index, item in enumerate(scenario["turns"], start=1):
        question = item["question"] if isinstance(item, dict) else item
        expected_files = item.get("expected_relevant_files", scenario.get("expected_relevant_files")) if isinstance(item, dict) else scenario.get("expected_relevant_files")
        started = time.perf_counter()
        try:
            turn = request_json(args.base_url, f"/api/conversations/{conversation_id}/turns", {
                "question": question, "token_budget": budget,
                "idempotency_key": f"{run_id}-{index:03d}",
            })
        except Exception as error:
            elapsed = (time.perf_counter() - started) * 1000
            run_error = f"Turn {index} request failed: {type(error).__name__}: {error}"
            all_turns.append({"turn_number": index, "question": question, "status": "request_failed",
                              "client_request_ms": round(elapsed, 1), "error": run_error})
            print(run_error, file=sys.stderr, flush=True)
            break
        elapsed = (time.perf_counter() - started) * 1000
        all_turns.append(turn)
        if turn.get("status") not in {"completed"}:
            turn_failures.append({"turn_number": turn.get("turn_number", index),
                                  "status": turn.get("status"), "error": turn.get("error_message")})
        for result in turn.get("results") or []:
            evidence = result.get("evidence") or []
            metrics = result.get("metrics") or {}
            cited_files = [citation.get("file_path", "") for citation in evidence if isinstance(citation, dict)]
            file_metrics = file_level_metrics(cited_files, expected_files)
            rating_rows.append({
                "run_id": run_id, "study_id": args.study_id or "", "study_replicate": args.study_replicate,
                "ablation_preset": args.ablation_preset, "turn_number": turn.get("turn_number"),
                "approach": result.get("approach"), "question": question,
                "answer": result.get("answer") or "",
                "evidence_json": json.dumps(evidence, ensure_ascii=False),
                "answer_correctness_1_5": "", "evidence_grounding_1_5": "",
                "citation_correctness_1_5": "", "appropriate_abstention_0_1": "",
                "reviewer_notes": "",
            })
            rows.append({
                "run_id": run_id, "conversation_id": conversation_id,
                "ablation_preset": args.ablation_preset, "study_id": args.study_id or "",
                "study_replicate": args.study_replicate,
                "turn_number": turn.get("turn_number"), "question": question,
                "approach": result.get("approach"), "status": result.get("status"),
                "repository_commit_sha": (result.get("configuration") or {}).get("repository_commit_sha"),
                "input_tokens": result.get("input_tokens"), "output_tokens": result.get("output_tokens"),
                "total_tokens": result.get("total_tokens"),
                "estimated_api_cost_usd": result.get("estimated_api_cost"),
                "retrieval_ms": result.get("retrieval_latency_ms"), "ranking_ms": result.get("ranking_latency_ms"),
                "context_selection_ms": result.get("context_selection_latency_ms"),
                "generation_ms": result.get("generation_latency_ms"),
                "server_turn_ms": result.get("total_latency_ms"), "client_request_ms": round(elapsed, 1),
                "retrieved_chunks": len(result.get("retrieved_chunk_ids") or []),
                "ranked_chunks": len(result.get("ranked_chunk_ids") or []),
                "selected_chunks": len(result.get("selected_chunk_ids") or []),
                "cited_file_precision": file_metrics["precision"],
                "cited_file_recall": file_metrics["recall"],
                "cited_file_f1": file_metrics["f1"],
                "file_metric_status": file_metrics["status"],
                "cited_files": json.dumps(file_metrics["predicted_files"]),
                "expected_relevant_files": json.dumps(file_metrics["expected_files"]),
                "summary_status": (result.get("conversation_summary") or {}).get("status"),
                "memory_status": (result.get("conversation_memory") or {}).get("status"),
                "rewrite_status": (result.get("query_rewrite") or {}).get("status"),
                "evidence_reuse_status": (metrics.get("evidence_reuse") or {}).get("status"),
                "context_allocation_status": (result.get("context_allocation") or {}).get("status"),
            })
        if not manifest["repository_commit_sha"]:
            manifest["repository_commit_sha"] = next((r.get("repository_commit_sha") for r in rows if r.get("repository_commit_sha")), None)
        save_run_artifacts(output, manifest, rows, rating_rows)
        print(f"Turn {index}/{len(scenario['turns'])}: {turn.get('status')} ({elapsed:.0f} ms)", flush=True)
    final_status = "incomplete" if run_error else "completed_with_turn_failures" if turn_failures else "completed"
    manifest.update({"completed_at_utc": datetime.now(timezone.utc).isoformat(),
                     "status": final_status, "error": run_error})
    save_run_artifacts(output, manifest, rows, rating_rows)
    print(f"Saved actual API responses and metric rows in {output}")
    return 1 if run_error or turn_failures else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Experiment run failed: {error}", file=sys.stderr)
        raise SystemExit(1)

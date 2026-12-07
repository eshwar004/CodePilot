#!/usr/bin/env python3
"""Run a randomized, repeated ablation study against one conversational scenario.

Each condition gets a fresh Complete CodePilot conversation. API calls are real
and may incur provider charges. Use --dry-run to inspect the run plan first.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from run_conversation_experiment import ABLATION_PRESETS


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--base-url", default=os.getenv("CODEPILOT_API_URL", "http://localhost:8000"))
    parser.add_argument("--output-dir", type=Path, default=Path("evaluation_runs/ablations"))
    parser.add_argument("--conditions", nargs="+", choices=ABLATION_PRESETS, default=list(ABLATION_PRESETS))
    parser.add_argument("--replicates", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.replicates < 1:
        parser.error("--replicates must be at least 1")
    scenario = json.loads(args.scenario.read_text())
    if scenario.get("mode", "normal") != "normal" or scenario.get("approach", "experiment_3") != "experiment_3":
        parser.error("Ablation studies require mode=normal and approach=experiment_3 to isolate Complete CodePilot")
    if len(set(args.conditions)) != len(args.conditions):
        parser.error("Each ablation condition may be listed only once")
    if "full" not in args.conditions:
        parser.error("Include the 'full' condition as the reference for paired comparisons")

    rng = random.Random(args.seed)
    ordered_runs = []
    for replicate in range(1, args.replicates + 1):
        conditions = list(args.conditions)
        rng.shuffle(conditions)
        ordered_runs.extend({"replicate": replicate, "ablation_preset": condition} for condition in conditions)

    study_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output_dir = args.output_dir / f"{args.scenario.stem}-{study_id}"
    if args.dry_run:
        print(json.dumps({"study_id": study_id, "seed": args.seed, "replicates": args.replicates,
                          "scenario": str(args.scenario), "output_dir": str(output_dir),
                          "planned_runs": ordered_runs,
                          "planned_turn_submissions": len(ordered_runs) * len(scenario["turns"]),
                          "provider_calls": "unknown until run; may incur charges"}, indent=2))
        return 0

    output_dir.mkdir(parents=True, exist_ok=False)
    manifest_path = output_dir / "study_manifest.json"
    manifest = {
        "study_id": study_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "scenario": scenario,
        "seed": args.seed,
        "conditions": args.conditions,
        "replicates": args.replicates,
        "order_randomization": "conditions shuffled independently within each replicate using the recorded seed",
        "runs": [{**run, "status": "pending", "exit_code": None} for run in ordered_runs],
        "interpretation": "Descriptive ablation results only; quality requires independent human labels and this runner makes no significance or causal claim.",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    failed = False
    try:
        for index, run in enumerate(manifest["runs"]):
            run["status"] = "running"
            run_tag = f"{study_id}-rep{run['replicate']}-{run['ablation_preset']}"
            run_output = output_dir / "runs" / f"{args.scenario.stem}-{run_tag}"
            run["artifact_directory"] = str(run_output)
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
            command = [
                sys.executable, str(Path(__file__).with_name("run_conversation_experiment.py")),
                str(args.scenario), "--base-url", args.base_url,
                "--output-dir", str(output_dir / "runs"),
                "--ablation-preset", run["ablation_preset"],
                "--study-replicate", str(run["replicate"]),
                "--study-id", study_id,
                "--run-tag", run_tag,
            ]
            print(f"[{index + 1}/{len(manifest['runs'])}] replicate={run['replicate']} condition={run['ablation_preset']}", flush=True)
            completed = subprocess.run(command, check=False)
            run["exit_code"] = completed.returncode
            run_manifest_path = run_output / "results.json"
            run_result = json.loads(run_manifest_path.read_text()) if run_manifest_path.exists() else {}
            run["status"] = (run_result.get("status") if completed.returncode == 0 else
                             "completed_with_turn_failures" if run_result.get("status") == "completed_with_turn_failures" else
                             "failed")
            failed = failed or run["status"] != "completed"
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    except KeyboardInterrupt:
        manifest["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
        manifest["status"] = "interrupted"
        manifest["interruption_note"] = "Stopped by operator; completed run artifacts are preserved."
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        print(f"Study interrupted. Partial manifest and artifacts: {manifest_path}", file=sys.stderr)
        return 130

    manifest["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    manifest["status"] = "completed_with_failures" if failed else "completed"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"Study manifest: {manifest_path}")
    print("Analyze exports with: python scripts/analyze_conversation_runs.py <study-dir>/runs/*/metrics.csv")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

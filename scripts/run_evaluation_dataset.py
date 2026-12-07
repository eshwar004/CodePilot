"""Run a JSON evaluation dataset against already-indexed repository snapshots."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.services.evaluation.dataset_runner import (
    EvaluationDatasetQuestion,
    EvaluationDatasetRunner,
    aggregate_dataset_metrics,
    export_dataset_results,
)
from app.core.config import settings
from database.session import SessionLocal
from models.repository import Repository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dataset", nargs="?", type=Path, default=settings.evaluation_dataset_path,
        help="JSON file containing an array of evaluation questions",
    )
    parser.add_argument("output", type=Path, help="Output .json or .csv file")
    parser.add_argument(
        "--question-id", action="append", dest="question_ids",
        help="Run only this stable question ID; repeat to select multiple questions",
    )
    args = parser.parse_args()
    rows = json.loads(args.dataset.read_text(encoding="utf-8"))
    dataset = [EvaluationDatasetQuestion.model_validate(row) for row in rows]

    with SessionLocal() as db:
        runner = EvaluationDatasetRunner(
            db,
            repository_loader=lambda repository_id: db.get(Repository, repository_id),
        )
        results = runner.run(
            dataset,
            selected_question_ids=set(args.question_ids) if args.question_ids else None,
        )
    export_dataset_results(results, args.output)
    summary_path = args.output.with_name(f"{args.output.stem}.summary.json")
    summary_path.write_text(
        json.dumps(aggregate_dataset_metrics(results), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Exported {len(results)} question results to {args.output}")
    print(f"Exported aggregate metrics to {summary_path}")


if __name__ == "__main__":
    main()

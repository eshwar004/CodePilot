from scripts.run_conversation_experiment import file_level_metrics, normalize_repo_path
from scripts.analyze_conversation_runs import summarize


def test_file_metrics_use_unique_normalized_repository_paths():
    metrics = file_level_metrics(
        ["./app\\services\\parser.py", "app/services/parser.py", "docs/readme.md"],
        ["app/services/parser.py", "src/chunker.py"],
    )
    assert metrics["status"] == "scored"
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 0.5
    assert metrics["f1"] == 0.5


def test_file_metrics_are_unavailable_without_labels_not_zero():
    metrics = file_level_metrics(["src/a.py"], None)
    assert metrics["status"] == "unavailable_no_ground_truth"
    assert metrics["precision"] is None
    assert metrics["recall"] is None
    assert normalize_repo_path("../../outside.py") is None


def test_empty_predictions_with_labels_are_valid_zero_scores():
    metrics = file_level_metrics([], ["src/a.py"])
    assert metrics["status"] == "scored"
    assert metrics["precision"] == 0.0
    assert metrics["recall"] == 0.0
    assert metrics["f1"] == 0.0


def test_repeat_run_analysis_reports_descriptive_statistics(tmp_path):
    sample = tmp_path / "metrics.csv"
    sample.write_text(
        "run_id,approach,input_tokens\nr1,experiment_1,100\nr2,experiment_1,200\n",
        encoding="utf-8",
    )
    report = summarize([sample])
    metric = report["groups"]["experiment_1"]["input_tokens"]
    assert report["runs"] == 2
    assert metric["mean"] == 150
    assert metric["median"] == 150
    assert metric["stdev"] is not None

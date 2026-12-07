import { FormEvent, useEffect, useState } from "react";
import { Activity, ChevronDown, LoaderCircle, Play } from "lucide-react";
import { EmptyState, ErrorBanner, PageHeader, StatusBadge, formatMetric } from "../components/common";
import { useRepositories } from "../context/RepositoryContext";
import { evaluateRepository } from "../services/queryService";
import type { ExperimentResult } from "../types/api";

const metrics: Array<{ label: string; read: (result: ExperimentResult) => string }> = [
  { label: "Answer", read: (r) => r.answer || (r.status === "failed" ? "Failed" : "N/A") },
  { label: "Status", read: (r) => r.status },
  { label: "Retrieved candidate chunks", read: (r) => String(r.retrieved_chunk_ids?.length ?? "N/A") },
  { label: "Ranked chunks", read: (r) => String(r.ranked_chunk_ids?.length ?? "N/A") },
  { label: "Selected context chunks", read: (r) => String(r.selected_chunk_ids?.length ?? "N/A") },
  { label: "Input tokens", read: (r) => formatMetric(r.input_tokens) },
  { label: "Output tokens", read: (r) => formatMetric(r.output_tokens) },
  { label: "Total tokens", read: (r) => formatMetric(r.total_tokens) },
  { label: "System instructions (estimated tokens)", read: (r) => formatMetric(Number(r.token_accounting?.system_instructions_estimated_tokens)) },
  { label: "User query (estimated tokens)", read: (r) => formatMetric(Number(r.token_accounting?.user_query_estimated_tokens)) },
  { label: "Repository metadata (estimated tokens)", read: (r) => formatMetric(Number(r.token_accounting?.repository_metadata_estimated_tokens)) },
  { label: "Retrieved code context (estimated tokens)", read: (r) => formatMetric(Number(r.token_accounting?.retrieved_code_context_estimated_tokens)) },
  { label: "Prompt overhead (estimated tokens)", read: (r) => formatMetric(Number(r.token_accounting?.prompt_overhead_estimated_tokens)) },
  { label: "Cached input tokens", read: (r) => formatMetric(r.cached_input_tokens) },
  { label: "Sufficiency checker input tokens", read: (r) => formatMetric(Number(r.token_accounting?.sufficiency_checker_input_tokens_provider_reported_or_estimated)) },
  { label: "Sufficiency checker output tokens", read: (r) => formatMetric(Number(r.token_accounting?.sufficiency_checker_output_tokens_provider_reported_or_estimated)) },
  { label: "Verification/refinement calls", read: (r) => formatMetric(Number(r.token_accounting?.verification_refinement_calls)) },
  { label: "Retrieval latency", read: (r) => formatMetric(r.retrieval_latency_ms, " ms") },
  { label: "Ranking latency", read: (r) => formatMetric(r.ranking_latency_ms, " ms") },
  { label: "Adaptive checks and dependency latency", read: (r) => formatMetric(r.adaptive_latency_ms, " ms") },
  { label: "Context selection latency", read: (r) => formatMetric(r.context_selection_latency_ms, " ms") },
  { label: "Generation latency", read: (r) => formatMetric(r.generation_latency_ms, " ms") },
  { label: "Total latency", read: (r) => formatMetric(r.total_latency_ms, " ms") },
  { label: "Retrieval iterations", read: (r) => formatMetric(r.retrieval_iterations) },
  { label: "Candidate chunk precision@K", read: (r) => r.chunk_precision_at_k == null ? "N/A" : formatMetric(r.chunk_precision_at_k * 100, "%") },
  { label: "Candidate chunk recall@K", read: (r) => r.chunk_recall_at_k == null ? "N/A" : formatMetric(r.chunk_recall_at_k * 100, "%") },
  { label: "Candidate chunk F1@K", read: (r) => r.chunk_f1_at_k == null ? "N/A" : formatMetric(r.chunk_f1_at_k * 100, "%") },
  { label: "Ranked chunk precision", read: (r) => r.ranked_chunk_precision == null ? "N/A" : formatMetric(r.ranked_chunk_precision * 100, "%") },
  { label: "Ranked chunk recall", read: (r) => r.ranked_chunk_recall == null ? "N/A" : formatMetric(r.ranked_chunk_recall * 100, "%") },
  { label: "Ranked chunk F1", read: (r) => r.ranked_chunk_f1 == null ? "N/A" : formatMetric(r.ranked_chunk_f1 * 100, "%") },
  { label: "Candidate file precision", read: (r) => r.file_precision == null ? "N/A" : formatMetric(r.file_precision * 100, "%") },
  { label: "Candidate file recall", read: (r) => r.file_recall == null ? "N/A" : formatMetric(r.file_recall * 100, "%") },
  { label: "Candidate file F1", read: (r) => r.file_f1 == null ? "N/A" : formatMetric(r.file_f1 * 100, "%") },
  { label: "Ranked file precision", read: (r) => r.ranked_file_precision == null ? "N/A" : formatMetric(r.ranked_file_precision * 100, "%") },
  { label: "Ranked file recall", read: (r) => r.ranked_file_recall == null ? "N/A" : formatMetric(r.ranked_file_recall * 100, "%") },
  { label: "Ranked file F1", read: (r) => r.ranked_file_f1 == null ? "N/A" : formatMetric(r.ranked_file_f1 * 100, "%") },
  { label: "Selected chunk precision", read: (r) => r.selected_chunk_precision == null ? "N/A" : formatMetric(r.selected_chunk_precision * 100, "%") },
  { label: "Selected chunk recall", read: (r) => r.selected_chunk_recall == null ? "N/A" : formatMetric(r.selected_chunk_recall * 100, "%") },
  { label: "Selected chunk F1", read: (r) => r.selected_chunk_f1 == null ? "N/A" : formatMetric(r.selected_chunk_f1 * 100, "%") },
  { label: "Selected file precision", read: (r) => r.selected_file_precision == null ? "N/A" : formatMetric(r.selected_file_precision * 100, "%") },
  { label: "Selected file recall", read: (r) => r.selected_file_recall == null ? "N/A" : formatMetric(r.selected_file_recall * 100, "%") },
  { label: "Selected file F1", read: (r) => r.selected_file_f1 == null ? "N/A" : formatMetric(r.selected_file_f1 * 100, "%") },
  { label: "Human-rated answer correctness", read: (r) => r.answer_correctness_score == null ? "N/A" : formatMetric(r.answer_correctness_score * 100, "%") },
  { label: "Human-rated evidence grounding", read: (r) => r.evidence_grounding_score == null ? "N/A" : formatMetric(r.evidence_grounding_score * 100, "%") },
  { label: "Human-rated citation correctness", read: (r) => r.citation_correctness_score == null ? "N/A" : formatMetric(r.citation_correctness_score * 100, "%") },
  { label: "Appropriate abstention", read: (r) => r.appropriate_abstention == null ? "N/A" : r.appropriate_abstention ? "Yes" : "No" },
  { label: "Estimated API cost", read: (r) => r.estimated_api_cost == null ? "N/A" : `$${r.estimated_api_cost.toFixed(6)}` },
];

function ExperimentDetails({ result }: { result: ExperimentResult }) {
  return (
    <details className="group rounded-lg border border-line bg-white shadow-panel">
      <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-4 sm:px-5"><span className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-100 text-slate-700"><Activity size={16} /></span><span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{result.experiment_name}</span><span className="mt-0.5 block text-xs text-muted">{result.experiment_id}</span></span><StatusBadge status={result.status} /><ChevronDown className="text-muted transition-transform group-open:rotate-180" size={16} /></summary>
      <div className="border-t border-line px-4 py-4 sm:px-5">
        {result.error_details && <div className="mb-4"><ErrorBanner message={result.error_details} /></div>}
        {result.answer && <div className="mb-5"><h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Full answer</h4><p className="whitespace-pre-wrap text-sm leading-6 text-slate-700">{result.answer}</p></div>}
        {result.root_cause && <div className="mb-4"><h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Root cause</h4><p className="whitespace-pre-wrap text-sm leading-6">{result.root_cause}</p></div>}
        {result.suggested_fix && <div className="mb-4"><h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Suggested fix</h4><p className="whitespace-pre-wrap text-sm leading-6">{result.suggested_fix}</p></div>}
        <div className="grid gap-4 sm:grid-cols-2">
          <div><h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Citations ({result.evidence?.length ?? 0})</h4>{result.evidence?.length ? <div className="space-y-2">{result.evidence.map((citation) => <div key={`${citation.chunk_id}-${citation.start_line}`} className="rounded-md border border-line p-3"><code className="break-all text-xs">{citation.file_path}</code><div className="mt-1 text-xs text-muted">Lines {citation.start_line}–{citation.end_line}</div><pre className="mt-2 whitespace-pre-wrap break-words bg-slate-50 p-2 font-mono text-xs leading-5">{citation.quote}</pre></div>)}</div> : <p className="text-sm text-muted">No citations returned.</p>}</div>
          <div><h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Retrieval information</h4><dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">{[["Retrieved candidate chunks", result.retrieved_chunk_ids?.length], ["Ranked chunks", result.ranked_chunk_ids?.length], ["Selected context chunks", result.selected_chunk_ids?.length], ["Confidence", result.confidence], ["Evidence sufficient", result.evidence_sufficient], ["LLM calls", result.llm_calls], ["Token usage estimated", result.token_usage_estimated]].map(([label, value]) => <div key={String(label)}><dt className="text-muted">{label}</dt><dd className="mt-0.5 font-medium text-slate-700">{value == null ? "N/A" : String(value)}</dd></div>)}</dl>{result.metric_notes?.length > 0 && <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-muted">{result.metric_notes.map((note) => <li key={note}>{note}</li>)}</ul>}</div>
        </div>
      </div>
    </details>
  );
}

export default function Evaluation() {
  const { repositories, selectedId, evaluationWorkspace, updateEvaluationWorkspace } = useRepositories();
  const selectedIdForEvaluation = evaluationWorkspace.repositoryId || selectedId;
  const selectedRepository = repositories.find((repo) => repo.id === selectedIdForEvaluation);
  const { question, tokenBudget, expectedRelevantFiles, result } = evaluationWorkspace;
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!evaluationWorkspace.repositoryId && selectedId) {
      updateEvaluationWorkspace({ repositoryId: selectedId });
    }
  }, [evaluationWorkspace.repositoryId, selectedId, updateEvaluationWorkspace]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedRepository || !question.trim() || loading) return;
    setLoading(true);
    setError("");
    updateEvaluationWorkspace({
      repositoryId: selectedRepository.id,
      question: question.trim(),
      tokenBudget,
      expectedRelevantFiles,
      // Do not leave a previous run on screen while this one is pending or fails.
      result: null,
    });
    try {
      const expectedFiles = expectedRelevantFiles.split(/\r?\n/).map((path) => path.trim()).filter(Boolean);
      const response = await evaluateRepository(selectedRepository.id, {
        question: question.trim(), token_budget: tokenBudget, mode: "evaluation",
        ...(expectedFiles.length ? { expected_relevant_files: expectedFiles } : {}),
      });
      updateEvaluationWorkspace({ result: response });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Evaluation failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <PageHeader title="Evaluation" description="Run the same question through three independent retrieval strategies and compare their actual results." />
      <form onSubmit={submit} className="mb-6 rounded-lg border border-line bg-white p-5 shadow-panel">
        <div className="grid gap-4 md:grid-cols-[260px_minmax(0,1fr)_150px_auto] md:items-end">
          <label className="text-sm font-medium">Repository<select value={selectedIdForEvaluation} onChange={(event) => updateEvaluationWorkspace({ repositoryId: event.target.value })} className="input-control mt-1.5"><option value="">Select a repository</option>{repositories.map((repo) => <option key={repo.id} value={repo.id}>{repo.name} · {repo.status}</option>)}</select></label>
          <label className="text-sm font-medium">Question<input required maxLength={12000} value={question} onChange={(event) => updateEvaluationWorkspace({ question: event.target.value })} placeholder="Ask the same question across all strategies" className="input-control mt-1.5" /></label>
          <label className="text-sm font-medium md:col-span-2">Expected relevant files <span className="font-normal text-muted">(optional; one repo-relative path per line, used for file-level precision and recall)</span><textarea rows={3} value={expectedRelevantFiles} onChange={(event) => updateEvaluationWorkspace({ expectedRelevantFiles: event.target.value })} placeholder={'app/services/semantic_chunking_service.py\napp/services/parser_service.py'} className="input-control mt-1.5 resize-y" /></label>
          <label className="text-sm font-medium">Token budget<input type="number" min={1} max={128000} value={tokenBudget} onChange={(event) => updateEvaluationWorkspace({ tokenBudget: Math.max(1, Number(event.target.value) || 1) })} className="input-control mt-1.5" /></label>
          <button type="submit" disabled={loading || !selectedRepository || selectedRepository.status !== "completed" || !question.trim()} className="btn-primary h-10 disabled:cursor-not-allowed disabled:opacity-50">{loading ? <LoaderCircle size={16} className="animate-spin" /> : <Play size={15} />}{loading ? "Running…" : "Run evaluation"}</button>
        </div>
        {selectedRepository && selectedRepository.status !== "completed" && <p className="mt-3 text-xs text-amber-800">Indexing must be completed before running an evaluation.</p>}
      </form>
      {error && <div className="mb-5"><ErrorBanner message={error} /></div>}
      {!result && !loading && <EmptyState title="No evaluation results yet" description="Choose a completed repository, enter a question, and run the evaluation to compare all three strategies." />}
      {loading && <div className="mb-5 flex items-center gap-3 rounded-lg border border-line bg-white p-5 text-sm text-muted"><LoaderCircle className="animate-spin" size={18} />Running the three strategies in sequence. This may take a little while.</div>}
      {result && <>
        <div className="mb-5 rounded-md border border-line bg-white px-4 py-3 text-sm text-slate-700">Last evaluation for {repositories.find((repo) => repo.id === result.repository_id)?.name || "saved repository"}: <code className="ml-1 break-all text-xs">{result.evaluation_run_id}</code><span className="ml-3 text-xs text-muted">{formatMetric(result.total_evaluation_duration_ms, " ms")}</span><p className="mt-1 text-xs text-muted">Question: {result.question}</p><p className="mt-1 text-xs text-muted">Estimated total API cost: {result.estimated_api_cost == null ? "N/A" : `$${result.estimated_api_cost.toFixed(8)}`} (pricing {result.pricing_config_id || "unlabeled"}) · Shared query embedding: {result.shared_embedding_estimated_api_cost == null ? "N/A" : `$${result.shared_embedding_estimated_api_cost.toFixed(8)}`} (counted once) · Embedding prewarm: {formatMetric(Number(result.comparison_summary.shared_embedding_latency_ms), " ms")}</p></div>
        {result.reference_answer && <div className="mb-5 rounded-md border border-line bg-white px-4 py-3"><h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Dataset reference answer</h2><p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">{result.reference_answer}</p><p className="mt-2 text-xs text-muted">Reference shown for review; answer-quality scores require human-verified dataset labels.</p></div>}
        <section className="mb-7 overflow-x-auto rounded-lg border border-line bg-white shadow-panel">
          <table className="min-w-[900px] w-full table-fixed text-left text-xs">
            <thead className="bg-slate-50 text-slate-600"><tr><th className="w-40 px-4 py-3 font-semibold">Metric</th>{result.experiment_results.map((experiment) => <th key={experiment.experiment_id} className="px-4 py-3 font-semibold">{experiment.experiment_name}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">{metrics.map((metric) => <tr key={metric.label}><th className="bg-slate-50/60 px-4 py-3 align-top font-medium text-muted">{metric.label}</th>{result.experiment_results.map((experiment) => <td key={experiment.experiment_id} className="px-4 py-3 align-top text-slate-700">{metric.label === "Answer" ? <div className="max-h-32 overflow-y-auto whitespace-pre-wrap leading-5">{metric.read(experiment)}</div> : metric.read(experiment)}</td>)}</tr>)}</tbody>
          </table>
        </section>
        <section className="space-y-3"><div><h2 className="text-sm font-semibold">Detailed results</h2><p className="mt-1 text-xs text-muted">Expand a strategy to review its answer, citations, diagnostics, and configuration.</p></div>{result.experiment_results.map((experiment) => <ExperimentDetails key={experiment.experiment_id} result={experiment} />)}</section>
      </>}
    </>
  );
}

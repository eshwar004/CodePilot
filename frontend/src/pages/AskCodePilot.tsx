import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Bot, Check, Clipboard, LoaderCircle, MessageSquarePlus, Pencil, Search, Send, Trash2, User } from "lucide-react";
import { EmptyState, ErrorBanner, PageHeader, StatusBadge, formatMetric } from "../components/common";
import { useRepositories } from "../context/RepositoryContext";
import {
  createConversation, deleteConversation, getConversation, getConversationMetrics,
  listConversations, renameConversation, submitConversationTurn,
} from "../services/conversationService";
import type {
  Conversation, ConversationMetrics, ConversationMode, ConversationSummary,
  ConversationTurn, ConversationApproachResult, ConversationalApproach,
} from "../types/api";

const APPROACH_OPTIONS: Array<{ id: ConversationalApproach; label: string }> = [
  { id: "experiment_1", label: "Traditional Conversational RAG" },
  { id: "experiment_2", label: "Hybrid Conversational RAG" },
  { id: "experiment_3", label: "Complete CodePilot AI" },
];

function formatApproachCost(cost: number | null | undefined, complete: boolean | null | undefined) {
  if (cost == null) return "N/A";
  const amount = `$${cost.toFixed(8)}`;
  return complete === false ? `Partial recorded: ${amount}` : amount;
}

function AssistantResult({ result }: { result: ConversationApproachResult | undefined }) {
  if (!result) return <div className="rounded-lg border border-line bg-white p-5 text-sm text-muted">No response recorded for this approach.</div>;
  return <section className="min-w-0 rounded-lg border border-line bg-white p-5 shadow-panel">
    <header className="mb-3 flex flex-wrap items-center gap-2"><Bot size={17} /><h3 className="flex-1 text-sm font-semibold">{result.approach_name}</h3><StatusBadge status={result.status} /></header>
    {result.status === "failed" ? <ErrorBanner message={result.error_message || "This approach failed. The other approach histories are unaffected."} /> :
      result.status === "processing" || result.status === "pending" ? <div className="flex items-center gap-2 text-sm text-muted"><LoaderCircle size={16} className="animate-spin" />Running this approach…</div> :
      <MarkdownAnswer value={result.answer || ""} />}
    {result.query_rewrite && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Retrieval query · {result.query_rewrite.status.replace("_", " ")}</summary><div className="mt-3 space-y-2 text-xs"><p className="text-muted">{result.query_rewrite.reason}</p><div><span className="font-medium text-slate-600">Original question</span><p className="mt-1 whitespace-pre-wrap">{result.query_rewrite.original_question}</p></div><div><span className="font-medium text-slate-600">Query used for repository retrieval</span><pre className="mt-1 whitespace-pre-wrap break-words rounded bg-slate-50 p-2 font-mono">{result.query_rewrite.retrieval_query}</pre></div><p className="text-muted">Rewrite stage: {result.query_rewrite.api_call_made ? "LLM call made" : "Skipped without an LLM call"} · {result.query_rewrite.input_tokens ?? "N/A"} input tokens · {result.query_rewrite.output_tokens ?? "N/A"} output tokens · {formatMetric(result.query_rewrite.latency_ms, " ms")}{result.query_rewrite.usage_estimated == null ? "" : result.query_rewrite.usage_estimated ? " · estimated token usage" : " · provider reported usage"}</p></div></details>}
    {result.conversation_memory && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Conversation memory · {result.conversation_memory.status || "unavailable"} (not repository evidence)</summary><div className="mt-3 space-y-2 text-xs"><p className="text-muted">Older turns are searched only within this conversation, repository, and approach. Memories can resolve conversational references; repository citations come only from indexed source code.</p><p>Retrieval: {formatMetric(result.conversation_memory.latency_ms, " ms")} · Index: {result.conversation_memory.index_status || (result.approach === "experiment_1" ? "control: full history" : "N/A")}</p>{result.conversation_memory.error && <p className="text-rose-700">Memory retrieval issue: {result.conversation_memory.error}</p>}{result.conversation_memory.index_error && <p className="text-rose-700">Memory indexing issue: {result.conversation_memory.index_error}</p>}{(result.conversation_memory.retrieved_memories || []).map((memory) => <article key={memory.turn_number} className="rounded border border-line bg-slate-50 p-3"><div className="mb-1 flex flex-wrap justify-between gap-2 text-muted"><span>Conversation turn {memory.turn_number}{memory.content_truncated ? " · excerpt truncated" : ""}</span><span>Similarity {memory.similarity.toFixed(3)}{memory.source_commit_sha ? ` · commit ${memory.source_commit_sha.slice(0, 8)}` : ""}</span></div><p className="whitespace-pre-wrap break-words text-slate-700">{memory.content}</p></article>)}{result.conversation_memory.status === "no_relevant_memories" && <p className="text-muted">No older memory matched this question above the configured similarity threshold.</p>}</div></details>}
    {result.conversation_summary && result.conversation_summary.status && result.conversation_summary.status !== "not_applicable" && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Conversation summary · {result.conversation_summary.status}{result.conversation_summary.version ? ` · v${result.conversation_summary.version}` : ""}</summary><div className="mt-3 space-y-2 text-xs"><p className="text-muted">Source turns: {(result.conversation_summary.source_turn_numbers || []).join(", ") || "none"} · {result.conversation_summary.input_tokens ?? "N/A"} input tokens · {formatMetric(result.conversation_summary.latency_ms, " ms")} · {result.conversation_summary.tokens_removed_from_active_context ?? 0} context tokens avoided · estimated cost {result.conversation_summary.estimated_api_cost == null ? "N/A" : `$${result.conversation_summary.estimated_api_cost.toFixed(8)}`}</p>{result.conversation_summary.error && <p className="text-rose-700">Summary unavailable: {result.conversation_summary.error}</p>}{(result.conversation_summary.facts || []).map((fact, index) => <article key={`${fact.source_turn_number}-${index}`} className="rounded border border-line bg-slate-50 p-3"><p className="font-medium">{fact.statement}</p><p className="mt-1 text-muted">Source: {fact.source_role || "unknown"}, turn {fact.source_turn_number} · “{fact.source_quote}”</p></article>)}</div></details>}
    {result.context_allocation && result.context_allocation.status === "applied" && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Context allocation and deduplication</summary><dl className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">{[["Conversation tokens before", result.context_allocation.before_tokens], ["Conversation tokens included", result.context_allocation.after_tokens], ["Tokens removed", result.context_allocation.tokens_removed], ["Exact duplicate messages", result.context_allocation.duplicate_messages], ["Conversation budget", result.context_allocation.conversation_budget], ["Budget left for repository evidence", result.context_allocation.repository_budget], ["Context utilization", result.context_allocation.context_utilization == null ? null : `${(result.context_allocation.context_utilization * 100).toFixed(1)}%`], ["Messages omitted", result.context_allocation.discarded_messages], ["Budget overflow events", result.context_allocation.budget_overflow_events]].map(([label, value]) => <div key={String(label)}><dt className="text-muted">{label}</dt><dd className="mt-1 font-medium">{value ?? "N/A"}</dd></div>)}</dl></details>}
    {result.evidence.length > 0 && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Repository citations ({result.evidence.length})</summary><div className="mt-3 space-y-2">{result.evidence.map((citation) => <div key={`${citation.chunk_id}-${citation.start_line}`} className="rounded-md border border-line p-3"><code className="break-all text-xs">{citation.file_path}</code><div className="mt-1 text-xs text-muted">Lines {citation.start_line}–{citation.end_line}</div><p className="mt-2 text-xs text-slate-600">{citation.claim}</p><pre className="mt-2 whitespace-pre-wrap break-words bg-slate-50 p-2 font-mono text-xs">{citation.quote}</pre></div>)}</div></details>}
    <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Turn metrics and execution details</summary><dl className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">{[
      ["Conversation history tokens", result.conversation_history_tokens], ["Input tokens", result.input_tokens], ["Output tokens", result.output_tokens],
      ["Total tokens", result.total_tokens], ["Cached input", result.cached_input_tokens], ["Estimated API cost", formatApproachCost(result.estimated_api_cost, result.estimated_api_cost_available)],
      ["Retrieved chunks", result.retrieved_chunk_ids.length], ["Ranked chunks", result.ranked_chunk_ids.length], ["Selected chunks", result.selected_chunk_ids.length],
      ["Retrieval", result.retrieval_latency_ms == null ? null : `${formatMetric(result.retrieval_latency_ms, " ms")}`],
      ["Ranking", result.ranking_latency_ms == null ? null : `${formatMetric(result.ranking_latency_ms, " ms")}`],
      ["Context selection", result.context_selection_latency_ms == null ? null : `${formatMetric(result.context_selection_latency_ms, " ms")}`],
      ["Generation", result.generation_latency_ms == null ? null : `${formatMetric(result.generation_latency_ms, " ms")}`],
      ["Total latency", result.total_latency_ms == null ? null : `${formatMetric(result.total_latency_ms, " ms")}`],
      ["Token usage", result.token_usage_estimated == null ? null : result.token_usage_estimated ? "Estimated" : "Provider reported"],
    ].map(([label, value]) => <div key={String(label)}><dt className="text-muted">{label}</dt><dd className="mt-1 font-medium text-slate-700">{value == null ? "N/A" : String(value)}</dd></div>)}</dl>
    {result.usage_records.length > 0 && <div className="mt-4"><h4 className="mb-2 text-xs font-semibold text-muted">Recorded API calls</h4><div className="space-y-1">{result.usage_records.map((usage, index) => <div className="flex flex-wrap justify-between gap-2 rounded bg-slate-50 px-2 py-1.5 text-xs" key={`${usage.stage}-${usage.attempt_number}-${index}`}><span>{usage.stage} · {usage.status} · {usage.model_name || "unknown model"}</span><span>{usage.input_tokens ?? "N/A"} in / {usage.output_tokens ?? "N/A"} out · {usage.estimated_api_cost == null ? "cost N/A" : `$${usage.estimated_api_cost.toFixed(8)}`}</span></div>)}</div></div>}
    </details>
    {Array.isArray(result.metrics.stage_trace) && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Execution stage trace</summary><ol className="mt-2 space-y-1 text-xs">{result.metrics.stage_trace.map((entry, index) => { const stage = entry as { stage?: string; status?: string; latency_ms?: number; reason?: string }; return <li key={`${stage.stage}-${index}`} className="flex flex-wrap justify-between gap-2 rounded bg-slate-50 p-2"><span>{stage.stage || "stage"} · {stage.status || "unknown"}{stage.reason ? ` · ${stage.reason}` : ""}</span><span>{formatMetric(stage.latency_ms, " ms")}</span></li>; })}</ol></details>}
    {Boolean(result.metrics.token_accounting && typeof result.metrics.token_accounting === "object") && <details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium text-slate-600">Prompt component token estimates and call usage</summary><dl className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">{Object.entries(result.metrics.token_accounting as Record<string, unknown>).filter(([, value]) => ["number", "string", "boolean"].includes(typeof value)).map(([key, value]) => <div key={key}><dt className="break-words text-muted">{key.replace(/_/g, " ")}</dt><dd className="mt-1 font-medium">{String(value)}</dd></div>)}</dl><p className="mt-2 text-[11px] text-muted">Per-component prompt categories are estimates; provider-reported call totals are authoritative when available.</p></details>}
  </section>;
}

function ConversationTokenTrend({ turns }: { turns: ConversationTurn[] }) {
  const colors: Record<ConversationalApproach, string> = { experiment_1: "#64748b", experiment_2: "#0d9488", experiment_3: "#2563eb" };
  const series = APPROACH_OPTIONS.map((approach) => ({
    ...approach,
    points: turns.map((turn, index) => ({ x: turns.length < 2 ? 120 : 12 + index * (216 / (turns.length - 1)), y: turn.results.find((result) => result.approach === approach.id)?.total_tokens, turn: turn.turn_number }))
      .filter((point) => typeof point.y === "number"),
  })).filter((item) => item.points.length > 0);
  const values = series.flatMap((item) => item.points.map((point) => point.y as number));
  if (values.length < 2) return <div className="mt-4 border-t border-line pt-3"><h3 className="text-xs font-semibold">Actual token trend</h3><p className="mt-2 text-xs text-muted">Trend needs at least two recorded token values. No values are estimated for this chart.</p></div>;
  const min = Math.min(...values); const max = Math.max(...values); const span = Math.max(1, max - min);
  return <div className="mt-4 border-t border-line pt-3"><h3 className="text-xs font-semibold">Actual input + output tokens per turn</h3><svg viewBox="0 0 240 90" role="img" aria-label="Recorded token usage by turn" className="mt-2 h-24 w-full overflow-visible"><line x1="8" y1="78" x2="232" y2="78" stroke="#cbd5e1" strokeWidth="1" />{series.map((item) => { const coords = item.points.map((point) => `${point.x},${76 - (((point.y as number) - min) / span) * 64}`).join(" "); return <g key={item.id}><polyline points={coords} fill="none" stroke={colors[item.id]} strokeWidth="2" />{item.points.map((point) => <circle key={point.turn} cx={point.x} cy={76 - (((point.y as number) - min) / span) * 64} r="2.5" fill={colors[item.id]}><title>{`Turn ${point.turn}: ${point.y} tokens`}</title></circle>)}</g>; })}</svg><div className="flex flex-wrap gap-2 text-[10px]">{series.map((item) => <span key={item.id} style={{ color: colors[item.id] }}>● {item.label}</span>)}</div><p className="mt-1 text-[10px] text-muted">Min {min} · max {max} · missing turn values omitted</p></div>;
}

function MarkdownAnswer({ value }: { value: string }) {
  const blocks = value.split(/```([^\n`]*)\n([\s\S]*?)```/g);
  return <div className="space-y-3 break-words text-sm leading-6 text-slate-700">{blocks.map((part, index) => {
    if (index % 3 === 0) return part.trim() ? <p key={index} className="whitespace-pre-wrap">{part.split(/(`[^`]+`)/g).map((segment, item) => segment.startsWith("`") && segment.endsWith("`") ? <code key={item} className="rounded bg-slate-100 px-1 py-0.5 font-mono text-xs">{segment.slice(1, -1)}</code> : segment)}</p> : null;
    if (index % 3 === 1) return null;
    const language = blocks[index - 1]?.trim();
    return <CodeBlock key={index} language={language} code={part.replace(/\n$/, "")} />;
  })}</div>;
}

function CodeBlock({ language, code }: { language?: string; code: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch { /* Clipboard access can be unavailable on non-secure origins. */ }
  }
  return <div className="overflow-hidden rounded-md border border-line bg-slate-50"><div className="flex items-center justify-between border-b border-line px-3 py-1.5 text-[11px] text-muted"><span>{language || "code"}</span><button type="button" onClick={() => void copy()} className="inline-flex items-center gap-1 hover:text-slate-900" aria-label="Copy code"><Clipboard size={12} />{copied ? <><Check size={12} />Copied</> : "Copy"}</button></div><pre className="overflow-x-auto p-3 font-mono text-xs leading-5"><code>{code}</code></pre></div>;
}

export default function AskCodePilot() {
  const { repositories, selectedId, selectedRepository, setSelectedId } = useRepositories();
  const [summaries, setSummaries] = useState<ConversationSummary[]>([]);
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [metrics, setMetrics] = useState<ConversationMetrics | null>(null);
  const [conversationId, setConversationId] = useState("");
  const [mode, setMode] = useState<ConversationMode>("normal");
  const [approach, setApproach] = useState<ConversationalApproach>("experiment_3");
  const [tokenBudget, setTokenBudget] = useState(6000);
  const [ablationPreset, setAblationPreset] = useState<"full" | "no_rewrite" | "no_memory" | "no_summary" | "no_dedup" | "fixed_window" | "no_evidence_reuse">("full");
  const [search, setSearch] = useState("");
  const [question, setQuestion] = useState("");
  const [loadingList, setLoadingList] = useState(false);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    setConversation(null);
    setConversationId("");
    setMetrics(null);
    if (!selectedId) { setSummaries([]); return () => { active = false; }; }
    setLoadingList(true);
    void listConversations(selectedId).then((items) => {
      if (!active) return;
      setSummaries(items);
      if (items[0]) {
        setConversationId(items[0].id);
        return getConversation(items[0].id).then((value) => { if (active) setConversation(value); });
      }
    }).catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : "Could not load conversations."); })
      .finally(() => { if (active) setLoadingList(false); });
    return () => { active = false; };
  }, [selectedId]);

  useEffect(() => {
    if (!conversationId || conversation?.id !== conversationId) return;
    let active = true;
    void getConversationMetrics(conversationId).then((value) => { if (active) setMetrics(value); }).catch(() => { if (active) setMetrics(null); });
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    return () => { active = false; };
  }, [conversationId, conversation?.turns.length, conversation?.id]);

  useEffect(() => {
    if (!sending || !conversationId) return;
    let active = true;
    const timer = window.setInterval(() => {
      void getConversation(conversationId).then((value) => {
        if (active) setConversation(value);
      }).catch(() => undefined);
    }, 1200);
    return () => { active = false; window.clearInterval(timer); };
  }, [sending, conversationId]);

  const filteredSummaries = useMemo(() => summaries.filter((item) => item.title.toLowerCase().includes(search.toLowerCase())), [summaries, search]);
  const rewriteUsage = metrics?.stage_usage.filter((item) => item.stage === "query_rewriting") || [];
  const rewriteInputTotal = rewriteUsage.length > 0 && rewriteUsage.every((item) => item.input_tokens != null)
    ? rewriteUsage.reduce((total, item) => total + (item.input_tokens || 0), 0) : null;
  const rewriteOutputTotal = rewriteUsage.length > 0 && rewriteUsage.every((item) => item.output_tokens != null)
    ? rewriteUsage.reduce((total, item) => total + (item.output_tokens || 0), 0) : null;
  const rewriteCostTotal = rewriteUsage.length > 0 && rewriteUsage.every((item) => item.status === "completed" && item.estimated_api_cost != null)
    ? rewriteUsage.reduce((total, item) => total + (item.estimated_api_cost || 0), 0) : null;
  const rewriteLatencyTotal = rewriteUsage.length > 0 && rewriteUsage.every((item) => item.latency_ms != null)
    ? rewriteUsage.reduce((total, item) => total + (item.latency_ms || 0), 0) : null;

  async function refreshConversationList(repoId: string, chooseId?: string) {
    const items = await listConversations(repoId);
    setSummaries(items);
    if (chooseId) setConversationId(chooseId);
  }

  async function createNewConversation() {
    if (!selectedRepository || selectedRepository.status !== "completed") return;
    setError("");
    try {
      const created = await createConversation({ repository_id: selectedRepository.id, mode, approach, token_budget: tokenBudget, ablation_preset: ablationPreset });
      setConversation(created);
      setConversationId(created.id);
      setMetrics(null);
      await refreshConversationList(selectedRepository.id, created.id);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not create conversation."); }
  }

  async function selectConversation(id: string) {
    setConversationId(id);
    setLoadingConversation(true);
    setError("");
    try {
      const loaded = await getConversation(id);
      setConversation(loaded);
      setMetrics(await getConversationMetrics(id));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not load conversation."); }
    finally { setLoadingConversation(false); }
  }

  async function renameActiveConversation() {
    if (!conversation) return;
    const title = window.prompt("Rename conversation", conversation.title);
    if (!title?.trim()) return;
    try {
      const updated = await renameConversation(conversation.id, title.trim());
      setConversation(updated);
      setSummaries((current) => current.map((item) => item.id === updated.id ? { ...item, title: updated.title, updated_at: updated.updated_at } : item));
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not rename conversation."); }
  }

  async function deleteActiveConversation() {
    if (!conversation || !window.confirm(`Delete “${conversation.title}” and its three approach histories?`)) return;
    try {
      await deleteConversation(conversation.id);
      const remaining = summaries.filter((item) => item.id !== conversation.id);
      setSummaries(remaining);
      setConversationId(remaining[0]?.id || "");
      setConversation(remaining[0] ? await getConversation(remaining[0].id) : null);
      setMetrics(null);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Could not delete conversation."); }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!conversation || sending || !question.trim()) return;
    const text = question.trim();
    setSending(true);
    setError("");
    try {
      const turn = await submitConversationTurn(conversation.id, text, tokenBudget, crypto.randomUUID());
      setQuestion("");
      const updated = await getConversation(conversation.id);
      setConversation(updated);
      setMetrics(await getConversationMetrics(conversation.id));
      await refreshConversationList(conversation.repository_id, conversation.id);
      // Keep the returned turn available even if a read replica briefly lags.
      if (!updated.turns.some((item) => item.id === turn.id)) setConversation({ ...updated, turns: [...updated.turns, turn] });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The conversational turn failed.");
      // The server may have recorded a partial result before the transport failed.
      void getConversation(conversation.id).then(setConversation).catch(() => undefined);
    } finally { setSending(false); }
  }

  const approachesInView = conversation?.mode === "comparison" ? APPROACH_OPTIONS.map((item) => item.id) : [conversation?.selected_approach || "experiment_3"] as ConversationalApproach[];

  return <>
    <PageHeader title="Ask CodePilot" description="Persistent repository conversations with independent retrieval approaches." />
    {error && <div className="mb-4"><ErrorBanner message={error} /></div>}
    <section className="mb-5 flex flex-wrap items-end gap-3 rounded-lg border border-line bg-white p-4 shadow-panel">
      <label className="min-w-[230px] flex-1 text-sm font-medium">Repository<select value={selectedId} onChange={(event) => setSelectedId(event.target.value)} className="input-control mt-1.5"><option value="">Select repository</option>{repositories.map((repo) => <option key={repo.id} value={repo.id}>{repo.name} · {repo.status}</option>)}</select></label>
      <label className="text-sm font-medium">Mode<select value={mode} onChange={(event) => setMode(event.target.value as ConversationMode)} className="input-control mt-1.5"><option value="normal">Normal chat</option><option value="comparison">Compare all 3</option></select></label>
      {mode === "normal" && <label className="min-w-[220px] text-sm font-medium">Approach<select value={approach} onChange={(event) => setApproach(event.target.value as ConversationalApproach)} className="input-control mt-1.5">{APPROACH_OPTIONS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>}
      <label className="w-36 text-sm font-medium">Token budget<input type="number" min={1} max={128000} value={tokenBudget} onChange={(event) => setTokenBudget(Math.max(1, Number(event.target.value) || 1))} className="input-control mt-1.5" /></label>
      <label className="min-w-[210px] text-sm font-medium">Complete AI ablation<select value={ablationPreset} onChange={(event) => setAblationPreset(event.target.value as typeof ablationPreset)} className="input-control mt-1.5"><option value="full">Full pipeline</option><option value="no_rewrite">Disable query rewriting</option><option value="no_memory">Disable semantic memory</option><option value="no_summary">Disable summaries</option><option value="no_dedup">Disable history deduplication</option><option value="fixed_window">Disable dynamic allocation</option><option value="no_evidence_reuse">Disable repository evidence reuse</option></select></label>
      <button type="button" onClick={() => void createNewConversation()} disabled={!selectedRepository || selectedRepository.status !== "completed"} className="btn-primary h-10 disabled:opacity-50"><MessageSquarePlus size={16} />New conversation</button>
    </section>
    {!selectedRepository ? <EmptyState title="Choose a repository" description="Select an indexed repository to create or continue a conversation." /> : selectedRepository.status !== "completed" ? <EmptyState title="Indexing is not complete" description={`Current repository status: ${selectedRepository.status}.`} /> :
      <div className="grid min-h-[620px] gap-4 xl:grid-cols-[260px_minmax(0,1fr)_260px]">
        <aside className="rounded-lg border border-line bg-white p-3 shadow-panel">
          <div className="relative"><Search size={15} className="absolute left-3 top-3 text-muted" /><input aria-label="Search conversations" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search conversations" className="input-control pl-9" /></div>
          <div className="mt-3 max-h-[68vh] space-y-1 overflow-y-auto">{loadingList ? <p className="p-3 text-sm text-muted">Loading conversations…</p> : filteredSummaries.map((item) => <button key={item.id} type="button" onClick={() => void selectConversation(item.id)} className={`w-full rounded-md p-3 text-left ${conversationId === item.id ? "bg-slate-100" : "hover:bg-slate-50"}`}><span className="block truncate text-sm font-medium">{item.title}</span><span className="mt-1 block text-xs text-muted">{item.mode === "comparison" ? "3 approaches" : APPROACH_OPTIONS.find((x) => x.id === item.selected_approach)?.label} · {item.turn_count} turns</span><span className="mt-1 block text-[11px] text-slate-400">{new Date(item.updated_at).toLocaleString()}</span></button>)}</div>
          {!loadingList && filteredSummaries.length === 0 && <p className="p-3 text-xs text-muted">No conversations found.</p>}
        </aside>

        <section className="flex min-h-[620px] min-w-0 flex-col rounded-lg border border-line bg-slate-50 shadow-panel">
          {conversation ? <><header className="flex flex-wrap items-center gap-2 border-b border-line bg-white px-4 py-3"><div className="min-w-0 flex-1"><h2 className="truncate text-sm font-semibold">{conversation.title}</h2><p className="text-xs text-muted">{conversation.mode === "comparison" ? "Independent histories for all three approaches" : APPROACH_OPTIONS.find((x) => x.id === conversation.selected_approach)?.label}</p></div><button type="button" title="Rename" onClick={() => void renameActiveConversation()} className="btn-secondary !px-2.5"><Pencil size={15} /></button><button type="button" title="Delete conversation" onClick={() => void deleteActiveConversation()} className="btn-secondary !px-2.5 text-rose-700"><Trash2 size={15} /></button></header>
            <div className="flex-1 space-y-5 overflow-y-auto p-4">
              {loadingConversation ? <div className="flex items-center gap-2 p-4 text-sm text-muted"><LoaderCircle className="animate-spin" size={17} />Loading chat history…</div> : conversation.turns.length === 0 ? <EmptyState title="Start this conversation" description="Ask a repository question. Follow-ups will be stored independently for each selected approach." /> : conversation.turns.map((turn: ConversationTurn) => <article key={turn.id} className="space-y-3"><div className="ml-auto flex max-w-3xl gap-2 rounded-lg border border-line bg-white p-3"><User size={16} className="mt-0.5 shrink-0 text-muted" /><div><div className="mb-1 text-xs text-muted">You · Turn {turn.turn_number}</div><p className="whitespace-pre-wrap text-sm leading-6">{turn.question}</p></div></div>{conversation.mode === "comparison" ? <div className="grid gap-3 2xl:grid-cols-3">{approachesInView.map((id) => <AssistantResult key={`${turn.id}-${id}`} result={turn.results.find((item) => item.approach === id)} />)}</div> : <AssistantResult result={turn.results.find((item) => item.approach === approachesInView[0])} />}
                {conversation.mode === "comparison" && <div className="overflow-x-auto rounded-md border border-line bg-white"><table className="min-w-full text-left text-xs"><thead className="bg-slate-50"><tr><th className="p-2">Metric</th>{turn.results.map((item) => <th key={item.approach} className="p-2">{item.approach_name}</th>)}</tr></thead><tbody>{[
                  ["Input tokens", (r: ConversationApproachResult) => formatMetric(r.input_tokens)], ["Output tokens", (r: ConversationApproachResult) => formatMetric(r.output_tokens)], ["Total tokens", (r: ConversationApproachResult) => formatMetric(r.total_tokens)], ["History tokens", (r: ConversationApproachResult) => formatMetric(r.conversation_history_tokens)], ["Rewrite status", (r: ConversationApproachResult) => r.query_rewrite?.status.replace("_", " ") || "N/A"], ["Rewrite input tokens", (r: ConversationApproachResult) => formatMetric(r.query_rewrite?.input_tokens)], ["Rewrite output tokens", (r: ConversationApproachResult) => formatMetric(r.query_rewrite?.output_tokens)], ["Rewrite latency", (r: ConversationApproachResult) => formatMetric(r.query_rewrite?.latency_ms, " ms")], ["Estimated API cost", (r: ConversationApproachResult) => formatApproachCost(r.estimated_api_cost, r.estimated_api_cost_available)], ["Selected chunks", (r: ConversationApproachResult) => String(r.selected_chunk_ids.length)], ["Total latency", (r: ConversationApproachResult) => formatMetric(r.total_latency_ms, " ms")],
                ].map(([label, read]) => <tr className="border-t border-line" key={String(label)}><th className="p-2 font-medium text-muted">{String(label)}</th>{turn.results.map((item) => <td className="p-2" key={item.approach}>{(read as (r: ConversationApproachResult) => string)(item)}</td>)}</tr>)}</tbody></table></div>}
                {turn.shared_input_tokens > 0 && <p className="text-right text-xs text-muted">Shared query embedding: {turn.shared_input_tokens} input tokens · {turn.shared_estimated_api_cost == null ? "cost N/A" : `$${turn.shared_estimated_api_cost.toFixed(8)}`} (counted once)</p>}
              </article>)}
              {sending && <div className="rounded-lg border border-dashed border-slate-300 bg-white p-4 text-sm text-muted"><LoaderCircle className="mr-2 inline animate-spin" size={16} />Running {conversation.mode === "comparison" ? "the three approaches in sequence" : "the selected approach"}…</div>}
              <div ref={endRef} />
            </div>
            <form onSubmit={submit} className="sticky bottom-0 border-t border-line bg-white p-3"><textarea rows={3} maxLength={12000} value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask a question or follow up on this conversation…" className="w-full resize-y border-0 bg-transparent text-sm leading-6 outline-none focus:ring-0" onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} /><div className="flex items-center justify-between border-t border-line pt-2"><span className="text-xs text-muted">Enter to send · Shift+Enter for a new line</span><button disabled={sending || !question.trim()} className="btn-primary disabled:opacity-50"><Send size={15} />{sending ? "Running…" : "Send question"}</button></div></form>
          </> : <EmptyState title="Choose or create a conversation" description="Conversations persist on the server and belong to this repository." />}
        </section>

        <aside className="rounded-lg border border-line bg-white p-4 shadow-panel">
          <h2 className="text-sm font-semibold">Conversation analytics</h2>
          <ConversationTokenTrend turns={conversation?.turns || []} />
          {!metrics ? <p className="mt-3 text-xs text-muted">Metrics appear after a turn is processed.</p> : <><p className="mt-2 text-xs text-muted">{metrics.total_turns} turns · stage-level API tokens · shared embeddings counted once · pricing {metrics.pricing_config_id || "unknown"}. Combined estimated API cost: {metrics.combined_estimated_api_cost == null ? "N/A (one or more calls lack complete usage)" : `$${metrics.combined_estimated_api_cost.toFixed(8)}`}</p><dl className="mt-4 space-y-4">{Object.entries(metrics.by_approach).map(([id, item]) => <div key={id} className="border-t border-line pt-3"><dt className="text-xs font-semibold">{APPROACH_OPTIONS.find((x) => x.id === id)?.label || id}</dt><dd className="mt-2 grid grid-cols-2 gap-2 text-xs"><span className="text-muted">Input tokens</span><span>{item.input_tokens}</span><span className="text-muted">Output tokens</span><span>{item.output_tokens}</span><span className="text-muted">Total tokens</span><span>{item.total_tokens}</span><span className="text-muted">Est. cost</span><span>{formatApproachCost(item.estimated_api_cost, item.estimated_api_cost_available)}</span><span className="text-muted">Failures</span><span>{item.failed_turns}</span></dd></div>)}</dl><div className="mt-4 border-t border-line pt-3 text-xs"><div className="flex justify-between"><span className="text-muted">Shared embedding input</span><span>{metrics.shared_input_tokens}</span></div><div className="mt-1 flex justify-between"><span className="text-muted">Shared embedding cost</span><span>{metrics.shared_estimated_api_cost == null ? "N/A" : `$${metrics.shared_estimated_api_cost.toFixed(8)}`}</span></div></div><div className="mt-4 border-t border-line pt-3 text-xs"><h3 className="font-semibold">Query rewriting overhead</h3>{rewriteUsage.length === 0 ? <p className="mt-1 text-muted">No rewrite API calls were needed or recorded.</p> : <div className="mt-2 grid grid-cols-2 gap-2"><span className="text-muted">Input tokens</span><span>{rewriteInputTotal ?? "N/A"}</span><span className="text-muted">Output tokens</span><span>{rewriteOutputTotal ?? "N/A"}</span><span className="text-muted">API latency</span><span>{formatMetric(rewriteLatencyTotal, " ms")}</span><span className="text-muted">Estimated cost</span><span>{rewriteCostTotal == null ? "N/A" : `$${rewriteCostTotal.toFixed(8)}`}</span></div>}</div><details className="mt-4 border-t border-line pt-3"><summary className="cursor-pointer text-xs font-medium">All recorded API calls ({metrics.stage_usage.length})</summary><div className="mt-2 space-y-1">{metrics.stage_usage.map((item, index) => <div className="rounded bg-slate-50 p-2 text-[11px]" key={`${item.stage}-${index}`}>{item.approach || "Shared"} · {item.stage} · {item.status}<div className="text-muted">{item.input_tokens ?? "N/A"} in / {item.output_tokens ?? "N/A"} out · {item.estimated_api_cost == null ? "cost N/A" : `$${item.estimated_api_cost.toFixed(8)}`}</div></div>)}</div></details></>}
        </aside>
      </div>}
  </>;
}

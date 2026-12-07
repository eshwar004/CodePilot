export type JobStatus = "pending" | "processing" | "pausing" | "paused" | "completed" | "failed" | "cancelled" | "skipped";

export interface RepositoryIndexResponse {
  repository_id: string;
  ingestion_job_id: string;
  status: JobStatus;
  message: string;
}

export interface IngestionStatusResponse {
  repository_id: string;
  ingestion_job_id: string;
  status: JobStatus;
  current_stage: string | null;
  progress: number;
  files_processed: number;
  files_skipped: number;
  total_files: number;
  current_file_path: string | null;
  chunks_created: number;
  error_message: string | null;
}

export interface Citation {
  chunk_id: string;
  file_path: string;
  start_line: number;
  end_line: number;
  claim: string;
  quote: string;
}

export interface QueryResponse {
  question: string;
  answer: string;
  root_cause: string | null;
  evidence: Citation[];
  suggested_fix: string | null;
  confidence: "high" | "medium" | "low";
  evidence_sufficient: boolean;
  uncertainty: string | null;
  approach: string;
  repository_id: string;
  repository_commit_sha: string | null;
  retrieved_chunk_ids: string[];
  retrieved_chunk_locations: Array<Record<string, unknown>>;
  ranked_chunk_ids: string[];
  ranked_chunk_locations: Array<Record<string, unknown>>;
  selected_chunk_ids: string[];
  retrieval_iterations: number;
  retrieval_latency_ms: number;
  ranking_latency_ms: number;
  adaptive_latency_ms: number;
  context_selection_latency_ms: number;
  generation_latency_ms: number;
  total_latency_ms: number;
  llm_calls: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  token_usage_estimated: boolean;
  cached_input_tokens: number;
  token_accounting: Record<string, unknown>;
}

export interface ExperimentResult {
  experiment_id: string;
  experiment_name: string;
  status: "completed" | "failed" | "skipped";
  answer: string | null;
  root_cause: string | null;
  evidence: Citation[];
  suggested_fix: string | null;
  confidence: "high" | "medium" | "low" | null;
  evidence_sufficient: boolean | null;
  retrieved_chunk_ids: string[];
  retrieved_chunk_locations: Array<Record<string, unknown>>;
  ranked_chunk_ids: string[];
  ranked_chunk_locations: Array<Record<string, unknown>>;
  selected_chunk_ids: string[];
  retrieval_precision: number | null;
  retrieval_recall: number | null;
  chunk_precision_at_k: number | null;
  chunk_recall_at_k: number | null;
  chunk_f1_at_k: number | null;
  ranked_chunk_precision: number | null;
  ranked_chunk_recall: number | null;
  ranked_chunk_f1: number | null;
  file_precision: number | null;
  file_recall: number | null;
  file_f1: number | null;
  ranked_file_precision: number | null;
  ranked_file_recall: number | null;
  ranked_file_f1: number | null;
  selected_chunk_precision: number | null;
  selected_chunk_recall: number | null;
  selected_chunk_f1: number | null;
  selected_file_precision: number | null;
  selected_file_recall: number | null;
  selected_file_f1: number | null;
  answer_correctness_score: number | null;
  evidence_grounding_score: number | null;
  citation_correctness_score: number | null;
  appropriate_abstention: boolean | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  retrieval_latency_ms: number | null;
  ranking_latency_ms: number | null;
  adaptive_latency_ms: number | null;
  context_selection_latency_ms: number | null;
  generation_latency_ms: number | null;
  total_latency_ms: number | null;
  llm_calls: number | null;
  retrieval_iterations: number | null;
  estimated_api_cost: number | null;
  pricing_config_id: string | null;
  error_details: string | null;
  token_usage_estimated: boolean | null;
  cached_input_tokens: number | null;
  token_accounting: Record<string, unknown>;
  metric_notes: string[];
  configuration: Record<string, unknown>;
}

export interface EvaluationResponse {
  evaluation_run_id: string;
  repository_id: string;
  repository_commit_sha: string | null;
  question: string;
  reference_answer: string | null;
  mode: "evaluation";
  experiment_results: ExperimentResult[];
  comparison_summary: Record<string, unknown>;
  estimated_api_cost: number | null;
  shared_embedding_estimated_api_cost: number | null;
  pricing_config_id: string | null;
  run_started_at: string;
  run_completed_at: string;
  total_evaluation_duration_ms: number;
}

export type ConversationalApproach = "experiment_1" | "experiment_2" | "experiment_3";
export type ConversationMode = "normal" | "comparison";

export interface ConversationSummary {
  id: string;
  repository_id: string;
  title: string;
  mode: ConversationMode;
  selected_approach: ConversationalApproach | null;
  created_at: string;
  updated_at: string;
  turn_count: number;
}

export interface ConversationUsageRecord {
  stage: string;
  approach: string | null;
  attempt_number: number;
  provider: string;
  model_name: string | null;
  status: string;
  input_tokens: number | null;
  cached_input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  usage_estimated: boolean | null;
  estimated_api_cost: number | null;
  pricing_config_id: string | null;
  latency_ms: number | null;
  provider_request_id: string | null;
  error_message: string | null;
  created_at: string;
}

export interface ConversationApproachResult {
  approach: ConversationalApproach;
  approach_name: string;
  status: "pending" | "processing" | "completed" | "failed";
  answer: string | null;
  error_message: string | null;
  evidence: Citation[];
  retrieved_chunk_ids: string[];
  ranked_chunk_ids: string[];
  selected_chunk_ids: string[];
  model_name: string | null;
  input_tokens: number | null;
  cached_input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  estimated_api_cost: number | null;
  estimated_api_cost_available?: boolean | null;
  token_usage_estimated: boolean | null;
  conversation_history_tokens: number | null;
  retrieval_latency_ms: number | null;
  ranking_latency_ms: number | null;
  context_selection_latency_ms: number | null;
  generation_latency_ms: number | null;
  total_latency_ms: number | null;
  metrics: Record<string, unknown>;
  configuration: Record<string, unknown>;
  query_rewrite: ConversationQueryRewrite | null;
  conversation_memory: ConversationMemoryDetails;
  conversation_summary: ConversationSummaryDetails;
  context_allocation: ContextAllocationDetails;
  usage_records: ConversationUsageRecord[];
}

export interface ConversationSummaryDetails {
  status?: string;
  version?: number | null;
  summary_text?: string;
  source_turn_numbers?: number[];
  estimated_api_cost?: number | null;
  net_prompt_tokens_removed_after_summary_overhead?: number;
  facts?: Array<{ statement: string; source_turn_number: number; source_role?: "user" | "assistant" | "unknown"; source_quote: string }>;
  input_tokens?: number | null;
  output_tokens?: number | null;
  latency_ms?: number;
  tokens_removed_from_active_context?: number;
  compression_ratio?: number | null;
  error?: string;
}

export interface ContextAllocationDetails {
  status?: string;
  before_tokens?: number;
  after_tokens?: number;
  tokens_removed?: number;
  duplicate_messages?: number;
  dependent_followup?: boolean;
  conversation_budget?: number;
  repository_budget?: number;
  context_utilization?: number;
  discarded_messages?: number;
  budget_overflow_events?: number;
}

export interface ConversationMemoryDetails {
  status?: string;
  index_status?: string;
  latency_ms?: number;
  error?: string;
  index_error?: string;
  scope?: { conversation_id: string; repository_id: string; approach: ConversationalApproach };
  retrieved_memories?: Array<{
    turn_number: number;
    content: string;
    similarity: number;
    source_commit_sha: string | null;
    content_truncated: boolean;
  }>;
}

export interface ConversationQueryRewrite {
  status: "not_needed" | "rewritten" | "unchanged" | "failed" | "not_applicable";
  original_question: string;
  retrieval_query: string;
  reason: string;
  latency_ms: number;
  api_call_made: boolean;
  input_tokens: number | null;
  output_tokens: number | null;
  usage_estimated: boolean | null;
}

export interface ConversationTurn {
  id: string;
  turn_number: number;
  question: string;
  status: "pending" | "processing" | "completed" | "partial" | "failed";
  created_at: string;
  completed_at: string | null;
  shared_input_tokens: number;
  shared_estimated_api_cost: number | null;
  combined_estimated_api_cost?: number | null;
  pricing_config_id?: string | null;
  results: ConversationApproachResult[];
}

export interface Conversation extends ConversationSummary {
  turns: ConversationTurn[];
}

export interface ConversationMetrics {
  conversation_id: string;
  total_turns: number;
  by_approach: Record<string, {
    turns_completed: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    estimated_api_cost: number | null;
    estimated_api_cost_available?: boolean;
    retrieval_latency_ms: number;
    generation_latency_ms: number;
    total_latency_ms: number;
    failed_turns: number;
  }>;
  shared_input_tokens: number;
  shared_estimated_api_cost: number | null;
  combined_estimated_api_cost?: number | null;
  pricing_config_id?: string | null;
  stage_usage: ConversationUsageRecord[];
}

export interface RepositoryRecord {
  id: string;
  name: string;
  githubUrl: string;
  branch: string;
  status: JobStatus;
  progress: number;
  currentStage: string | null;
  filesProcessed: number;
  filesSkipped: number;
  totalFiles: number;
  currentFilePath: string | null;
  chunksCreated: number;
  errorMessage: string | null;
  ingestionJobId: string;
  updatedAt: string;
}

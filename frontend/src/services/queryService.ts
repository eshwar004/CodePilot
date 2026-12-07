import { apiRequest } from "./api";
import type { EvaluationResponse, QueryResponse } from "../types/api";

export interface QueryInput {
  question: string;
  token_budget: number;
  mode: "normal" | "evaluation";
  conversation_context?: Array<{ role: "user" | "assistant"; content: string }>;
  expected_relevant_files?: string[];
}

export function askRepository(repositoryId: string, input: QueryInput) {
  return apiRequest<QueryResponse>(`/api/repositories/${repositoryId}/query`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function evaluateRepository(repositoryId: string, input: QueryInput) {
  return apiRequest<EvaluationResponse>(`/api/repositories/${repositoryId}/query`, {
    method: "POST",
    body: JSON.stringify({ ...input, mode: "evaluation" }),
  });
}

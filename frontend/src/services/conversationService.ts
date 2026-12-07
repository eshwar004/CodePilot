import { apiRequest } from "./api";
import type {
  Conversation, ConversationMetrics, ConversationMode, ConversationSummary,
  ConversationTurn, ConversationalApproach,
} from "../types/api";

export function listConversations(repositoryId: string) {
  return apiRequest<ConversationSummary[]>(`/api/repositories/${repositoryId}/conversations`);
}

export function createConversation(input: {
  repository_id: string;
  mode: ConversationMode;
  approach: ConversationalApproach;
  token_budget: number;
  ablation_preset: "full" | "no_rewrite" | "no_memory" | "no_summary" | "no_dedup" | "fixed_window" | "no_evidence_reuse";
}) {
  return apiRequest<Conversation>("/api/conversations", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function getConversation(conversationId: string) {
  return apiRequest<Conversation>(`/api/conversations/${conversationId}`);
}

export function renameConversation(conversationId: string, title: string) {
  return apiRequest<Conversation>(`/api/conversations/${conversationId}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export function deleteConversation(conversationId: string) {
  return apiRequest<void>(`/api/conversations/${conversationId}`, { method: "DELETE" });
}

export function submitConversationTurn(
  conversationId: string,
  question: string,
  tokenBudget: number,
  idempotencyKey: string,
) {
  return apiRequest<ConversationTurn>(`/api/conversations/${conversationId}/turns`, {
    method: "POST",
    body: JSON.stringify({ question, token_budget: tokenBudget, idempotency_key: idempotencyKey }),
  });
}

export function getConversationMetrics(conversationId: string) {
  return apiRequest<ConversationMetrics>(`/api/conversations/${conversationId}/metrics`);
}

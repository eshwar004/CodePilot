import { apiRequest } from "./api";
import type { IngestionStatusResponse, RepositoryIndexResponse } from "../types/api";

export function indexRepository(githubUrl: string, branch: string) {
  return apiRequest<RepositoryIndexResponse>("/api/repositories/index", {
    method: "POST",
    body: JSON.stringify({ github_url: githubUrl, branch }),
  });
}

export function getRepositoryStatus(repositoryId: string) {
  return apiRequest<IngestionStatusResponse>(`/api/repositories/${repositoryId}/status`);
}

export function pauseRepositoryIndexing(repositoryId: string) {
  return apiRequest<IngestionStatusResponse>(`/api/repositories/${repositoryId}/pause`, { method: "POST" });
}

export function resumeRepositoryIndexing(repositoryId: string) {
  return apiRequest<IngestionStatusResponse>(`/api/repositories/${repositoryId}/resume`, { method: "POST" });
}

export function deleteRepository(repositoryId: string) {
  return apiRequest<{ repository_id: string; message: string }>(`/api/repositories/${repositoryId}`, { method: "DELETE" });
}

export function retryRepositoryIndexing(repositoryId: string) {
  return apiRequest<RepositoryIndexResponse>(`/api/repositories/${repositoryId}/retry`, { method: "POST" });
}

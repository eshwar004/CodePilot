import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { PropsWithChildren } from "react";
import type { EvaluationResponse, IngestionStatusResponse, QueryResponse, RepositoryRecord } from "../types/api";
import { getRepositoryStatus } from "../services/repositoryService";

const STORAGE_KEY = "codepilot.repositories.v1";
const SELECTED_KEY = "codepilot.selectedRepository.v1";
const ASK_HISTORY_KEY = "codepilot.askHistory.v1";
const EVALUATION_WORKSPACE_KEY = "codepilot.evaluationWorkspace.v1";

export interface AskConversationItem {
  question: string;
  answer: QueryResponse;
}

export interface EvaluationWorkspace {
  repositoryId: string;
  question: string;
  tokenBudget: number;
  expectedRelevantFiles: string;
  result: EvaluationResponse | null;
}

const EMPTY_EVALUATION_WORKSPACE: EvaluationWorkspace = {
  repositoryId: "",
  question: "",
  tokenBudget: 6000,
  expectedRelevantFiles: "",
  result: null,
};

interface RepositoryContextValue {
  repositories: RepositoryRecord[];
  selectedId: string;
  selectedRepository: RepositoryRecord | undefined;
  setSelectedId: (id: string) => void;
  saveRepository: (record: RepositoryRecord) => void;
  removeRepository: (id: string) => void;
  updateStatus: (id: string, status: IngestionStatusResponse) => void;
  refreshRepository: (id: string) => Promise<void>;
  askHistoryByRepository: Record<string, AskConversationItem[]>;
  appendAskConversation: (repositoryId: string, item: AskConversationItem) => void;
  evaluationWorkspace: EvaluationWorkspace;
  updateEvaluationWorkspace: (updates: Partial<EvaluationWorkspace>) => void;
}

const RepositoryContext = createContext<RepositoryContextValue | null>(null);

function loadRepositories(): RepositoryRecord[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(parsed) ? (parsed as RepositoryRecord[]) : [];
  } catch {
    return [];
  }
}

function loadAskHistory(): Record<string, AskConversationItem[]> {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(ASK_HISTORY_KEY) || "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, AskConversationItem[]>)
      : {};
  } catch {
    return {};
  }
}

function loadEvaluationWorkspace(): EvaluationWorkspace {
  try {
    const parsed = JSON.parse(localStorage.getItem(EVALUATION_WORKSPACE_KEY) || "null") as Partial<EvaluationWorkspace> | null;
    if (parsed && typeof parsed === "object") {
      return {
        repositoryId: typeof parsed.repositoryId === "string" ? parsed.repositoryId : "",
        question: typeof parsed.question === "string" ? parsed.question : "",
        tokenBudget: typeof parsed.tokenBudget === "number" ? parsed.tokenBudget : 6000,
        expectedRelevantFiles: typeof parsed.expectedRelevantFiles === "string" ? parsed.expectedRelevantFiles : "",
        result: parsed.result ?? null,
      };
    }
  } catch {
    // Ignore malformed or unavailable saved browser data.
  }
  return EMPTY_EVALUATION_WORKSPACE;
}

function persist(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Keep the current session usable if browser storage is full or unavailable.
  }
}

export function RepositoryProvider({ children }: PropsWithChildren) {
  const [repositories, setRepositories] = useState<RepositoryRecord[]>(loadRepositories);
  const [selectedId, setSelected] = useState(() => localStorage.getItem(SELECTED_KEY) || "");
  const [askHistoryByRepository, setAskHistoryByRepository] = useState(loadAskHistory);
  const [evaluationWorkspace, setEvaluationWorkspace] = useState(loadEvaluationWorkspace);

  useEffect(() => persist(STORAGE_KEY, repositories), [repositories]);
  useEffect(() => persist(ASK_HISTORY_KEY, askHistoryByRepository), [askHistoryByRepository]);
  useEffect(() => persist(EVALUATION_WORKSPACE_KEY, evaluationWorkspace), [evaluationWorkspace]);
  useEffect(() => {
    if (selectedId) localStorage.setItem(SELECTED_KEY, selectedId);
  }, [selectedId]);

  const setSelectedId = useCallback((id: string) => setSelected(id), []);
  const saveRepository = useCallback((record: RepositoryRecord) => {
    setRepositories((current) => [record, ...current.filter((item) => item.id !== record.id)]);
    setSelected(record.id);
  }, []);

  const removeRepository = useCallback((id: string) => {
    setRepositories((current) => current.filter((item) => item.id !== id));
    setSelected((current) => {
      if (current !== id) return current;
      localStorage.removeItem(SELECTED_KEY);
      return "";
    });
  }, []);

  const applyStatus = useCallback((id: string, status: IngestionStatusResponse) => {
    setRepositories((current) =>
      current.map((item) =>
        item.id === id
          ? {
              ...item,
              status: status.status,
              progress: status.progress,
              currentStage: status.current_stage,
              filesProcessed: status.files_processed,
              filesSkipped: status.files_skipped,
              totalFiles: status.total_files,
              currentFilePath: status.current_file_path,
              chunksCreated: status.chunks_created,
              errorMessage: status.error_message,
              ingestionJobId: status.ingestion_job_id,
              updatedAt: new Date().toISOString(),
            }
          : item,
      ),
    );
  }, []);

  const refreshRepository = useCallback(async (id: string) => {
    const status = await getRepositoryStatus(id);
    applyStatus(id, status);
  }, [applyStatus]);

  const appendAskConversation = useCallback((repositoryId: string, item: AskConversationItem) => {
    setAskHistoryByRepository((current) => ({
      ...current,
      [repositoryId]: [...(current[repositoryId] || []), item],
    }));
  }, []);

  const updateEvaluationWorkspace = useCallback((updates: Partial<EvaluationWorkspace>) => {
    setEvaluationWorkspace((current) => {
      const changesRunInputs = ["repositoryId", "question", "tokenBudget", "expectedRelevantFiles"]
        .some((key) => key in updates);
      const result = "result" in updates
        ? updates.result ?? null
        : changesRunInputs ? null : current.result;
      return { ...current, ...updates, result };
    });
  }, []);

  const activeRepositoryIds = repositories
    .filter((item) => ["pending", "processing", "pausing", "paused"].includes(item.status))
    .map((item) => item.id)
    .join(",");

  useEffect(() => {
    let disposed = false;
    const refreshActive = async () => {
      const active = activeRepositoryIds ? activeRepositoryIds.split(",") : [];
      await Promise.all(
        active.map(async (id) => {
          try {
            const status = await getRepositoryStatus(id);
            if (!disposed) applyStatus(id, status);
          } catch {
            // A temporary network failure should not discard the saved repository.
          }
        }),
      );
    };
    void refreshActive();
    if (activeRepositoryIds) {
      const timer = window.setInterval(() => void refreshActive(), 3000);
      return () => {
        disposed = true;
        window.clearInterval(timer);
      };
    }
    return () => {
      disposed = true;
    };
  }, [activeRepositoryIds, applyStatus]);

  const value = useMemo(
    () => ({
      repositories,
      selectedId,
      selectedRepository: repositories.find((item) => item.id === selectedId),
      setSelectedId,
      saveRepository,
      removeRepository,
      updateStatus: applyStatus,
      refreshRepository,
      askHistoryByRepository,
      appendAskConversation,
      evaluationWorkspace,
      updateEvaluationWorkspace,
    }),
    [repositories, selectedId, setSelectedId, saveRepository, removeRepository, applyStatus, refreshRepository,
      askHistoryByRepository, appendAskConversation, evaluationWorkspace, updateEvaluationWorkspace],
  );

  return <RepositoryContext.Provider value={value}>{children}</RepositoryContext.Provider>;
}

export function useRepositories() {
  const context = useContext(RepositoryContext);
  if (!context) throw new Error("useRepositories must be used within RepositoryProvider.");
  return context;
}

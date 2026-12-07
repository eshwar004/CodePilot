import { useState } from "react";
import { LoaderCircle, Pause, Play, RotateCw, Trash2 } from "lucide-react";
import { ErrorBanner } from "./common";
import { useRepositories } from "../context/RepositoryContext";
import { deleteRepository, getRepositoryStatus, pauseRepositoryIndexing, resumeRepositoryIndexing, retryRepositoryIndexing } from "../services/repositoryService";
import type { RepositoryRecord } from "../types/api";

export default function RepositoryActions({ repository, compact = false }: { repository: RepositoryRecord; compact?: boolean }) {
  const { updateStatus, removeRepository } = useRepositories();
  const [busy, setBusy] = useState<"pause" | "resume" | "retry" | "delete" | "">("");
  const [error, setError] = useState("");
  const canPause = repository.status === "processing" || repository.status === "pending";
  const canResume = repository.status === "paused" || repository.status === "pausing";

  async function control(action: "pause" | "resume") {
    setBusy(action);
    setError("");
    try {
      const status = action === "pause"
        ? await pauseRepositoryIndexing(repository.id)
        : await resumeRepositoryIndexing(repository.id);
      updateStatus(repository.id, status);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : `Could not ${action} indexing.`);
    } finally {
      setBusy("");
    }
  }

  async function remove() {
    const message = repository.status === "processing" || repository.status === "pending" || repository.status === "paused" || repository.status === "pausing"
      ? `Delete ${repository.name} and all its database records? Its active indexing job will stop at the next safe checkpoint. This cannot be undone.`
      : `Delete ${repository.name} and all its indexed database records? This cannot be undone.`;
    if (!window.confirm(message)) return;
    setBusy("delete");
    setError("");
    try {
      await deleteRepository(repository.id);
      removeRepository(repository.id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not delete repository.");
    } finally {
      setBusy("");
    }
  }

  async function retry() {
    if (!window.confirm(`Restart indexing for ${repository.name}? This will run parsing and embeddings again. Any existing completed index will be kept unless the new attempt succeeds.`)) return;
    setBusy("retry");
    setError("");
    try {
      await retryRepositoryIndexing(repository.id);
      updateStatus(repository.id, await getRepositoryStatus(repository.id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not restart indexing.");
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="min-w-[125px]">
      <div className={`flex flex-wrap gap-2 ${compact ? "justify-end" : ""}`}>
        {canPause && <button type="button" disabled={Boolean(busy)} onClick={() => void control("pause")} className="btn-secondary" title="Pause indexing"><Pause size={14} />Pause</button>}
        {canResume && <button type="button" disabled={Boolean(busy)} onClick={() => void control("resume")} className="btn-secondary" title="Resume indexing">{busy === "resume" ? <LoaderCircle size={14} className="animate-spin" /> : <Play size={14} />}Resume</button>}
        {repository.status === "pausing" && !busy && <span className="self-center text-xs text-amber-800">Pausing…</span>}
        {repository.status === "processing" && <button type="button" disabled={Boolean(busy)} onClick={() => void retry()} className="btn-secondary" title="Restart a stalled indexing job">{busy === "retry" ? <LoaderCircle size={14} className="animate-spin" /> : <RotateCw size={14} />}Restart</button>}
        <button type="button" disabled={Boolean(busy)} onClick={() => void remove()} className="btn-danger" title="Delete repository and indexed data">
          {busy === "delete" ? <LoaderCircle size={14} className="animate-spin" /> : <Trash2 size={14} />}Delete
        </button>
      </div>
      {error && <div className="mt-2 min-w-[220px]"><ErrorBanner message={error} /></div>}
    </div>
  );
}

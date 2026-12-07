import { Check, Circle, CircleAlert, LoaderCircle, Pause } from "lucide-react";
import type { JobStatus } from "../types/api";

const stages = [
  { id: "cloning", title: "Clone repository", detail: "Creating a shallow checkout of the selected GitHub branch." },
  { id: "discovering_files", title: "Find source files", detail: "Scanning tracked files and applying supported-file, ignore, and size filters." },
  { id: "parsing", title: "Parse source files", detail: "Reading source files and extracting Python syntax, definitions, and metadata." },
  { id: "chunking", title: "Build code chunks", detail: "Grouping code into module, class, and function-sized pieces." },
  { id: "dependency_analysis", title: "Map code dependencies", detail: "Resolving local imports, calls, inheritance, and class references." },
  { id: "generating_embeddings", title: "Generate embeddings", detail: "Turning code chunks into vectors in batches for semantic search." },
  { id: "storing_index", title: "Save search index", detail: "Writing documents, chunks, dependencies, and vectors to PostgreSQL." },
  { id: "completed", title: "Ready to query", detail: "The repository index is saved and available for questions." },
];

function stageIndex(currentStage: string | null) {
  if (currentStage === "queued") return -1;
  return stages.findIndex((stage) => stage.id === currentStage);
}

export default function IndexingActivity({
  status,
  currentStage,
  filesProcessed,
  filesSkipped,
  totalFiles,
  currentFilePath,
  chunksCreated,
  errorMessage,
}: {
  status: JobStatus;
  currentStage: string | null;
  filesProcessed: number;
  filesSkipped: number;
  totalFiles: number;
  currentFilePath: string | null;
  chunksCreated: number;
  errorMessage: string | null;
}) {
  const currentIndex = stageIndex(currentStage);
  const activeStep = status === "completed" ? stages.length - 1 : currentIndex;
  const current = currentIndex >= 0 ? stages[currentIndex] : null;
  const title = status === "completed"
    ? "Indexing complete"
    : status === "failed"
      ? `Stopped during ${current?.title.toLowerCase() || "indexing"}`
      : status === "pending"
        ? "Waiting to start"
        : status === "pausing"
          ? "Pause requested"
          : status === "paused"
            ? "Indexing paused"
            : status === "cancelled"
              ? "Indexing cancelled"
        : current?.title || "Starting indexing";
  const detail = status === "completed"
    ? `${filesProcessed} source files parsed${filesSkipped ? `, ${filesSkipped} skipped` : ""}, and ${chunksCreated} code chunks created. You can ask questions now.`
    : status === "failed"
      ? errorMessage || "Indexing failed. Check the backend logs for details."
      : status === "pending"
        ? "The indexing job is queued and will begin shortly."
        : status === "pausing"
          ? "The current operation will finish, then indexing will pause safely."
          : status === "paused"
            ? `Paused during ${current?.title.toLowerCase() || "indexing"}. Resume to continue.`
            : status === "cancelled"
              ? "The indexing job was cancelled."
        : current?.detail || "The backend is preparing the indexing job.";

  return (
    <div className="min-w-[220px] max-w-[360px]">
      <div className="flex items-center gap-2">
        {status === "processing" ? <LoaderCircle size={15} className="shrink-0 animate-spin text-blue-700" /> : status === "pausing" ? <Pause size={15} className="shrink-0 text-amber-700" /> : status === "paused" ? <Pause size={15} className="shrink-0 text-slate-600" /> : status === "failed" || status === "cancelled" ? <CircleAlert size={15} className="shrink-0 text-rose-700" /> : status === "completed" ? <Check size={15} className="shrink-0 text-emerald-700" /> : <Circle size={15} className="shrink-0 text-amber-700" />}
        <span className="text-sm font-medium text-slate-800">{title}</span>
      </div>
      <p className="mt-1 text-xs leading-5 text-muted">{detail}</p>
      {status !== "failed" && status !== "completed" && currentStage === "parsing" && totalFiles > 0 && (
        <div className="mt-1 space-y-1 text-xs text-slate-500">
          <p>{filesProcessed} of {totalFiles} files parsed{filesSkipped ? ` · ${filesSkipped} skipped` : ""}</p>
          {currentFilePath && <p className="break-all" title={currentFilePath}>Currently parsing: <span className="font-mono">{currentFilePath}</span></p>}
        </div>
      )}
      {status !== "failed" && status !== "completed" && currentStage === "generating_embeddings" && chunksCreated > 0 && (
        <p className="mt-1 text-xs text-slate-500">Preparing embeddings for {chunksCreated} chunks</p>
      )}
      <details className="group mt-2">
        <summary className="cursor-pointer text-xs font-medium text-slate-600 hover:text-slate-900">View indexing steps</summary>
        <ol className="mt-3 space-y-2 border-l border-slate-200 pl-3">
          {status === "pending" && <li className="-ml-[19px] flex gap-2 text-xs text-muted"><Circle size={13} className="shrink-0 bg-white" />Waiting in queue</li>}
          {stages.map((stage, index) => {
            const complete = status === "completed" || index < activeStep;
            const active = (status === "processing" || status === "pausing") && index === activeStep;
            const paused = status === "paused" && index === activeStep;
            const failed = status === "failed" && index === activeStep;
            const future = !complete && !active && !paused && !failed;
            return (
              <li key={stage.id} className={`-ml-[19px] flex gap-2 text-xs ${active ? "font-medium text-blue-800" : paused ? "font-medium text-slate-700" : failed ? "font-medium text-rose-800" : complete ? "text-emerald-800" : "text-slate-400"}`}>
                {complete ? <Check size={13} className="shrink-0 bg-white" /> : active ? <LoaderCircle size={13} className="shrink-0 animate-spin bg-white" /> : paused ? <Pause size={13} className="shrink-0 bg-white" /> : failed ? <CircleAlert size={13} className="shrink-0 bg-white" /> : <Circle size={13} className={`shrink-0 bg-white ${future ? "text-slate-300" : ""}`} />}
                <span>{stage.title}{active ? " · running" : paused ? " · paused" : failed ? " · failed" : ""}</span>
              </li>
            );
          })}
        </ol>
      </details>
    </div>
  );
}

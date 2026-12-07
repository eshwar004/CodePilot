import { FormEvent, useState } from "react";
import { ArrowUpRight, GitBranch, LoaderCircle, Plus } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorBanner, PageHeader, StatusBadge } from "../components/common";
import IndexingActivity from "../components/IndexingActivity";
import RepositoryActions from "../components/RepositoryActions";
import { useRepositories } from "../context/RepositoryContext";
import { indexRepository } from "../services/repositoryService";
import type { RepositoryRecord } from "../types/api";

function repoNameFromUrl(url: string) {
  return url.replace(/\/$/, "").split("/").slice(-2).join("/") || url;
}

export default function Repositories() {
  const { repositories, saveRepository } = useRepositories();
  const [githubUrl, setGithubUrl] = useState("");
  const [branch, setBranch] = useState("main");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");
    setSubmitting(true);
    try {
      const result = await indexRepository(githubUrl.trim(), branch.trim());
      const record: RepositoryRecord = {
        id: result.repository_id,
        name: repoNameFromUrl(githubUrl.trim()),
        githubUrl: githubUrl.trim().replace(/\/$/, ""),
        branch: branch.trim(),
        status: result.status,
        progress: 0,
        currentStage: "queued",
        filesProcessed: 0,
        filesSkipped: 0,
        totalFiles: 0,
        currentFilePath: null,
        chunksCreated: 0,
        errorMessage: null,
        ingestionJobId: result.ingestion_job_id,
        updatedAt: new Date().toISOString(),
      };
      saveRepository(record);
      setNotice(result.message || "Repository indexing was queued.");
      setGithubUrl("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not submit repository.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <PageHeader title="Repositories" description="Connect public GitHub repositories and follow their indexing progress." />
      <section className="mb-7 rounded-lg border border-line bg-white p-5 shadow-panel sm:p-6">
        <div className="mb-5 flex items-start gap-3"><span className="flex h-9 w-9 items-center justify-center rounded-md bg-slate-100 text-slate-700"><Plus size={18} /></span><div><h2 className="text-sm font-semibold">Add a repository</h2><p className="mt-1 text-sm text-muted">The backend currently accepts public GitHub repositories.</p></div></div>
        <form onSubmit={submit} className="grid gap-4 md:grid-cols-[minmax(0,1fr)_220px_auto] md:items-end">
          <label className="block text-sm font-medium">GitHub repository URL
            <input required type="url" maxLength={512} placeholder="https://github.com/owner/project" value={githubUrl} onChange={(event) => setGithubUrl(event.target.value)} className="input-control mt-1.5" />
          </label>
          <label className="block text-sm font-medium">Branch
            <input required maxLength={255} value={branch} onChange={(event) => setBranch(event.target.value)} className="input-control mt-1.5" />
          </label>
          <button type="submit" disabled={submitting} className="btn-primary h-10 disabled:cursor-not-allowed disabled:opacity-60">
            {submitting ? <LoaderCircle size={16} className="animate-spin" /> : <Plus size={16} />}{submitting ? "Submitting…" : "Index repository"}
          </button>
        </form>
        {error && <div className="mt-4"><ErrorBanner message={error} /></div>}
        {notice && <div role="status" className="mt-4 rounded-md border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</div>}
      </section>

      <section className="rounded-lg border border-line bg-white shadow-panel">
        <div className="border-b border-line px-5 py-4"><h2 className="text-sm font-semibold">Repositories saved in this browser</h2><p className="mt-1 text-xs text-muted">The backend does not currently expose an endpoint to list all repositories.</p></div>
        {repositories.length === 0 ? (
          <div className="p-5"><EmptyState title="No repositories saved" description="Submit a GitHub URL above. Its indexing status will appear here and refresh automatically." /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-[820px] w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-medium uppercase tracking-wide text-slate-500"><tr><th className="px-5 py-3">Repository</th><th className="px-5 py-3">Branch</th><th className="px-5 py-3">Commit</th><th className="px-5 py-3">Status / progress</th><th className="px-5 py-3">Files · chunks</th><th className="px-5 py-3">Actions</th></tr></thead>
              <tbody className="divide-y divide-line">
                {repositories.map((repo) => (
                  <tr key={repo.id}>
                    <td className="px-5 py-4"><a href={repo.githubUrl} target="_blank" rel="noreferrer" className="font-medium hover:underline">{repo.name}<ArrowUpRight className="ml-1 inline text-slate-400" size={13} /></a><div className="mt-1 max-w-[260px] truncate text-xs text-muted">{repo.githubUrl}</div></td>
                    <td className="px-5 py-4"><span className="inline-flex items-center gap-1.5 text-muted"><GitBranch size={14} />{repo.branch}</span></td>
                    <td className="px-5 py-4 text-muted">N/A</td>
                    <td className="px-5 py-4"><StatusBadge status={repo.status} /><div className="mt-2"><IndexingActivity status={repo.status} currentStage={repo.currentStage} filesProcessed={repo.filesProcessed} filesSkipped={repo.filesSkipped} totalFiles={repo.totalFiles} currentFilePath={repo.currentFilePath} chunksCreated={repo.chunksCreated} errorMessage={repo.errorMessage} /></div></td>
                    <td className="px-5 py-4 text-muted">{repo.filesProcessed}{repo.totalFiles ? ` / ${repo.totalFiles}` : ""} · {repo.chunksCreated}</td>
                    <td className="px-5 py-4"><div className="space-y-2">{repo.status === "completed" ? <Link to={`/ask?repository=${repo.id}`} className="font-medium text-slate-700 hover:text-slate-950">Ask about code <ArrowUpRight className="ml-1 inline" size={14} /></Link> : <span className="text-xs text-muted">Ask becomes available after indexing</span>}<RepositoryActions repository={repo} /></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

import { ArrowRight, CircleCheck, CircleX, GitBranch, Plus, Search } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState, PageHeader, StatusBadge } from "../components/common";
import RepositoryActions from "../components/RepositoryActions";
import { useRepositories } from "../context/RepositoryContext";

export default function Dashboard() {
  const { repositories } = useRepositories();
  const completed = repositories.filter((repo) => repo.status === "completed").length;
  const failed = repositories.filter((repo) => repo.status === "failed").length;
  const cards = [
    { label: "Repositories saved here", value: repositories.length, icon: GitBranch },
    { label: "Completed indexing", value: completed, icon: CircleCheck },
    { label: "Failed indexing", value: failed, icon: CircleX },
  ];

  return (
    <>
      <PageHeader title="Dashboard" description="A quick view of the repositories you have connected in this browser." />
      <div className="mb-7 rounded-md border border-blue-200 bg-blue-50/70 px-4 py-3 text-sm text-blue-900">
        The API does not provide a repository-list endpoint. These counts reflect repositories saved in this browser only.
      </div>
      <section className="grid gap-4 sm:grid-cols-3">
        {cards.map(({ label, value, icon: Icon }) => (
          <div key={label} className="rounded-lg border border-line bg-white p-5 shadow-panel">
            <div className="flex items-center justify-between text-sm text-muted"><span>{label}</span><Icon size={17} /></div>
            <div className="mt-4 text-3xl font-semibold tracking-tight">{value}</div>
          </div>
        ))}
      </section>

      <section className="mt-8 grid gap-6 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="rounded-lg border border-line bg-white shadow-panel">
          <div className="flex items-center justify-between border-b border-line px-5 py-4">
            <div><h2 className="text-sm font-semibold">Recent repositories</h2><p className="mt-1 text-xs text-muted">Saved from this browser</p></div>
            <Link className="inline-flex items-center gap-1 text-sm font-medium text-slate-700 hover:text-slate-950" to="/repositories">View all <ArrowRight size={15} /></Link>
          </div>
          {repositories.length === 0 ? (
            <div className="p-5"><EmptyState title="No repositories yet" description="Add a public GitHub repository to start indexing its Python code." action={<Link to="/repositories" className="btn-primary"><Plus size={16} /> Add repository</Link>} /></div>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs font-medium uppercase tracking-wide text-slate-500"><tr><th className="px-5 py-3">Repository</th><th className="px-5 py-3">Branch</th><th className="px-5 py-3">Status</th><th className="px-5 py-3"></th></tr></thead>
                <tbody className="divide-y divide-line">
                  {repositories.slice(0, 5).map((repo) => (
                    <tr key={repo.id}>
                      <td className="px-5 py-3.5"><div className="font-medium">{repo.name}</div><div className="mt-0.5 max-w-[320px] truncate text-xs text-muted">{repo.githubUrl}</div></td>
                      <td className="px-5 py-3.5 text-muted">{repo.branch}</td>
                      <td className="px-5 py-3.5"><StatusBadge status={repo.status} /></td>
                      <td className="px-5 py-3.5"><div className="flex flex-wrap items-center justify-end gap-3">{repo.status === "completed" && <Link to={`/ask?repository=${repo.id}`} className="text-sm font-medium text-slate-700 hover:text-slate-950">Ask <ArrowRight className="ml-1 inline" size={14} /></Link>}<RepositoryActions repository={repo} compact /></div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="space-y-3">
          <h2 className="px-1 text-sm font-semibold">Quick actions</h2>
          <Link to="/repositories" className="group flex items-center gap-3 rounded-lg border border-line bg-white p-4 shadow-panel hover:border-slate-300">
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-slate-100 text-slate-700"><Plus size={18} /></span>
            <span className="flex-1"><span className="block text-sm font-medium">Add a repository</span><span className="mt-0.5 block text-xs text-muted">Connect a public GitHub project</span></span><ArrowRight size={16} className="text-slate-400 group-hover:text-ink" />
          </Link>
          <Link to="/ask" className="group flex items-center gap-3 rounded-lg border border-line bg-white p-4 shadow-panel hover:border-slate-300">
            <span className="flex h-9 w-9 items-center justify-center rounded-md bg-slate-100 text-slate-700"><Search size={18} /></span>
            <span className="flex-1"><span className="block text-sm font-medium">Ask about code</span><span className="mt-0.5 block text-xs text-muted">Query a completed index</span></span><ArrowRight size={16} className="text-slate-400 group-hover:text-ink" />
          </Link>
        </div>
      </section>
    </>
  );
}

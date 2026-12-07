import type { ReactNode } from "react";
import type { JobStatus } from "../types/api";

const statusStyle: Record<JobStatus, string> = {
  pending: "bg-amber-50 text-amber-800 ring-amber-200",
  processing: "bg-blue-50 text-blue-800 ring-blue-200",
  pausing: "bg-amber-50 text-amber-800 ring-amber-200",
  paused: "bg-slate-100 text-slate-700 ring-slate-300",
  completed: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  failed: "bg-rose-50 text-rose-800 ring-rose-200",
  cancelled: "bg-slate-100 text-slate-600 ring-slate-300",
  skipped: "bg-slate-100 text-slate-600 ring-slate-300",
};

export function StatusBadge({ status }: { status: JobStatus }) {
  const label = status === "processing" ? "Running" : status === "pausing" ? "Pausing…" : status[0].toUpperCase() + status.slice(1);
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${statusStyle[status]}`}>{label}</span>;
}

export function PageHeader({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        <p className="mt-1.5 max-w-2xl text-sm text-muted">{description}</p>
      </div>
      {action}
    </div>
  );
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-white px-6 py-12 text-center">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-muted">{description}</p>
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return <div role="alert" className="rounded-md border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">{message}</div>;
}

export function formatMetric(value: number | null | undefined, suffix = "") {
  return value === null || value === undefined || !Number.isFinite(value) ? "N/A" : `${Number.isInteger(value) ? value : value.toFixed(1)}${suffix}`;
}

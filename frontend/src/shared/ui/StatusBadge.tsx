import type { BackendStatus } from "@/shared/hooks/useBackendStatus";

const STYLES: Record<BackendStatus, string> = {
  checking: "bg-slate-700 text-slate-300",
  connected: "bg-emerald-900 text-emerald-300",
  unreachable: "bg-red-900 text-red-300",
};

const LABELS: Record<BackendStatus, string> = {
  checking: "Checking backend…",
  connected: "Backend connected",
  unreachable: "Backend unreachable",
};

export function StatusBadge({ status }: { status: BackendStatus }) {
  return (
    <span
      data-testid="backend-status-badge"
      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${STYLES[status]}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          status === "connected"
            ? "bg-emerald-400"
            : status === "unreachable"
              ? "bg-red-400"
              : "bg-slate-400"
        }`}
      />
      {LABELS[status]}
    </span>
  );
}

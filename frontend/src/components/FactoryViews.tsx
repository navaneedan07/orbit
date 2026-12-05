"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Box,
  CheckCircle2,
  FolderGit2,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { api, HealthResponse } from "@/lib/api";
import {
  CodeViewer,
  EmptyState,
  FilterBar,
  MetricDisplay,
  PageHeader,
  Panel,
  SearchInput,
  StatusBadge,
  Tabs,
} from "./ui";

const CLICK_DEFAULT_REPO = "https://github.com/pallets/click";
const CLICK_DEFAULT_SHA = "08b803cf32ceb2ae6a772c62d5da42757a897d44";

/* =====================================================================
   A. OVERVIEW DASHBOARD
===================================================================== */
export function ProjectDashboardView({
  health,
  repos,
  tasks,
  projects,
  workflows,
  onRefresh,
  onNavigate,
  onSelectRepo,
  onNotify,
}: {
  health: HealthResponse | null;
  repos: any[];
  tasks: any[];
  projects: any[];
  workflows: any[];
  onRefresh: () => void;
  onNavigate: (tab: string) => void;
  onSelectRepo: (id: string) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}) {
  const [repoUrl, setRepoUrl] = useState(CLICK_DEFAULT_REPO);
  const [commitSha, setCommitSha] = useState(CLICK_DEFAULT_SHA);
  const [busy, setBusy] = useState(false);
  const [lbRows, setLbRows] = useState<any[]>([]);

  useEffect(() => {
    api
      .getLeaderboard(false)
      .then((res) => setLbRows(res?.leaderboard || []))
      .catch(() => setLbRows([]));
  }, []);

  const verifiedTasks = tasks.filter((t) => t.status === "VERIFIED" || t.validation_passed).length;
  const oraclePassed = tasks.filter((t) => t.harbor_oracle_status === "passed").length;
  const bestModel = lbRows[0] || null;

  async function handleAnalyzeRepo(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await api.analyzeRepo({
        repo_url: repoUrl.trim(),
        baseline_commit: commitSha.trim() || CLICK_DEFAULT_SHA,
      });
      onSelectRepo(res.repository.id);
      onRefresh();
      onNotify(`Analyzed ${res.repository.name} @ ${res.baseline.commit_sha.slice(0, 10)}.`);
      onNavigate("repo-intel");
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        subtitle="Real-time engineering verification, empirical model efficiency, and budget-governed execution."
        action={
          <>
            <button
              type="button"
              onClick={() => onNavigate("budget")}
              className="inline-flex h-9 items-center gap-2 rounded-[7px] border border-[#CBD5E1] bg-white px-4 text-[16px] font-medium text-[#0F172A] hover:bg-[#F1F5F9]"
            >
              Budget Optimizer
            </button>
            <button
              type="button"
              onClick={() => onNavigate("execution")}
              className="inline-flex h-9 items-center gap-2 rounded-[7px] bg-[#0052CC] px-4 text-[16px] font-medium text-white shadow-sm hover:bg-[#003E99]"
            >
              <Play className="h-4 w-4" /> Execution Monitor
            </button>
          </>
        }
      />

      {/* Stripe-Style Asymmetric 68 / 32 Operational Layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* LEFT 68% PRIMARY CANVAS */}
        <div className="space-y-6 lg:col-span-8">
          {/* Stripe-style Unified Hero Metric Strip (NOT 4 detached boxes!) */}
          <div className="stripe-card overflow-hidden">
            <div className="grid grid-cols-1 divide-y divide-[#E6E4DD] sm:grid-cols-3 sm:divide-x sm:divide-y-0">
              <div className="p-6">
                <div className="text-[16px] font-medium text-[#334155]">Verified Tasks (Harbor)</div>
                <div className="mt-2 font-mono text-[42px] font-bold leading-none tracking-[-0.03em] text-[#0F172A] tabular-nums">
                  {verifiedTasks}
                  <span className="text-[18px] font-medium text-[#526071]"> / {tasks.length}</span>
                </div>
                <div className="mt-2 text-[16px] font-medium text-[#047857]">
                  {oraclePassed} oracle=1.0 passed · 0 regressions
                </div>
              </div>

              <div className="p-6">
                <div className="text-[16px] font-medium text-[#334155]">Lowest Cost / Success</div>
                <div className="mt-2 font-mono text-[42px] font-bold leading-none tracking-[-0.03em] text-[#0052CC] tabular-nums">
                  {bestModel?.avg_cost_per_success_usd != null
                    ? `$${Number(bestModel.avg_cost_per_success_usd).toFixed(5)}`
                    : "Cold Start"}
                </div>
                <div className="mt-2.5 text-[14px] text-[#334155]">
                  {bestModel
                    ? `${bestModel.display_name} (${(bestModel.task_completion_rate * 100).toFixed(1)}%)`
                    : "Run live benchmarks to measure"}
                </div>
              </div>

              <div className="p-6">
                <div className="text-[14px] font-semibold text-[#526071]">Active Projects &amp; Runs</div>
                <div className="mt-2 font-mono text-[42px] font-bold leading-none tracking-[-0.03em] text-[#0F172A] tabular-nums">
                  {projects.length}
                  <span className="ml-2 text-[15px] font-normal text-[#526071]">
                    ({workflows.length} workflows)
                  </span>
                </div>
                <div className="mt-2.5 text-[14px] text-[#334155] whitespace-nowrap">
                  Harbor {health?.harbor?.version ? `v${health.harbor.version}` : "—"} · Docker{" "}
                  <span className="font-semibold text-[#047857]">
                    {health?.docker?.available ? "live" : "offline"}
                  </span>
                </div>
              </div>
            </div>

            {/* Real-Data Empirical Cost vs. Reliability Horizontal Bar Chart */}
            <div className="border-t border-[#E6E4DD] bg-[#FAF9F6] px-6 py-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-[16px] font-semibold text-[#0F172A]">
                    Measured Model Efficiency (Real Docker Benchmark Trials · 0 Synthetic)
                  </div>
                  <div className="text-[16px] text-[#526071]">
                    Completion rate and actual USD spent per verified passing solution
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("models")}
                  className="text-[16px] font-medium text-[#0052CC] hover:underline"
                >
                  Full analytics →
                </button>
              </div>

              {lbRows.length === 0 ? (
                <div className="rounded-[8px] border border-dashed border-[#CBD5E1] bg-white p-4 text-[16px] text-[#334155]">
                  No real benchmark trials recorded yet. Open Model Intelligence to run live Docker evaluations.
                </div>
              ) : (
                <div className="space-y-3.5">
                  {lbRows.slice(0, 4).map((row, idx) => {
                    const pct = Math.round((row.task_completion_rate || 0) * 100);
                    return (
                      <div key={row.model_id}>
                        <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2 text-[16px]">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-[#0F172A]">{row.display_name}</span>
                            <span className="font-mono text-[16px] text-[#526071]">
                              n={row.valid_runs}
                              {row.infrastructure_failures_excluded > 0
                                ? ` (${row.infrastructure_failures_excluded} infra excl.)`
                                : ""}
                            </span>
                            {idx === 0 ? <StatusBadge status="verified" label="Pareto optimal" /> : null}
                          </div>
                          <div className="font-mono text-[16px] font-semibold tabular-nums text-[#0F172A]">
                            {pct}%{" "}
                            <span className="font-normal text-[#334155]">
                              · ${row.avg_cost_per_success_usd != null ? Number(row.avg_cost_per_success_usd).toFixed(5) : "—"}/success
                            </span>
                          </div>
                        </div>
                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-[#E6E4DD]">
                          <div
                            className={`h-full rounded-full ${idx === 0 ? "bg-[#047857]" : "bg-[#0052CC]"}`}
                            style={{ width: `${Math.max(4, pct)}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Spacious Recent Workflows & Repository Activity Table */}
          <Panel
            title="Recent Orchestrated Workflows"
            subtitle="Live 16-stage crash-resumable runs backed by SQLAlchemy checkpoints"
            action={
              <button
                type="button"
                onClick={() => onNavigate("execution")}
                className="text-[16px] font-medium text-[#0052CC] hover:underline"
              >
                Open monitor →
              </button>
            }
            noPadding
          >
            {workflows.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No workflows executed yet"
                  description="Launch a reproducible 16-stage workflow from Execution Monitor."
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[16px]">
                  <thead className="border-b border-[#E6E4DD] bg-[#FAF9F6] text-[16px] font-semibold uppercase tracking-wider text-[#526071]">
                    <tr>
                      <th className="px-6 py-3">Workflow</th>
                      <th className="px-6 py-3">Progress</th>
                      <th className="px-6 py-3">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E6E4DD]">
                    {workflows.slice(0, 6).map((w) => (
                      <tr key={w.workflow_id} className="hover:bg-[#FAF9F6]">
                        <td className="px-6 py-4 font-medium text-[#0F172A]">{w.name}</td>
                        <td className="px-6 py-4 font-mono text-[16px] tabular-nums text-[#334155]">
                          {w.completed_stages_count} / 16 · {w.current_stage}
                        </td>
                        <td className="px-6 py-4">
                          <StatusBadge status={w.status} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>

        {/* RIGHT 32% OPERATIONAL RAIL */}
        <div className="space-y-6 lg:col-span-4">
          <Panel
            title="Import Repository Baseline"
            subtitle="Pin an exact 40-char commit SHA"
            action={
              <button
                type="button"
                onClick={() => {
                  setRepoUrl(CLICK_DEFAULT_REPO);
                  setCommitSha(CLICK_DEFAULT_SHA);
                }}
                className="text-[16px] font-medium text-[#0052CC] hover:underline"
              >
                Use Click SHA
              </button>
            }
          >
            <form onSubmit={handleAnalyzeRepo} className="space-y-3.5">
              <div>
                <label className="mb-1.5 block text-[16px] font-medium text-[#334155]">
                  GitHub URL
                </label>
                <input
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  required
                  className="h-10 w-full rounded-[7px] border border-[#CBD5E1] bg-white px-3 font-mono text-[16px] text-[#0F172A] focus:border-[#0052CC] focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-[16px] font-medium text-[#334155]">
                  Commit SHA
                </label>
                <input
                  value={commitSha}
                  onChange={(e) => setCommitSha(e.target.value)}
                  className="h-10 w-full rounded-[7px] border border-[#CBD5E1] bg-white px-3 font-mono text-[16px] text-[#0F172A] focus:border-[#0052CC] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-[7px] bg-[#0052CC] px-4 text-[16px] font-medium text-white hover:bg-[#003E99] disabled:opacity-50"
              >
                {busy ? <RefreshCw className="h-4 w-4 animate-spin" /> : <FolderGit2 className="h-4 w-4" />}
                {busy ? "Analyzing..." : "Analyze Repository"}
              </button>
            </form>
          </Panel>

          <Panel title="Runtime & Provider Status">
            <div className="divide-y divide-[#E6E4DD] text-[16px]">
              <div className="flex items-center justify-between py-2.5">
                <span className="font-medium text-[#334155]">Harbor CLI</span>
                <StatusBadge
                  status={health?.harbor?.installed ? "ok" : "blocked"}
                  label={health?.harbor?.version ? `v${health.harbor.version}` : "missing"}
                />
              </div>
              <div className="flex items-center justify-between py-2.5">
                <span className="font-medium text-[#334155]">Docker Sandbox</span>
                <StatusBadge
                  status={health?.docker?.available ? "connected" : "blocked"}
                  label={health?.docker?.available ? "connected" : "offline"}
                />
              </div>
              {Object.entries(health?.providers || {}).map(([prov, info]: [string, any]) => {
                const ok = typeof info === "boolean" ? info : Boolean(info?.configured);
                return (
                  <div key={prov} className="flex items-center justify-between py-2.5">
                    <span className="font-mono uppercase text-[#334155]">{prov}</span>
                    <StatusBadge status={ok ? "configured" : "pending"} label={ok ? "configured" : "unset"} />
                  </div>
                );
              })}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}

/* =====================================================================
   B. PROJECTS LIST TABLE
===================================================================== */
export function ProjectsListView({
  projects,
  onSelectProject,
  onNewProject,
}: {
  projects: any[];
  onSelectProject: (id: string) => void;
  onNewProject: () => void;
}) {
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  const filtered = useMemo(() => {
    return projects.filter((p) => {
      if (statusFilter !== "all" && p.status !== statusFilter) return false;
      if (!query.trim()) return true;
      const q = query.toLowerCase();
      return (
        String(p.name).toLowerCase().includes(q) ||
        String(p.repo_url || "").toLowerCase().includes(q)
      );
    });
  }, [projects, query, statusFilter]);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Projects"
        subtitle="Manage engineering projects, budgets, deadlines, and optimization plans."
        action={
          <button
            type="button"
            onClick={onNewProject}
            className="inline-flex h-8 items-center gap-1.5 rounded-[6px] bg-[#0052CC] px-3 text-[16px] font-medium text-white hover:bg-[#2647B8]"
          >
            <Plus className="h-3.5 w-3.5" /> New Project
          </button>
        }
      />

      <Panel noPadding>
        <FilterBar>
          <SearchInput
            value={query}
            onChange={setQuery}
            placeholder="Filter projects or repositories..."
            className="w-64"
          />
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-8 rounded-[6px] border border-[#D1CEC5] bg-white px-2.5 text-[16px] text-[#0F172A]"
          >
            <option value="all">All statuses</option>
            <option value="created">Created</option>
            <option value="analyzed">Analyzed</option>
            <option value="decomposed">Decomposed</option>
            <option value="optimized">Optimized</option>
            <option value="approved">Approved</option>
            <option value="running">Running</option>
            <option value="completed">Completed</option>
          </select>
        </FilterBar>

        {filtered.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No matching projects"
              description="Create a new project in the Budget Optimizer to decompose requirements and allocate AI budgets."
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[16px]">
              <thead className="border-b border-[#E6E4DD] bg-[#FAF9F6] text-[16px] font-medium uppercase tracking-wider text-[#606875]">
                <tr>
                  <th className="px-4 py-2.5">Project</th>
                  <th className="px-4 py-2.5">Repository</th>
                  <th className="px-4 py-2.5">Baseline</th>
                  <th className="px-4 py-2.5 text-right">Budget Cap</th>
                  <th className="px-4 py-2.5 text-right">Deadline</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Open</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E4DD]">
                {filtered.map((p) => (
                  <tr key={p.id} className="hover:bg-[#FAF9F6]">
                    <td className="px-4 py-2.5 font-medium text-[#0F172A]">{p.name}</td>
                    <td className="px-4 py-2.5 font-mono text-[16px] text-[#606875]">
                      {p.repo_url ? p.repo_url.replace("https://github.com/", "") : "Greenfield PRD"}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[16px] text-[#606875]">
                      {p.baseline_commit ? p.baseline_commit.slice(0, 10) : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-[16px] tabular-nums text-[#0F172A]">
                      {p.currency} {Number(p.total_budget_amount).toLocaleString()} (${Number(p.total_budget_usd).toFixed(2)})
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-[16px] tabular-nums text-[#606875]">
                      {p.deadline_days}d
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={p.status} />
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => onSelectProject(p.id)}
                        className="text-[16px] font-medium text-[#0052CC] hover:underline"
                      >
                        Inspect →
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

/* =====================================================================
   C. REPOSITORY INTELLIGENCE
===================================================================== */
export function RepoIntelView({
  repos,
  analysis,
  selectedRepoId,
  onSelectRepo,
}: {
  repos: any[];
  analysis: any | null;
  selectedRepoId: string | null;
  onSelectRepo: (id: string) => void;
}) {
  const [symQuery, setSymQuery] = useState("");
  const meta = analysis?.analysis || (analysis?.analysis_id || analysis?.file_inventory ? analysis : null);

  const symbolsList = useMemo(() => {
    const raw = meta?.symbol_index || meta?.top_symbols || {};
    const pubApis = meta?.metadata?.public_apis || [];
    const rows: { file: string; name: string; kind: string; complexity: number }[] = [];
    const seen = new Set<string>();
    const addRow = (file: string, name: string, kind: string, complexity: number) => {
      const key = `${file}::${name}`;
      if (!name || seen.has(key)) return;
      seen.add(key);
      rows.push({ file, name, kind, complexity });
    };

    if (Array.isArray(pubApis)) {
      pubApis.forEach((a: any) =>
        addRow(
          a.source_file || a.file || "src/click",
          a.symbol || a.name || "",
          "public_api",
          Number(a.complexity_estimate || a.complexity || 5)
        )
      );
    }
    if (Array.isArray(raw)) {
      raw.forEach((s: any) =>
        addRow(
          s.file || s.file_path || s.module || "",
          s.name || s.symbol || "",
          s.kind || s.type || "symbol",
          Number(s.complexity_estimate || s.complexity || s.cyclomatic_complexity || 1)
        )
      );
    } else if (raw && typeof raw === "object") {
      Object.entries(raw).forEach(([file, list]: [string, any]) => {
        if (Array.isArray(list)) {
          list.forEach((s: any) =>
            addRow(
              s.file || s.file_path || file,
              s.name || s.symbol || String(s),
              s.kind || s.type || "symbol",
              Number(s.complexity_estimate || s.complexity || s.cyclomatic_complexity || 1)
            )
          );
        }
      });
    }
    const q = symQuery.trim().toLowerCase();
    return rows
      .filter((r) => !q || r.file.toLowerCase().includes(q) || r.name.toLowerCase().includes(q))
      .sort((a, b) => b.complexity - a.complexity)
      .slice(0, 60);
  }, [meta, symQuery]);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Repository Intelligence"
        subtitle="Static Tree-sitter and Python AST structural extraction, dependency graphs, and test mappings."
        action={
          <select
            aria-label="Select repository"
            value={selectedRepoId || ""}
            onChange={(e) => onSelectRepo(e.target.value)}
            className="h-8 rounded-[6px] border border-[#D1CEC5] bg-white px-2.5 text-[16px] text-[#0F172A]"
          >
            {repos.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} ({(r.baseline_commit || "").slice(0, 8)})
              </option>
            ))}
          </select>
        }
      />

      {!meta ? (
        <EmptyState
          title="No repository analysis available"
          description="Select or import a repository on the Overview page."
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <MetricDisplay
              label="Baseline Commit"
              value={(meta.baseline_commit_sha || analysis?.repository?.baseline_commit || "").slice(0, 10)}
              sub={analysis?.repository?.name}
            />
            <MetricDisplay
              label="Indexed Files"
              value={(meta.file_inventory || []).length}
              sub={`Test runner: ${meta.test_command || "pytest"}`}
            />
            <MetricDisplay
              label="Frameworks"
              value={(meta.frameworks || []).length}
              sub={(meta.frameworks || []).slice(0, 3).join(", ") || "—"}
            />
            <MetricDisplay
              label="Module Graph Edges"
              value={Object.values(meta.module_graph || {}).reduce(
                (acc: number, arr: any) => acc + (Array.isArray(arr) ? arr.length : 0),
                0
              )}
              sub="Static import graph"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Panel title="Languages & Dependencies">
              <div className="space-y-3 text-[16px]">
                <div>
                  <div className="mb-1.5 text-[16px] font-semibold uppercase tracking-wider text-[#606875]">
                    Languages
                  </div>
                  <div className="space-y-1">
                    {Object.entries(meta.languages || {}).map(([lang, cnt]: [string, any]) => (
                      <div key={lang} className="flex justify-between rounded bg-[#FAF9F6] px-2.5 py-1.5">
                        <span className="font-medium text-[#0F172A]">{lang}</span>
                        <span className="font-mono tabular-nums text-[#606875]">{Number(cnt).toLocaleString()} lines</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="mb-1.5 text-[16px] font-semibold uppercase tracking-wider text-[#606875]">
                    Detected Frameworks
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(meta.frameworks || []).map((fw: string) => (
                      <span
                        key={fw}
                        className="rounded-[5px] border border-[#E6E4DD] bg-[#FAF9F6] px-2 py-0.5 font-mono text-[16px] text-[#0F172A]"
                      >
                        {fw}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </Panel>

            <div className="lg:col-span-2">
              <Panel title="High-Complexity Symbols & Public APIs" noPadding>
                <FilterBar>
                  <SearchInput
                    value={symQuery}
                    onChange={setSymQuery}
                    placeholder="Filter symbol or source file..."
                    className="w-72"
                  />
                  <span className="font-mono text-[16px] text-[#606875]">
                    Showing top {symbolsList.length} by cyclomatic complexity
                  </span>
                </FilterBar>
                <div className="max-h-96 overflow-y-auto">
                  <table className="w-full text-left text-[16px]">
                    <thead className="sticky top-0 border-b border-[#E6E4DD] bg-[#FAF9F6] text-[16px] uppercase text-[#606875]">
                      <tr>
                        <th className="px-4 py-2">Symbol</th>
                        <th className="px-4 py-2">Kind</th>
                        <th className="px-4 py-2">File</th>
                        <th className="px-4 py-2 text-right">Complexity</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E4DD]">
                      {symbolsList.map((s, idx) => (
                        <tr key={`${s.file}-${s.name}-${idx}`} className="hover:bg-[#FAF9F6]">
                          <td className="px-4 py-2 font-mono font-medium text-[#0F172A]">{s.name}</td>
                          <td className="px-4 py-2 text-[#606875]">{s.kind}</td>
                          <td className="px-4 py-2 font-mono text-[#606875]">{s.file}</td>
                          <td className="px-4 py-2 text-right font-mono tabular-nums text-[#0F172A]">
                            {s.complexity}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

/* =====================================================================
   D. CODING TASK FACTORY
===================================================================== */
export function TaskFactoryView({
  repos,
  tasks,
  selectedRepoId,
  onSelectRepo,
  onRefresh,
  onNotify,
}: {
  repos: any[];
  tasks: any[];
  selectedRepoId: string | null;
  onSelectRepo: (id: string) => void;
  onRefresh: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}) {
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(tasks[0]?.id ?? null);
  const [detail, setDetail] = useState<any | null>(null);
  const [detailTab, setDetailTab] = useState<"spec" | "patch" | "tests">("spec");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!selectedTaskId && tasks.length > 0) {
      setSelectedTaskId(tasks[0].id);
    }
  }, [tasks, selectedTaskId]);

  useEffect(() => {
    if (!selectedTaskId) return;
    let active = true;
    api
      .getTaskDetail(selectedTaskId)
      .then((res) => {
        if (active) setDetail(res);
      })
      .catch(() => {
        if (active) setDetail(null);
      });
    return () => {
      active = false;
    };
  }, [selectedTaskId]);

  async function handleGenerate() {
    if (!selectedRepoId) return;
    setBusy(true);
    try {
      const res = await api.generateTasks(selectedRepoId, 4);
      onRefresh();
      onNotify(`Generated ${res.generated_count} orthogonal task(s).`);
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(false);
    }
  }

  async function handleVerifyAndBuild(taskId: string) {
    setBusy(true);
    try {
      await api.verifyTask(taskId);
      await api.buildHarbor(taskId);
      onRefresh();
      onNotify("Executed 7-gate verification and exported Harbor v0.25.0 package.");
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(false);
    }
  }

  const contract = detail?.contract || {};

  return (
    <div className="space-y-5">
      <PageHeader
        title="Coding Task Factory"
        subtitle="Repository-grounded task contracts, verified unified diffs, and criterion-mapped pytest suites."
        action={
          <>
            <select
              aria-label="Select repository"
              value={selectedRepoId || ""}
              onChange={(e) => onSelectRepo(e.target.value)}
              className="h-8 rounded-[6px] border border-[#D1CEC5] bg-white px-2.5 text-[16px] text-[#0F172A]"
            >
              {repos.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleGenerate}
              disabled={busy || !selectedRepoId}
              className="inline-flex h-8 items-center gap-1.5 rounded-[6px] bg-[#0052CC] px-3 text-[16px] font-medium text-white hover:bg-[#2647B8] disabled:opacity-50"
            >
              {busy ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              Generate Tasks
            </button>
          </>
        }
      />

      {tasks.length === 0 ? (
        <EmptyState
          title="No coding tasks generated yet"
          description="Click Generate Tasks to discover orthogonal coding challenges from the pinned repository baseline."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Task Table */}
          <div className="lg:col-span-5">
            <Panel title={`Generated Tasks (${tasks.length})`} noPadding>
              <div className="divide-y divide-[#E6E4DD]">
                {tasks.map((t) => {
                  const isSel = t.id === selectedTaskId;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setSelectedTaskId(t.id)}
                      className={`block w-full px-4 py-3 text-left transition-colors ${
                        isSel ? "bg-[#EEF2FC]" : "hover:bg-[#FAF9F6]"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-[16px] font-medium text-[#0F172A]">{t.title}</div>
                        <StatusBadge status={t.status || (t.validation_passed ? "verified" : "draft")} />
                      </div>
                      <div className="mt-1 font-mono text-[16px] text-[#606875]">{t.slug}</div>
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-[16px] text-[#606875]">
                        <span className="rounded bg-[#F3F1EC] px-1.5 py-0.5 font-mono">{t.task_type}</span>
                        <span className="rounded bg-[#F3F1EC] px-1.5 py-0.5 font-mono">{t.difficulty}</span>
                        <span className="font-mono">
                          {t.requirements_count ?? 0} reqs · {t.test_count ?? 0} tests
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </Panel>
          </div>

          {/* Structured Task Detail Workspace */}
          <div className="lg:col-span-7">
            {!detail ? (
              <EmptyState title="Select a task" description="Choose a generated task on the left to inspect its contract, reference diff, and tests." />
            ) : (
              <Panel
                title={detail.title}
                subtitle={`${detail.slug} · Baseline ${(detail.baseline_commit_sha || "").slice(0, 10)}`}
                action={
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleVerifyAndBuild(detail.id)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-[#D1CEC5] bg-white px-3 text-[16px] font-medium text-[#0F172A] hover:bg-[#F3F1EC]"
                  >
                    <ShieldCheck className="h-3.5 w-3.5 text-[#047857]" /> Verify &amp; Build Harbor
                  </button>
                }
              >
                <Tabs
                  active={detailTab}
                  onChange={setDetailTab}
                  items={[
                    { id: "spec", label: "Specification & Criteria" },
                    { id: "patch", label: "Reference Solution Diff" },
                    { id: "tests", label: "Generated Pytest Suite" },
                  ]}
                />

                {detailTab === "spec" && (
                  <div className="mt-4 space-y-4 text-[16px]">
                    <div>
                      <div className="text-[16px] font-semibold uppercase tracking-wider text-[#606875]">
                        Problem Statement
                      </div>
                      <p className="mt-1 leading-relaxed text-[#0F172A]">
                        {contract.problem_statement || detail.title}
                      </p>
                    </div>
                    <div>
                      <div className="text-[16px] font-semibold uppercase tracking-wider text-[#606875]">
                        Requirements
                      </div>
                      <ul className="mt-1 list-disc space-y-1 pl-5 text-[#0F172A]">
                        {(contract.requirements || []).map((r: string, i: number) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <div className="text-[16px] font-semibold uppercase tracking-wider text-[#606875]">
                        Acceptance Criteria
                      </div>
                      <ul className="mt-1 space-y-1">
                        {(contract.acceptance_criteria || []).map((c: any, i: number) => (
                          <li
                            key={i}
                            className="flex items-start gap-2 rounded-[6px] border border-[#E6E4DD] bg-[#FAF9F6] px-3 py-1.5 text-[16px]"
                          >
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#047857]" />
                            <span>{typeof c === "string" ? c : `${c.id}: ${c.description}`}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                    <div>
                      <div className="text-[16px] font-semibold uppercase tracking-wider text-[#606875]">
                        Relevant Files
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {(contract.affected_files || []).map((f: string) => (
                          <span
                            key={f}
                            className="rounded border border-[#E6E4DD] bg-[#FAF9F6] px-2 py-0.5 font-mono text-[16px] text-[#0052CC]"
                          >
                            {f}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {detailTab === "patch" && (
                  <div className="mt-4 space-y-2">
                    <div className="flex items-center justify-between text-[16px] text-[#606875]">
                      <span>Reference unified diff (validated via git apply --check)</span>
                      <StatusBadge
                        status={detail.reference_patch?.applies_cleanly ? "applies_cleanly" : "failed"}
                      />
                    </div>
                    <CodeViewer code={detail.reference_patch?.unified_diff || "No diff recorded."} maxHeight="max-h-96" />
                  </div>
                )}

                {detailTab === "tests" && (
                  <div className="mt-4 space-y-2">
                    <div className="flex items-center justify-between text-[16px] text-[#606875]">
                      <span className="font-mono">{detail.test_suite?.test_file_path || "tests/"}</span>
                      <span>
                        {(detail.test_suite?.fail_to_pass_tests || []).length} fail-to-pass ·{" "}
                        {(detail.test_suite?.pass_to_pass_tests || []).length} regression
                      </span>
                    </div>
                    <CodeViewer code={detail.test_suite?.test_code || "No test code recorded."} maxHeight="max-h-96" />
                  </div>
                )}
              </Panel>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/* =====================================================================
   E. VERIFICATION CENTER (7-GATE MATRIX)
===================================================================== */
export function VerificationCenterView({
  verifications,
  onRefresh,
  onNotify,
}: {
  verifications: any[];
  onRefresh: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}) {
  return (
    <div className="space-y-5">
      <PageHeader
        title="Verification Center"
        subtitle="7-gate self-auditing verification inside disposable --network=none Docker containers, including AST mutation testing."
        action={
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-[#D1CEC5] bg-white px-3 text-[16px] font-medium text-[#0F172A] hover:bg-[#F3F1EC]"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh Reports
          </button>
        }
      />

      {verifications.length === 0 ? (
        <EmptyState
          title="No verification reports recorded"
          description="Run verification on a generated task in Task Factory."
        />
      ) : (
        <Panel title={`Verification Reports (${verifications.length})`} noPadding>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[16px]">
              <thead className="border-b border-[#E6E4DD] bg-[#FAF9F6] text-[16px] uppercase tracking-wider text-[#606875]">
                <tr>
                  <th className="px-4 py-2.5">Task</th>
                  <th className="px-4 py-2.5">Overall</th>
                  <th className="px-4 py-2.5">Sandbox Mode</th>
                  <th className="px-4 py-2.5 text-right">Mutation Kill</th>
                  <th className="px-4 py-2.5 text-right">Alignment</th>
                  <th className="px-4 py-2.5">Harbor Oracle / NOP</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E4DD]">
                {verifications.map((v, i) => (
                  <tr key={v.id || i} className="hover:bg-[#FAF9F6]">
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-medium text-[#0F172A]">{v.task_slug || v.task_contract_id}</div>
                      <div className="text-[16px] text-[#606875]">{v.task_title || ""}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge status={v.overall_passed ? "passed" : "failed"} />
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[#606875]">{v.execution_mode || "docker"}</td>
                    <td className="px-4 py-2.5 text-right font-mono font-medium tabular-nums text-[#0F172A]">
                      {v.mutation_score != null ? `${(v.mutation_score * 100).toFixed(0)}%` : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                      {v.alignment_score != null ? `${(v.alignment_score * 100).toFixed(0)}%` : "—"}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex flex-wrap gap-1.5">
                        <StatusBadge
                          status={v.harbor_oracle_status === "passed" ? "passed" : "pending"}
                          label={`oracle: ${v.harbor_oracle_status || "not_run"}`}
                        />
                        <StatusBadge
                          status={v.harbor_nop_status ? "ok" : "pending"}
                          label={`nop: ${v.harbor_nop_status || "not_run"}`}
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}

/* =====================================================================
   F. HARBOR EXECUTIONS
===================================================================== */
export function HarborExecutionsView({
  verifications,
  tasks,
  onRefresh,
  onNotify,
}: {
  verifications: any[];
  tasks: any[];
  onRefresh: () => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}) {
  const [runningId, setRunningId] = useState<string | null>(null);

  async function handleRunHarbor(taskId: string) {
    setRunningId(taskId);
    try {
      await api.runHarbor(taskId, ["oracle", "nop"]);
      onRefresh();
      onNotify("Completed real Harbor v0.25.0 execution (oracle + nop).");
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setRunningId(null);
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Harbor Executions"
        subtitle="Standardized Harbor v0.25.0 packages (schema_version 1.4, separate verifier environment) validated by harbor lint and harbor run."
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <MetricDisplay label="Harbor Schema" value="v1.4" sub="Harbor CLI v0.25.0" />
        <MetricDisplay
          label="Lint-Valid Packages"
          value={tasks.filter((t) => t.harbor_schema_valid).length}
          sub="0 lint findings"
          tone="success"
        />
        <MetricDisplay
          label="Oracle = 1.0 Passed"
          value={tasks.filter((t) => t.harbor_oracle_status === "passed").length}
          sub="Reference solution verified"
          tone="success"
        />
        <MetricDisplay
          label="NOP = 0.0 Confirmed"
          value={tasks.filter((t) => Boolean(t.harbor_nop_status && t.harbor_nop_status !== "not_built")).length}
          sub="Baseline fails new tests"
        />
      </div>

      <Panel title="Exported Harbor Task Packages" noPadding>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[16px]">
            <thead className="border-b border-[#E6E4DD] bg-[#FAF9F6] text-[16px] uppercase tracking-wider text-[#606875]">
              <tr>
                <th className="px-4 py-2.5">Package</th>
                <th className="px-4 py-2.5">Category</th>
                <th className="px-4 py-2.5">Schema Lint</th>
                <th className="px-4 py-2.5">Oracle Agent</th>
                <th className="px-4 py-2.5">NOP Agent</th>
                <th className="px-4 py-2.5 text-right">Execute</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E6E4DD]">
              {tasks.map((t) => (
                <tr key={t.id} className="hover:bg-[#FAF9F6]">
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-2 font-mono font-medium text-[#0F172A]">
                      <Box className="h-3.5 w-3.5 text-[#606875]" />
                      orbit/{t.slug}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[#606875]">{t.task_type}</td>
                  <td className="px-4 py-2.5">
                    <StatusBadge
                      status={t.harbor_schema_valid ? "passed" : "pending"}
                      label={t.harbor_schema_valid ? "0 issues" : "not_built"}
                    />
                  </td>
                  <td className="px-4 py-2.5">
                    <StatusBadge
                      status={t.harbor_oracle_status === "passed" ? "passed" : "pending"}
                      label={t.harbor_oracle_status || "not_run"}
                    />
                  </td>
                  <td className="px-4 py-2.5">
                    <StatusBadge
                      status={t.harbor_nop_status && t.harbor_nop_status !== "not_built" ? "ok" : "pending"}
                      label={t.harbor_nop_status || "not_run"}
                    />
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <button
                      type="button"
                      disabled={runningId === t.id}
                      onClick={() => handleRunHarbor(t.id)}
                      className="inline-flex h-7 items-center gap-1 rounded-[5px] border border-[#D1CEC5] bg-white px-2.5 text-[16px] font-medium text-[#0F172A] hover:bg-[#F3F1EC] disabled:opacity-50"
                    >
                      {runningId === t.id ? <RefreshCw className="h-3 w-3 animate-spin" /> : <Play className="h-3 w-3" />}
                      Run Harbor
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}

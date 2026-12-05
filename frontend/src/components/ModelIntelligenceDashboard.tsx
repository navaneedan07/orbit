"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Award,
  CheckCircle2,
  Compass,
  Gauge,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Zap,
} from "lucide-react";
import { api } from "@/lib/api";
import { EmptyState, MetricTile, SectionHeader, StatusPill } from "./ui";

const CATEGORY_LABELS: Record<string, string> = {
  bug_fix: "Bug Fixes",
  feature_extension: "Feature Development",
  edge_case_handling: "Edge-Case Handling",
  api_compatibility: "API Compatibility",
};

function CostVsSuccessChart({ points }: { points: any[] }) {
  if (!points || points.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-[#E6E4DD] bg-[#FAF9F6] text-[16px] text-[#526071]">
        Insufficient benchmark data to plot cost vs. success rate.
      </div>
    );
  }

  const maxCost = Math.max(
    0.002,
    ...points.map((p) => Number(p.avg_cost_per_attempt_usd || 0))
  );
  const padL = 56;
  const padR = 32;
  const padT = 24;
  const padB = 40;
  const W = 580;
  const H = 250;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const plotted = points.map((pt) => {
    const xRatio = Math.min(1, Number(pt.avg_cost_per_attempt_usd || 0) / (maxCost * 1.15));
    const yRatio = Math.min(1, Math.max(0, Number(pt.task_completion_rate || 0)));
    return {
      ...pt,
      cx: padL + xRatio * plotW,
      cy: padT + (1 - yRatio) * plotH,
    };
  });

  const paretoPts = plotted
    .filter((p) => p.pareto_optimal)
    .sort((a, b) => a.cx - b.cx);

  return (
    <div className="w-full overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-64 w-full min-w-[460px]">
        {/* Soft plot background */}
        <rect x={padL} y={padT} width={plotW} height={plotH} rx={6} fill="#FAF9F6" />

        {[0, 0.25, 0.5, 0.75, 1.0].map((yVal) => {
          const y = padT + plotH * (1 - yVal);
          return (
            <g key={yVal}>
              <line
                x1={padL}
                y1={y}
                x2={W - padR}
                y2={y}
                stroke="#E6E4DD"
                strokeDasharray={yVal === 0 ? undefined : "4 4"}
              />
              <text
                x={padL - 10}
                y={y + 4}
                textAnchor="end"
                fill="#334155"
                fontSize="12"
                fontWeight="500"
                fontFamily="ui-monospace, SFMono-Regular, monospace"
              >
                {Math.round(yVal * 100)}%
              </text>
            </g>
          );
        })}

        <line x1={padL} y1={padT + plotH} x2={W - padR} y2={padT + plotH} stroke="#CBD5E1" strokeWidth={1.2} />
        <line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke="#CBD5E1" strokeWidth={1.2} />

        {/* Pareto frontier connector */}
        {paretoPts.length >= 2 && (
          <polyline
            fill="none"
            stroke="#047857"
            strokeWidth={2}
            strokeDasharray="5 4"
            strokeOpacity={0.75}
            points={paretoPts.map((p) => `${p.cx},${p.cy}`).join(" ")}
          />
        )}

        <text
          x={padL + plotW / 2}
          y={H - 8}
          textAnchor="middle"
          fill="#334155"
          fontSize="12"
          fontWeight="500"
        >
          Avg Cost per Attempt (USD) — Lower is Cheaper →
        </text>

        {plotted.map((pt, idx) => {
          const fill = pt.pareto_optimal ? "#047857" : "#0052CC";
          const labelAnchor = pt.cx > W - 180 ? "end" : "start";
          const labelDx = pt.cx > W - 180 ? -12 : 12;
          return (
            <g key={pt.model_id || idx}>
              {pt.pareto_optimal && (
                <circle cx={pt.cx} cy={pt.cy} r={13} fill="#047857" fillOpacity={0.14} />
              )}
              <circle
                cx={pt.cx}
                cy={pt.cy}
                r={pt.pareto_optimal ? 7.5 : 6}
                fill={fill}
                stroke="#FFFFFF"
                strokeWidth={2.2}
              />
              <text
                x={pt.cx + labelDx}
                y={pt.cy + 4 + (idx % 2 === 0 ? -6 : 12)}
                textAnchor={labelAnchor}
                fill="#0F172A"
                fontSize="12"
                fontWeight="600"
              >
                {pt.display_name} (${Number(pt.avg_cost_per_attempt_usd || 0).toFixed(4)})
              </text>
            </g>
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap items-center gap-5 px-2 text-[16px] font-medium text-[#334155]">
        <span className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full bg-[#047857]" />
          Pareto-optimal cost / quality frontier
        </span>
        <span className="flex items-center gap-2">
          <span className="inline-block h-3 w-3 rounded-full bg-[#0052CC]" />
          Dominated empirical point
        </span>
      </div>
    </div>
  );
}

export function ModelIntelligenceDashboard({
  models,
  tasks,
  onRefreshGlobal,
  onNotify,
}: {
  models: any[];
  tasks: any[];
  onRefreshGlobal: () => Promise<void>;
  onNotify: (msg: string, isErr?: boolean) => void;
}) {
  const verifiedTasks = tasks.filter((t) => t.status === "VERIFIED" || t.validation_passed);
  const configuredModels = models.filter((m) => m.credentials_configured);

  const [leaderboardData, setLeaderboardData] = useState<any | null>(null);
  const [analytics, setAnalytics] = useState<any | null>(null);
  const [runsData, setRunsData] = useState<any | null>(null);
  const [selectedRunDetail, setSelectedRunDetail] = useState<any | null>(null);
  const [discoveryResult, setDiscoveryResult] = useState<any | null>(null);

  // Benchmark runner state
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);
  const [selectedModelIds, setSelectedModelIds] = useState<string[]>([]);
  const [repeats, setRepeats] = useState(1);
  const [maxRetries, setMaxRetries] = useState(1);
  const [runningBench, setRunningBench] = useState(false);
  const [benchStatus, setBenchStatus] = useState<any | null>(null);

  // Recommender state
  const [recDesc, setRecDesc] = useState(
    "Add step-increment validation and clamping behavior to a CLI integer range parser with edge-case tests."
  );
  const [recCategory, setRecCategory] = useState("feature_extension");
  const [recDifficulty, setRecDifficulty] = useState<"easy" | "medium" | "hard">("medium");
  const [recBudget, setRecBudget] = useState("0.05");
  const [recLatency, setRecLatency] = useState("");
  const [recResult, setRecResult] = useState<any | null>(null);
  const [recBusy, setRecBusy] = useState(false);

  const loadIntelligence = useCallback(async () => {
    try {
      const [lb, an, runs, st] = await Promise.all([
        api.getLeaderboard(false),
        api.getModelAnalytics(false),
        api.listV1Benchmarks(false, 50, 0),
        api.getBenchmarkStatus(),
      ]);
      setLeaderboardData(lb);
      setAnalytics(an);
      setRunsData(runs);
      setBenchStatus(st);
    } catch (err: any) {
      onNotify(err.message || "Failed to load Model Intelligence data", true);
    }
  }, [onNotify]);

  useEffect(() => {
    loadIntelligence();
  }, [loadIntelligence]);

  useEffect(() => {
    if (selectedTaskIds.length === 0 && verifiedTasks.length > 0) {
      setSelectedTaskIds(verifiedTasks.slice(0, 2).map((t) => t.id));
    }
  }, [verifiedTasks, selectedTaskIds.length]);

  useEffect(() => {
    if (selectedModelIds.length === 0 && configuredModels.length > 0) {
      setSelectedModelIds(
        configuredModels
          .filter((m) =>
            ["gemini/gemini-2.5-flash", "groq/openai/gpt-oss-120b"].includes(m.model_id)
          )
          .map((m) => m.model_id)
          .concat(configuredModels.slice(0, 2).map((m) => m.model_id))
          .filter((v, i, a) => a.indexOf(v) === i)
          .slice(0, 2)
      );
    }
  }, [configuredModels, selectedModelIds.length]);

  async function handleRunBenchmarks(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedTaskIds.length || !selectedModelIds.length) {
      onNotify("Select at least one VERIFIED task and one configured model.", true);
      return;
    }
    setRunningBench(true);
    const poll = setInterval(() => {
      api.getBenchmarkStatus().then(setBenchStatus).catch(() => {});
    }, 1500);
    try {
      const res = await api.runV1Benchmarks({
        task_ids: selectedTaskIds,
        model_ids: selectedModelIds,
        repeats,
        max_retries: maxRetries,
        use_streaming: true,
      });
      onNotify(
        `Benchmark batch finished (${res.total_runs} runs): ${res.correct_count} correct, ${res.partially_correct_count} partial, ${res.failed_count} failed, ${res.infrastructure_failure_count} infra failures.`
      );
      await loadIntelligence();
      await onRefreshGlobal();
    } catch (err: any) {
      onNotify(err.message || "Benchmark execution failed", true);
    } finally {
      clearInterval(poll);
      api.getBenchmarkStatus().then(setBenchStatus).catch(() => {});
      setRunningBench(false);
    }
  }

  async function handleRecommend(e: React.FormEvent) {
    e.preventDefault();
    setRecBusy(true);
    try {
      const res = await api.recommendModel({
        task_description: recDesc,
        task_category: recCategory,
        task_difficulty: recDifficulty,
        max_budget_usd: recBudget ? Number(recBudget) : null,
        max_latency_ms: recLatency ? Number(recLatency) : null,
        include_synthetic: false,
      });
      setRecResult(res);
    } catch (err: any) {
      onNotify(err.message || "Model recommendation failed", true);
    } finally {
      setRecBusy(false);
    }
  }

  async function handleDiscover(provider: string) {
    try {
      const res = await api.discoverModels(provider);
      setDiscoveryResult(res);
      onNotify(
        res.error
          ? `Discovery (${provider}): ${res.error}`
          : `Discovered ${res.models.length} live model(s) from ${provider}.`,
        Boolean(res.error)
      );
    } catch (err: any) {
      onNotify(err.message || "Discovery error", true);
    }
  }

  async function inspectRun(id: string) {
    try {
      const detail = await api.getV1BenchmarkDetail(id);
      setSelectedRunDetail(detail);
    } catch (err: any) {
      onNotify(err.message || "Could not load benchmark run detail", true);
    }
  }

  const leaderboard = leaderboardData?.leaderboard || [];
  const runs = runsData?.items || [];

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Model Intelligence & Benchmarks"
        subtitle="Real multi-model benchmarking on VERIFIED Harbor tasks inside isolated Docker containers. Infrastructure failures are excluded from model error rates; all rankings use measured runs only."
        action={
          <button
            onClick={loadIntelligence}
            className="inline-flex items-center gap-1.5 rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A] hover:bg-[#F3F1EC]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Telemetry
          </button>
        }
      />

      {/* Top KPI Summary Row */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricTile
          label="Verified Real Runs"
          value={analytics?.valid_runs ?? 0}
          sub={`${analytics?.infrastructure_failures ?? 0} infra failure(s) excluded`}
        />
        <MetricTile
          label="Configured Live Models"
          value={`${configuredModels.length} / ${models.length}`}
          sub={`${verifiedTasks.length} VERIFIED Click tasks ready`}
        />
        <MetricTile
          label="Lowest Cost / Success"
          value={
            analytics?.lowest_cost_per_success?.display_name || "Insufficient data"
          }
          sub={
            analytics?.lowest_cost_per_success?.avg_cost_per_success_usd != null
              ? `$${analytics.lowest_cost_per_success.avg_cost_per_success_usd.toFixed(5)} per verified solve`
              : "Run benchmarks to measure"
          }
        />
        <MetricTile
          label="Highest Reliability"
          value={analytics?.highest_reliability?.display_name || "Insufficient data"}
          sub={
            analytics?.highest_reliability?.task_completion_rate != null
              ? `${Math.round(analytics.highest_reliability.task_completion_rate * 100)}% completion · ${analytics.fastest_model?.display_name ? `Fastest: ${analytics.fastest_model.display_name}` : ""}`
              : "Run benchmarks to measure"
          }
        />
      </div>

      {/* 1 & 2: Benchmark Runner + Available Models / Provider Status */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleRunBenchmarks}
          className="rounded-lg border border-[#E6E4DD] bg-white p-5 lg:col-span-5"
        >
          <div className="mb-3 flex items-center gap-2 text-[16px] font-semibold text-[#0F172A]">
            <Play className="h-4 w-4 text-[#0052CC]" />
            Benchmark Execution Controls
          </div>
          <p className="mb-3 text-[16px] text-[#334155]">
            Every selected model receives identical leak-free task prompts and is evaluated in disposable{" "}
            <code>--network=none</code> Docker containers.
          </p>

          <div className="space-y-3 text-[16px]">
            <div>
              <div className="mb-1 font-medium text-[#334155]">
                Verified Harbor Tasks ({selectedTaskIds.length} selected)
              </div>
              <div className="max-h-32 space-y-1 overflow-y-auto rounded border border-[#E6E4DD] bg-[#FAF9F6] p-2">
                {verifiedTasks.length === 0 ? (
                  <div className="text-[16px] text-[#526071]">
                    No VERIFIED tasks yet. Run the Task Factory first.
                  </div>
                ) : (
                  verifiedTasks.map((t) => (
                    <label key={t.id} className="flex cursor-pointer items-center gap-2 text-[16px]">
                      <input
                        type="checkbox"
                        checked={selectedTaskIds.includes(t.id)}
                        onChange={(e) =>
                          setSelectedTaskIds((prev) =>
                            e.target.checked ? [...prev, t.id] : prev.filter((x) => x !== t.id)
                          )
                        }
                      />
                      <span className="truncate font-mono text-[#0F172A]">{t.slug}</span>
                      <span className="ml-auto text-[#526071]">{t.difficulty}</span>
                    </label>
                  ))
                )}
              </div>
            </div>

            <div>
              <div className="mb-1 font-medium text-[#334155]">
                Configured Models ({selectedModelIds.length} selected)
              </div>
              <div className="max-h-32 space-y-1 overflow-y-auto rounded border border-[#E6E4DD] bg-[#FAF9F6] p-2">
                {configuredModels.length === 0 ? (
                  <div className="text-[16px] text-amber-400">
                    No provider keys configured in .env. Add GEMINI_API_KEY, GROQ_API_KEY, OPENAI_API_KEY, or ANTHROPIC_API_KEY.
                  </div>
                ) : (
                  configuredModels.map((m) => (
                    <label key={m.model_id} className="flex cursor-pointer items-center gap-2 text-[16px]">
                      <input
                        type="checkbox"
                        checked={selectedModelIds.includes(m.model_id)}
                        onChange={(e) =>
                          setSelectedModelIds((prev) =>
                            e.target.checked
                              ? [...prev, m.model_id]
                              : prev.filter((x) => x !== m.model_id)
                          )
                        }
                      />
                      <span className="text-[#0F172A]">{m.display_name}</span>
                      <span className="ml-auto font-mono text-[16px] text-[#526071]">{m.provider}</span>
                    </label>
                  ))
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[16px] text-[#334155]">Repeats (Consistency)</label>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={repeats}
                  onChange={(e) => setRepeats(Number(e.target.value) || 1)}
                  className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-2.5 py-1.5 font-mono text-[16px] text-[#0F172A]"
                />
              </div>
              <div>
                <label className="block text-[16px] text-[#334155]">Max Retries / Attempt</label>
                <input
                  type="number"
                  min={0}
                  max={3}
                  value={maxRetries}
                  onChange={(e) => setMaxRetries(Number(e.target.value) || 0)}
                  className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-2.5 py-1.5 font-mono text-[16px] text-[#0F172A]"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={runningBench || !selectedTaskIds.length || !selectedModelIds.length}
              className="flex w-full items-center justify-center gap-2 rounded bg-[#0052CC] px-4 py-2 text-[16px] font-medium text-white hover:bg-[#003E99] disabled:opacity-50"
            >
              <Zap className="h-3.5 w-3.5" />
              {runningBench
                ? "Running Isolated Benchmarks..."
                : `Run ${selectedTaskIds.length * selectedModelIds.length * repeats} Real Benchmark Trial(s)`}
            </button>

            {(runningBench || (benchStatus && benchStatus.recent_logs?.length > 0)) && (
              <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-2.5 font-mono text-[16px]">
                <div className="flex justify-between text-[#0052CC]">
                  <span>{benchStatus?.running ? "RUNNING" : "LAST BATCH"}</span>
                  <span>
                    {benchStatus?.completed_runs ?? 0} / {benchStatus?.total_runs ?? 0}
                  </span>
                </div>
                <div className="mt-1 text-[#334155]">{benchStatus?.message}</div>
                {runningBench && <progress className="mt-1.5 w-full" />}
              </div>
            )}
          </div>
        </form>

        {/* Available Models & Provider Credentials Status */}
        <div className="rounded-lg border border-[#E6E4DD] bg-white p-5 lg:col-span-7">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="text-[16px] font-semibold text-[#0F172A]">
              Registered Models & Provider Credentials
            </div>
            <div className="flex flex-wrap gap-1.5">
              {["gemini", "groq", "openai", "ollama"].map((prov) => (
                <button
                  key={prov}
                  onClick={() => handleDiscover(prov)}
                  className="inline-flex items-center gap-1 rounded border border-[#D1CEC5] px-2 py-1 font-mono text-[16px] text-[#334155] hover:bg-[#F3F1EC]"
                >
                  <Search className="h-2.5 w-2.5" />
                  discover:{prov}
                </button>
              ))}
            </div>
          </div>

          {discoveryResult && (
            <div className="mb-3 rounded border border-[#E6E4DD] bg-[#FAF9F6] p-2.5 font-mono text-[16px] text-[#334155]">
              <span className="text-[#0052CC]">{discoveryResult.provider}</span>:{" "}
              {discoveryResult.error
                ? discoveryResult.error
                : `${discoveryResult.models.length} models (${discoveryResult.models.slice(0, 6).join(", ")}${discoveryResult.models.length > 6 ? " ..." : ""})`}
            </div>
          )}

          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-left text-[16px]">
              <thead className="sticky top-0 border-b border-[#E6E4DD] bg-white text-[#526071]">
                <tr>
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 pr-3">Provider</th>
                  <th className="py-2 pr-3">Est. List Price ($/1M in/out)</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E4DD]/60">
                {models.map((m) => (
                  <tr key={m.model_id}>
                    <td className="py-2 pr-3">
                      <div className="font-medium text-[#0F172A]">{m.display_name}</div>
                      <div className="font-mono text-[16px] text-[#526071]">{m.model_id}</div>
                    </td>
                    <td className="py-2 pr-3 font-mono text-[16px] text-[#334155]">{m.provider}</td>
                    <td className="py-2 pr-3 font-mono text-[16px] text-[#334155]">
                      ${m.input_cost_per_1m_usd} / ${m.output_cost_per_1m_usd}
                      <span className="ml-1 text-[9px] text-[#526071]">
                        ({m.pricing_basis === "local_free" ? "local" : "est"})
                      </span>
                    </td>
                    <td className="py-2">
                      <StatusPill
                        status={m.credentials_configured ? "passed" : "blocked"}
                        label={m.credentials_configured ? "CONFIGURED" : "UNSET"}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* 4. Empirical Model Leaderboard */}
      <div className="rounded-lg border border-[#E6E4DD] bg-white p-5">
        <div className="mb-1 flex items-center justify-between">
          <div className="flex items-center gap-2 text-[16px] font-semibold text-[#0F172A]">
            <Award className="h-4 w-4 text-[#047857]" />
            Empirical Model Leaderboard (Measured Real Runs Only)
          </div>
          <span className="font-mono text-[16px] text-[#526071]">
            Total evaluated runs: {leaderboardData?.total_evaluated_runs ?? 0}
          </span>
        </div>
        <p className="mb-4 font-mono text-[16px] text-[#526071]">
          {leaderboardData?.scoring_formula}
        </p>

        {leaderboard.length === 0 ? (
          <EmptyState
            title="Insufficient benchmark data"
            description="Run live benchmarks above against VERIFIED Click tasks to populate empirical leaderboard measurements."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[16px]">
              <thead className="border-b border-[#E6E4DD] text-[#526071]">
                <tr>
                  <th className="py-2 pr-3">#</th>
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 pr-3">Valid Runs (Infra Excl.)</th>
                  <th className="py-2 pr-3">Completion Rate</th>
                  <th className="py-2 pr-3">Avg Test Pass</th>
                  <th className="py-2 pr-3">Regression Rate</th>
                  <th className="py-2 pr-3">Consistency</th>
                  <th className="py-2 pr-3">Avg Cost / Success</th>
                  <th className="py-2 pr-3">Avg Dur / TTFT</th>
                  <th className="py-2">Composite</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E4DD]/60 font-mono text-[16px]">
                {leaderboard.map((row: any) => (
                  <tr key={row.model_id}>
                    <td className="py-2.5 pr-3 text-[#334155]">{row.rank ?? "—"}</td>
                    <td className="py-2.5 pr-3 font-sans">
                      <div className="font-medium text-[#0F172A]">{row.display_name}</div>
                      <div className="font-mono text-[16px] text-[#526071]">
                        {row.provider} · {row.sufficient_data ? "n≥2" : "low n"}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3 text-[#334155]">
                      {row.valid_runs}{" "}
                      <span className="text-[#526071]">
                        ({row.infrastructure_failures_excluded} infra)
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 text-[#047857]">
                      {row.task_completion_rate != null
                        ? `${(row.task_completion_rate * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-2.5 pr-3 text-[#0052CC]">
                      {row.avg_test_pass_rate != null
                        ? `${(row.avg_test_pass_rate * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-2.5 pr-3 text-[#334155]">
                      {row.regression_rate != null
                        ? `${(row.regression_rate * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-2.5 pr-3 text-[#334155]">
                      {row.consistency_rate != null
                        ? `${(row.consistency_rate * 100).toFixed(0)}%`
                        : "n/a (1x)"}
                    </td>
                    <td className="py-2.5 pr-3 text-[#0F172A]">
                      {row.avg_cost_per_success_usd != null
                        ? `$${row.avg_cost_per_success_usd.toFixed(5)}`
                        : "no solves"}
                    </td>
                    <td className="py-2.5 pr-3 text-[#334155]">
                      {row.avg_duration_sec != null ? `${row.avg_duration_sec}s` : "—"} /{" "}
                      {row.avg_ttft_sec != null ? `${row.avg_ttft_sec}s` : "—"}
                    </td>
                    <td className="py-2.5 font-semibold text-[#0F172A]">
                      {row.composite_score != null ? (row.composite_score * 100).toFixed(1) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 5 & 6: Cost vs Success Scatter + Category & Difficulty Analytics */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-lg border border-[#E6E4DD] bg-white p-5 lg:col-span-6">
          <div className="mb-3 flex items-center gap-2 text-[16px] font-semibold text-[#0F172A]">
            <Gauge className="h-4 w-4 text-[#047857]" />
            Cost vs. Task Completion Trade-Off (Pareto Frontier)
          </div>
          <CostVsSuccessChart points={analytics?.cost_quality_tradeoff || []} />
        </div>

        <div className="rounded-lg border border-[#E6E4DD] bg-white p-5 lg:col-span-6">
          <div className="mb-3 flex items-center gap-2 text-[16px] font-semibold text-[#0F172A]">
            <Sparkles className="h-4 w-4 text-[#0052CC]" />
            Category-Wise Winners & Difficulty Scaling
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {Object.entries(CATEGORY_LABELS).map(([catKey, label]) => {
              const winner = analytics?.best_by_category?.[catKey];
              return (
                <div
                  key={catKey}
                  className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]"
                >
                  <div className="text-[16px] font-semibold uppercase tracking-wider text-[#526071]">
                    {label}
                  </div>
                  {winner?.status === "ok" ? (
                    <>
                      <div className="mt-1 font-medium text-[#0F172A]">{winner.display_name}</div>
                      <div className="mt-0.5 font-mono text-[16px] text-[#047857]">
                        {Math.round((winner.completion_rate || 0) * 100)}% solve ·{" "}
                        {Math.round((winner.avg_test_pass_rate || 0) * 100)}% tests · n={winner.sample_count}
                      </div>
                    </>
                  ) : (
                    <div className="mt-1 font-mono text-[16px] text-[#526071]">
                      Insufficient benchmark data
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          <div className="mt-4 border-t border-[#E6E4DD] pt-3">
            <div className="mb-2 text-[16px] font-semibold uppercase tracking-wider text-[#526071]">
              Performance by Difficulty
            </div>
            <div className="grid grid-cols-3 gap-2 font-mono text-[16px]">
              {(["easy", "medium", "hard"] as const).map((diff) => {
                const items = analytics?.performance_by_difficulty?.[diff] || [];
                return (
                  <div key={diff} className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-2">
                    <div className="uppercase text-[#334155]">{diff}</div>
                    {items.length === 0 ? (
                      <div className="mt-1 text-[16px] text-zinc-600">Insufficient data</div>
                    ) : (
                      items.slice(0, 3).map((m: any) => (
                        <div key={m.model_id} className="mt-1 flex justify-between text-[16px]">
                          <span className="truncate pr-1 text-[#334155]">{m.display_name}</span>
                          <span className="text-[#047857]">
                            {Math.round((m.task_completion_rate || 0) * 100)}%
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* 9. Interactive Empirical Model Recommender */}
      <div className="rounded-lg border border-[#E6E4DD] bg-white p-5">
        <div className="mb-3 flex items-center gap-2 text-[16px] font-semibold text-[#0F172A]">
          <Compass className="h-4 w-4 text-[#0052CC]" />
          Empirical Model Recommendation Service (Zero LLM Guessing)
        </div>
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <form onSubmit={handleRecommend} className="space-y-3 text-[16px] lg:col-span-5">
            <div>
              <label className="block text-[#334155]">Task Description</label>
              <textarea
                rows={2}
                value={recDesc}
                onChange={(e) => setRecDesc(e.target.value)}
                required
                className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-3 py-2 text-[16px] text-[#0F172A]"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[#334155]">Category</label>
                <select
                  value={recCategory}
                  onChange={(e) => setRecCategory(e.target.value)}
                  className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-2.5 py-2 text-[16px] text-[#0F172A]"
                >
                  <option value="bug_fix">bug_fix</option>
                  <option value="feature_extension">feature_extension</option>
                  <option value="edge_case_handling">edge_case_handling</option>
                  <option value="api_compatibility">api_compatibility</option>
                </select>
              </div>
              <div>
                <label className="block text-[#334155]">Difficulty</label>
                <select
                  value={recDifficulty}
                  onChange={(e) => setRecDifficulty(e.target.value as any)}
                  className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-2.5 py-2 text-[16px] text-[#0F172A]"
                >
                  <option value="easy">easy</option>
                  <option value="medium">medium</option>
                  <option value="hard">hard</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[#334155]">Max Budget (USD)</label>
                <input
                  type="number"
                  step="0.001"
                  value={recBudget}
                  onChange={(e) => setRecBudget(e.target.value)}
                  placeholder="0.05"
                  className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-2.5 py-1.5 font-mono text-[16px] text-[#0F172A]"
                />
              </div>
              <div>
                <label className="block text-[#334155]">Max Latency (ms, optional)</label>
                <input
                  type="number"
                  step="100"
                  value={recLatency}
                  onChange={(e) => setRecLatency(e.target.value)}
                  placeholder="e.g. 20000"
                  className="mt-1 w-full rounded border border-[#D1CEC5] bg-[#FAF9F6] px-2.5 py-1.5 font-mono text-[16px] text-[#0F172A]"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={recBusy}
              className="rounded bg-[#0052CC] px-4 py-2 text-[16px] font-medium text-white hover:bg-[#003E99] disabled:opacity-50"
            >
              {recBusy ? "Evaluating Evidence..." : "Recommend Model"}
            </button>
          </form>

          <div className="lg:col-span-7">
            {recResult ? (
              <div className="space-y-3 rounded border border-[#E6E4DD] bg-[#FAF9F6] p-4 text-[16px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 text-[#047857]" />
                    <span className="text-[16px] font-semibold text-[#0F172A]">
                      {recResult.recommended_model?.display_name || "None"}
                    </span>
                    <span className="font-mono text-[16px] text-[#334155]">
                      ({recResult.recommended_model?.model_id})
                    </span>
                  </div>
                  <div className="flex gap-1.5">
                    <StatusPill
                      status={recResult.is_cold_start ? "blocked" : "passed"}
                      label={recResult.is_cold_start ? "COLD-START" : `CONFIDENCE:${recResult.confidence_level}`}
                    />
                  </div>
                </div>
                <p className="leading-relaxed text-[#334155]">{recResult.explanation}</p>
                <div className="grid grid-cols-3 gap-2 font-mono text-[16px]">
                  <div className="rounded border border-[#E6E4DD] p-2">
                    <div className="text-[16px] text-[#526071]">EST. COST ({recResult.cost_basis})</div>
                    <div className="text-[#0F172A]">
                      ${Number(recResult.estimated_cost_usd || 0).toFixed(5)}
                    </div>
                  </div>
                  <div className="rounded border border-[#E6E4DD] p-2">
                    <div className="text-[16px] text-[#526071]">EST. P(SUCCESS)</div>
                    <div className="text-[#047857]">
                      {recResult.estimated_success_probability != null
                        ? `${(recResult.estimated_success_probability * 100).toFixed(1)}%`
                        : "Withheld (cold start)"}
                    </div>
                  </div>
                  <div className="rounded border border-[#E6E4DD] p-2">
                    <div className="text-[16px] text-[#526071]">EVIDENCE SAMPLES</div>
                    <div className="text-[#0052CC]">
                      n={recResult.supporting_evidence?.sample_count ?? 0} (
                      {recResult.supporting_evidence?.evidence_scope})
                    </div>
                  </div>
                </div>
                {recResult.alternatives?.length > 0 && (
                  <div>
                    <div className="mb-1 text-[16px] font-semibold uppercase text-[#526071]">
                      Alternatives
                    </div>
                    <div className="space-y-1 font-mono text-[16px]">
                      {recResult.alternatives.slice(0, 3).map((alt: any) => (
                        <div key={alt.model_id} className="flex justify-between text-[#334155]">
                          <span>{alt.display_name}</span>
                          <span>
                            P={alt.estimated_success_probability != null ? `${Math.round(alt.estimated_success_probability * 100)}%` : "cold-start"} · ${Number(alt.estimated_cost_usd || 0).toFixed(5)} · n={alt.sample_count}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <EmptyState
                title="Query the empirical recommender"
                description="Submit a task category, difficulty, and budget to retrieve an evidence-backed model recommendation (or an explicit cold-start notice)."
              />
            )}
          </div>
        </div>
      </div>

      {/* 8. Detailed Benchmark Runs Table */}
      <div className="rounded-lg border border-[#E6E4DD] bg-white p-5">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-[16px] font-semibold text-[#0F172A]">
            <Activity className="h-4 w-4 text-[#0052CC]" />
            Detailed Benchmark Runs ({runsData?.total ?? 0} Real Runs)
          </div>
        </div>
        {runs.length === 0 ? (
          <EmptyState
            title="No benchmark runs recorded yet"
            description="Select verified tasks and configured models above, then click Run Real Benchmark Trial(s)."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[16px]">
              <thead className="border-b border-[#E6E4DD] text-[#526071]">
                <tr>
                  <th className="py-2 pr-3">Model</th>
                  <th className="py-2 pr-3">Task</th>
                  <th className="py-2 pr-3">Outcome</th>
                  <th className="py-2 pr-3">Tests / Regressions</th>
                  <th className="py-2 pr-3">Tokens (in/out)</th>
                  <th className="py-2 pr-3">Cost & Basis</th>
                  <th className="py-2 pr-3">Dur / TTFT</th>
                  <th className="py-2">Inspect</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E4DD]/60 font-mono text-[16px]">
                {runs.map((r: any) => (
                  <tr key={r.id}>
                    <td className="py-2 pr-3 text-[#0F172A]">{r.model_id}</td>
                    <td className="py-2 pr-3 text-[#0052CC]">
                      {r.task_slug}
                      <span className="ml-1 text-[16px] text-[#526071]">#{r.repeat_index}</span>
                    </td>
                    <td className="py-2 pr-3">
                      <StatusPill
                        status={
                          r.outcome_classification === "correct"
                            ? "passed"
                            : r.outcome_classification === "partially_correct"
                            ? "needs_review"
                            : r.outcome_classification === "infrastructure_failure"
                            ? "blocked"
                            : "failed"
                        }
                        label={r.outcome_classification}
                      />
                    </td>
                    <td className="py-2 pr-3 text-[#334155]">
                      {r.tests_passed ?? "?"}/{r.tests_total ?? "?"} ({Math.round((r.test_pass_rate || 0) * 100)}%) · reg:{r.regression_failures}
                    </td>
                    <td className="py-2 pr-3 text-[#334155]">
                      {r.input_tokens}/{r.output_tokens}
                    </td>
                    <td className="py-2 pr-3 text-[#0F172A]">
                      ${Number(r.inference_cost_usd || 0).toFixed(5)}{" "}
                      <span className="text-[9px] text-[#526071]">({r.cost_source})</span>
                    </td>
                    <td className="py-2 pr-3 text-[#334155]">
                      {r.execution_duration_sec}s / {r.ttft_sec ?? "—"}s
                    </td>
                    <td className="py-2">
                      <button
                        onClick={() => inspectRun(r.id)}
                        className="rounded border border-[#D1CEC5] px-2 py-0.5 text-[16px] text-[#334155] hover:bg-[#F3F1EC]"
                      >
                        Logs
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {selectedRunDetail && (
          <div className="mt-4 rounded border border-[#E6E4DD] bg-[#07090d] p-4 text-[16px]">
            <div className="mb-2 flex items-center justify-between">
              <span className="font-mono font-semibold text-[#0052CC]">
                Run {selectedRunDetail.id} · {selectedRunDetail.model_id} → {selectedRunDetail.task_slug}
              </span>
              <button
                onClick={() => setSelectedRunDetail(null)}
                className="font-mono text-[16px] text-[#334155] hover:text-[#0F172A]"
              >
                close
              </button>
            </div>
            {selectedRunDetail.error_details && (
              <div className="mb-2 text-[#B91C1C]">Error: {selectedRunDetail.error_details}</div>
            )}
            <pre className="max-h-48 overflow-auto font-mono text-[16px] text-[#334155]">
              {selectedRunDetail.evaluation_details?.f2p_stdout_tail ||
                "(no pytest stdout captured)"}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}

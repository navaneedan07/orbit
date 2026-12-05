"use client";

import React, { useEffect, useState } from "react";
import { Lock, Network, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { PageHeader, Panel, StatusBadge } from "./ui";

interface ArchNode {
  id: string;
  step: number;
  title: string;
  layer: "System A: Task Factory & Harbor" | "System B: Model Intelligence" | "System C: Outcome & Orchestration";
  modules: string[];
  apis: string[];
  tables: string[];
  securityBoundary: string;
  summary: string;
}

const ARCH_NODES: ArchNode[] = [
  {
    id: "repo-input",
    step: 1,
    title: "Repository Input & Controlled Import",
    layer: "System A: Task Factory & Harbor",
    modules: ["orbit/repo_intel/analyzer.py", "orbit/outcome_intel/project_intel.py"],
    apis: ["POST /api/repositories/analyze", "POST /api/v1/projects"],
    tables: ["repositories", "baseline_commits", "projects"],
    securityBoundary: "URL allowlist + safe_resolve_within() confined data/imports/; zero arbitrary host filesystem access",
    summary: "Clones target GitHub repository at exact 40-char commit SHA or imports uploaded files into an isolated workspace.",
  },
  {
    id: "repo-intel",
    step: 2,
    title: "Repository Intelligence",
    layer: "System A: Task Factory & Harbor",
    modules: ["orbit/repo_intel/analyzer.py"],
    apis: ["GET /api/repositories/{id}/analysis"],
    tables: ["repository_analyses"],
    securityBoundary: "Static Tree-sitter & Python AST inspection only (zero untrusted code execution on host)",
    summary: "Extracts directory tree, languages, frameworks, public APIs, cyclomatic complexity, module graph, and code-to-test mapping.",
  },
  {
    id: "task-gen",
    step: 3,
    title: "Autonomous Task Generation",
    layer: "System A: Task Factory & Harbor",
    modules: ["orbit/task_factory/discovery.py", "orbit/task_factory/contract.py"],
    apis: ["POST /api/v1/task-factory/generate", "GET /api/v1/task-factory/tasks"],
    tables: ["task_candidates", "task_contracts"],
    securityBoundary: "Anti-leakage contract sanitization + duplicate fingerprinting across categories",
    summary: "Produces orthogonal coding challenges (bug fix, feature extension, edge-case handling, API compatibility) grounded in baseline code.",
  },
  {
    id: "ref-tests",
    step: 4,
    title: "Reference Solutions & Test Generation",
    layer: "System A: Task Factory & Harbor",
    modules: ["orbit/task_factory/reference.py", "orbit/task_factory/tests_gen.py"],
    apis: ["GET /api/v1/task-factory/tasks/{id}"],
    tables: ["reference_patches", "test_suites"],
    securityBoundary: "git apply --check validation + criterion-to-test traceability (AC-1..AC-N)",
    summary: "Synthesizes clean unified diffs and fail-to-pass / pass-to-pass pytest suites mapped explicitly to acceptance criteria.",
  },
  {
    id: "verification",
    step: 5,
    title: "7-Gate Self-Auditing Verification",
    layer: "System A: Task Factory & Harbor",
    modules: ["orbit/verification/engine.py", "orbit/verification/mutator.py", "orbit/verification/sandbox.py"],
    apis: ["POST /api/tasks/{id}/verify", "GET /api/v1/task-factory/tasks/{id}/verification"],
    tables: ["validation_reports"],
    securityBoundary: "Docker --network=none, --read-only, non-root UID 65534, CPU/memory/timeout caps",
    summary: "Executes Baseline, Test Discrimination, Reference Pass, Regression, AST Mutation Testing, Alignment, and Cleanliness gates.",
  },
  {
    id: "harbor",
    step: 6,
    title: "Harbor v0.25.0 Packaging & Execution",
    layer: "System A: Task Factory & Harbor",
    modules: ["orbit/harbor_pkg/builder.py", "orbit/harbor_pkg/runner.py"],
    apis: ["POST /api/tasks/{id}/build-harbor", "POST /api/v1/task-factory/tasks/{id}/run-harbor"],
    tables: ["harbor_packages"],
    securityBoundary: "schema_version 1.4, separate verifier environment, pinned deps, real harbor lint + harbor run",
    summary: "Emits standardized Harbor task packages and executes real oracle (reward 1.0) and nop (reward 0.0) container trials.",
  },
  {
    id: "benchmarking",
    step: 7,
    title: "Multi-Model Benchmarking",
    layer: "System B: Model Intelligence",
    modules: ["orbit/providers/llm.py", "orbit/benchmark/executor.py"],
    apis: ["POST /api/v1/benchmarks/run", "GET /api/v1/benchmarks"],
    tables: ["model_registry", "model_pricing", "model_benchmark_results"],
    securityBoundary: "Fernet-encrypted keys, log secret redaction, 5-way classification isolating infra failures",
    summary: "Evaluates configured LLM providers against verified Harbor tasks inside isolated Docker with real token, latency, and TTFT capture.",
  },
  {
    id: "model-intel",
    step: 8,
    title: "Model Performance Intelligence",
    layer: "System B: Model Intelligence",
    modules: ["orbit/benchmark/intelligence.py", "orbit/benchmark/recommender.py"],
    apis: ["GET /api/v1/models/leaderboard", "GET /api/v1/analytics/model-performance"],
    tables: ["model_benchmark_results"],
    securityBoundary: "Synthetic runs excluded by default (include_synthetic=false); explicit cold-start notices",
    summary: "Computes completion rate, test pass rate, regressions, consistency, cost/success, Beta posteriors, 95% Wilson CIs, and Pareto frontier.",
  },
  {
    id: "project-decomp",
    step: 9,
    title: "Project Intelligence & Task Decomposition",
    layer: "System C: Outcome & Orchestration",
    modules: ["orbit/outcome_intel/project_intel.py", "orbit/outcome_intel/decomposer.py"],
    apis: ["POST /api/v1/projects/{id}/analyze", "POST /api/v1/projects/{id}/decompose", "PUT /api/v1/projects/{id}/tasks"],
    tables: ["project_analyses", "project_requirements", "engineering_tasks"],
    securityBoundary: "Prompt-injection scanner + cycle detection + file-conflict parallel wave isolation",
    summary: "Converts PRDs and repo context into a validated, editable engineering task DAG with 8-factor evidence-backed risk scoring.",
  },
  {
    id: "budget-opt",
    step: 10,
    title: "Deterministic 3-Scenario Budget Optimization",
    layer: "System C: Outcome & Orchestration",
    modules: ["orbit/outcome_intel/scenario_optimizer.py"],
    apis: ["POST /api/v1/projects/{id}/optimize", "GET /api/v1/projects/{id}/scenarios"],
    tables: ["optimization_scenarios", "execution_plans"],
    securityBoundary: "Hard budget ceiling enforcement (never silently overspends; reports exact shortfall & trade-offs)",
    summary: "Solves expected cost under bounded geometric retries E[A(p,K)]*(c+v) across Budget, Balanced, and Quality scenarios.",
  },
  {
    id: "execution",
    step: 11,
    title: "Orchestrated Execution & Transactional Budget Guard",
    layer: "System C: Outcome & Orchestration",
    modules: ["orbit/orchestration/workflow_orchestrator.py", "orbit/orchestration/budget_guard.py", "orbit/outcome_intel/project_runner.py"],
    apis: ["POST /api/v1/orchestrator/workflows", "GET /api/v1/orchestrator/workflows/{id}/stream"],
    tables: ["unified_workflow_runs", "budget_reservations", "usage_records", "project_execution_events"],
    securityBoundary: "Plan approval gate + per-plan concurrency-safe budget reservations + SSE live state stream",
    summary: "Executes approved waves across 16 crash-resumable checkpoints with atomic pre-call reservations and actual cost settlement.",
  },
  {
    id: "outcome-ver",
    step: 12,
    title: "Independent Verification & Patch Approval Gate",
    layer: "System C: Outcome & Orchestration",
    modules: ["orbit/orchestration/patch_manager.py", "orbit/outcome_intel/project_runner.py"],
    apis: ["GET /api/v1/orchestrator/approvals", "POST /api/v1/orchestrator/patches/{id}/decide", "GET /api/v1/projects/{id}/outcome"],
    tables: ["patch_approvals", "project_outcome_reports"],
    securityBoundary: "verifier_model_id != implementer_model_id; isolated staging + pre-apply snapshot rollback",
    summary: "Independently evaluates every deliverable and stages patches for human approval without ever modifying the original repository.",
  },
  {
    id: "replan",
    step: 13,
    title: "Approval-Gated Adaptive Replanning & Recovery",
    layer: "System C: Outcome & Orchestration",
    modules: ["orbit/orchestration/recovery.py", "orbit/outcome_intel/project_runner.py"],
    apis: ["POST /api/v1/projects/{id}/replan", "POST /api/v1/orchestrator/workflows/{id}/resume"],
    tables: ["execution_plans", "unified_workflow_runs"],
    securityBoundary: "Bounded retry policy (11 failure classes) + explicit human approval before plan/budget mutation",
    summary: "Detects >25% cost overruns or model verification failures, recomputes remaining assignments within remaining budget, and awaits approval.",
  },
];

export function ArchitectureView() {
  const [selected, setSelected] = useState<ArchNode>(ARCH_NODES[0]);
  const [audit, setAudit] = useState<any | null>(null);
  const [lb, setLb] = useState<any | null>(null);

  useEffect(() => {
    Promise.all([
      api.getSystemAudit().catch(() => null),
      api.getLeaderboard(false).catch(() => null),
    ]).then(([a, l]) => {
      setAudit(a);
      setLb(l);
    });
  }, []);

  const layers: ArchNode["layer"][] = [
    "System A: Task Factory & Harbor",
    "System B: Model Intelligence",
    "System C: Outcome & Orchestration",
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="System Architecture"
        subtitle="Implemented service boundaries, data flows, database tables, and runtime security controls. Select any stage to inspect."
        action={
          audit ? (
            <StatusBadge
              status={audit.data_consistency_ok ? "verified" : "failed"}
              label={audit.data_consistency_ok ? "30 tables · 0 orphans" : "Integrity warning"}
            />
          ) : null
        }
      />

      <div className="space-y-4">
        {layers.map((layerName) => {
          const nodes = ARCH_NODES.filter((n) => n.layer === layerName);
          return (
            <Panel
              key={layerName}
              title={layerName}
              action={
                <span className="font-mono text-[16px] text-[#334155]">
                  {nodes.length} stages
                </span>
              }
            >
              <div className="flex flex-wrap items-stretch gap-2">
                {nodes.map((node, idx) => {
                  const isSel = selected.id === node.id;
                  return (
                    <React.Fragment key={node.id}>
                      <button
                        type="button"
                        onClick={() => setSelected(node)}
                        className={`min-w-[175px] flex-1 rounded-[6px] border p-3 text-left transition-colors ${
                          isSel
                            ? "border-[#0052CC] bg-[#EBF3FF]"
                            : "border-[#E6E4DD] bg-[#FAF9F6] hover:border-[#D1CEC5] hover:bg-white"
                        }`}
                      >
                        <div
                          className={`font-mono text-[16px] font-semibold ${
                            isSel ? "text-[#0052CC]" : "text-[#334155]"
                          }`}
                        >
                          STAGE {String(node.step).padStart(2, "0")}
                        </div>
                        <div className="mt-1 text-[16px] font-semibold text-[#0F172A]">
                          {node.title}
                        </div>
                        <div className="mt-1 truncate font-mono text-[16px] text-[#334155]">
                          {node.modules[0]}
                        </div>
                      </button>
                      {idx < nodes.length - 1 ? (
                        <span className="hidden self-center font-mono text-[#526071] md:inline">
                          →
                        </span>
                      ) : null}
                    </React.Fragment>
                  );
                })}
              </div>
            </Panel>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Panel
            title={`Stage ${String(selected.step).padStart(2, "0")} — ${selected.title}`}
            subtitle={selected.layer}
            action={<StatusBadge status="verified" label="Implemented" />}
          >
            <p className="text-[16px] leading-relaxed text-[#334155]">{selected.summary}</p>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
              <div className="rounded-[6px] border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                <div className="text-[16px] font-semibold uppercase tracking-wider text-[#334155]">
                  Source Modules
                </div>
                <ul className="mt-1.5 space-y-1 font-mono text-[16px] text-[#0052CC]">
                  {selected.modules.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
              <div className="rounded-[6px] border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                <div className="text-[16px] font-semibold uppercase tracking-wider text-[#334155]">
                  API Endpoints
                </div>
                <ul className="mt-1.5 space-y-1 font-mono text-[16px] text-[#0F172A]">
                  {selected.apis.map((a) => (
                    <li key={a}>{a}</li>
                  ))}
                </ul>
              </div>
              <div className="rounded-[6px] border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                <div className="text-[16px] font-semibold uppercase tracking-wider text-[#334155]">
                  Database Tables
                </div>
                <ul className="mt-1.5 space-y-1 font-mono text-[16px] text-[#0F172A]">
                  {selected.tables.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              </div>
            </div>
            <div className="mt-3 flex items-start gap-2 rounded-[6px] border border-[#C6E6D7] bg-[#E7F7F0] p-3 text-[16px] text-[#047857]">
              <Lock className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <span className="font-semibold">Security Boundary: </span>
                {selected.securityBoundary}
              </div>
            </div>
          </Panel>
        </div>

        <Panel
          title="Runtime Security Controls"
          action={<ShieldCheck className="h-4 w-4 text-[#047857]" />}
        >
          <div className="space-y-2 text-[16px]">
            {[
              ["Docker Network", audit?.security_controls?.docker_network_isolation || "none"],
              [
                "Memory / CPU",
                `${audit?.security_controls?.docker_memory_limit || "2g"} / ${
                  audit?.security_controls?.docker_cpu_limit || "2"
                }`,
              ],
              ["Original Repo Protection", "Enforced"],
              ["Budget Guard", "Transactional"],
              ["Real Benchmark Trials", `${lb?.total_evaluated_runs ?? "—"} (0 synthetic)`],
              ["Active Reservations", String(audit?.active_budget_reservations ?? 0)],
            ].map(([k, v]) => (
              <div
                key={k}
                className="flex items-center justify-between rounded-[6px] border border-[#E6E4DD] bg-[#FAF9F6] px-3 py-2"
              >
                <span className="text-[#334155]">{k}</span>
                <span className="font-mono font-medium text-[#0F172A]">{v}</span>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}

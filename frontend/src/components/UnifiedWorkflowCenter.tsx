"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { api } from "@/lib/api";
import { EmptyState, MetricTile, SectionHeader, StatusPill } from "./ui";

const STAGE_LABELS: Record<string, string> = {
  project_created: "1. Project",
  repo_imported: "2. Repo Import",
  repo_analyzed: "3. Repo Intel",
  tasks_generated: "4. Task Factory",
  tasks_verified: "5. 7-Gate Verify",
  harbor_exported: "6. Harbor Pkg",
  benchmarks_executed: "7. Benchmarks",
  model_intel_updated: "8. Model Intel",
  requirements_decomposed: "9. Task DAG",
  scenarios_generated: "10. 3 Scenarios",
  plan_approved: "11. Plan Gate",
  tasks_executed: "12. AI Execute",
  outputs_verified: "13. Indep Verify",
  spend_reconciled: "14. Budget Sync",
  replan_checked: "15. Replan Gate",
  outcome_reported: "16. Outcome",
};

export function UnifiedWorkflowCenter({
  onNotify,
  onNavigate,
}: {
  onNotify: (msg: string, isErr?: boolean) => void;
  onNavigate: (tab: string) => void;
}) {
  const [subview, setSubview] = useState<"monitor" | "approvals" | "audit">("monitor");
  const [workflows, setWorkflows] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<any | null>(null);
  const [approvals, setApprovals] = useState<any | null>(null);
  const [audit, setAudit] = useState<any | null>(null);
  const [streamMode, setStreamMode] = useState<"sse" | "polling">("polling");
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<{
    title: string;
    message: string;
    onConfirm: () => Promise<void>;
  } | null>(null);

  const loadListAndApprovals = useCallback(async () => {
    try {
      const [wfRes, appRes, audRes] = await Promise.all([
        api.listOrchestratorWorkflows(25, 0),
        api.getApprovalCenter(),
        api.getSystemAudit(),
      ]);
      const items = wfRes.workflows || [];
      setWorkflows(items);
      setApprovals(appRes);
      setAudit(audRes);
      setSelectedId((prev) =>
        prev && items.some((w: any) => (w.workflow_id || w.id) === prev)
          ? prev
          : items[0]?.workflow_id ?? items[0]?.id ?? null
      );
    } catch (err: any) {
      onNotify(`Unable to load orchestrator state: ${err.message}`, true);
    }
  }, [onNotify]);

  const loadSnapshot = useCallback(async (wfId: string) => {
    try {
      const snap = await api.getOrchestratorWorkflow(wfId);
      setSnapshot(snap);
    } catch {
      setSnapshot(null);
    }
  }, []);

  useEffect(() => {
    loadListAndApprovals();
  }, [loadListAndApprovals]);

  // Real-time SSE connection with automatic polling fallback
  useEffect(() => {
    if (!selectedId) {
      setSnapshot(null);
      return;
    }
    loadSnapshot(selectedId);

    let es: EventSource | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;

    const startPolling = () => {
      setStreamMode("polling");
      if (!pollTimer) {
        pollTimer = setInterval(() => {
          loadSnapshot(selectedId);
          api.getApprovalCenter().then(setApprovals).catch(() => {});
        }, 4000);
      }
    };

    try {
      es = new EventSource(api.orchestratorStreamUrl(selectedId));
      es.addEventListener("snapshot", (ev: MessageEvent) => {
        try {
          setSnapshot(JSON.parse(ev.data));
          setStreamMode("sse");
        } catch {
          // ignore malformed keepalive
        }
      });
      es.onerror = () => {
        if (es) {
          es.close();
          es = null;
        }
        startPolling();
      };
    } catch {
      startPolling();
    }

    return () => {
      if (es) es.close();
      if (pollTimer) clearInterval(pollTimer);
    };
  }, [selectedId, loadSnapshot]);

  async function handleLaunchClickDemo() {
    setBusy("Launching reproducible pallets/click 16-stage end-to-end workflow...");
    try {
      const snap = await api.createOrchestratorWorkflow({
        name: "pallets/click CLI Reliability & Validation Upgrade",
        repo_url: "https://github.com/pallets/click",
        baseline_commit: "08b803cf32ceb2ae6a772c62d5da42757a897d44",
        description:
          "Extend pallets/click with step-increment IntRange validation, prefix Choice matching, safe HelpFormatter sorting, and regression tests within a strict AI budget.",
        prd_text:
          "- IntRange Step Validation: Add optional step parameter to click.IntRange with boundary validation.\n" +
          "- Choice Prefix Matching: Support unambiguous case-aware prefix matching in click.Choice.\n" +
          "- HelpFormatter Empty-Safety: Ensure write_dl handles empty rows and deterministic sorting safely.\n" +
          "- Regression & Edge-Case Verification: Run full pytest suite inside isolated Docker with zero regressions.\n",
        technical_constraints: [
          "Strict budget cap",
          "Zero regressions in existing Click test suite",
          "Independent verifier != implementer",
          "Approval required before applying patches",
        ],
        preferred_stack: ["Python", "Click", "Pytest", "Docker"],
        deadline_days: 5,
        total_budget_amount: 2500,
        currency: "INR",
        execution_mode: "live",
        only_configured_providers: true,
        auto_advance_to_approval: true,
      });
      setSnapshot(snap);
      setSelectedId(snap.workflow_id);
      await loadListAndApprovals();
      onNotify(
        `Workflow created & advanced to stage "${snap.current_stage}" (${snap.completed_stages_count}/16 stages complete). Approve a plan in the Approval Center to execute.`
      );
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleAdvance(mode: "live" | "demo", steps = 1) {
    if (!selectedId) return;
    setBusy(`Advancing workflow (${mode} mode)...`);
    try {
      const snap = await api.advanceOrchestratorWorkflow(selectedId, {
        run_until_gate: true,
        max_exec_steps: steps,
        execution_mode_override: mode,
      });
      setSnapshot(snap);
      await loadListAndApprovals();
      onNotify(`Workflow at stage "${snap.current_stage}" (status: ${snap.status}).`);
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleResume() {
    if (!selectedId) return;
    setBusy("Resuming workflow from last durable checkpoint...");
    try {
      const snap = await api.resumeOrchestratorWorkflow(selectedId, { max_exec_steps: 1 });
      setSnapshot(snap);
      await loadListAndApprovals();
      onNotify(`Workflow resumed cleanly -> stage "${snap.current_stage}".`);
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleApprovePlan(projectId: string, planId: string, scenarioType: string) {
    setConfirmAction({
      title: `Approve ${scenarioType.replace("_", " ")} Plan?`,
      message:
        "Approving locks this budget cap and unlocks verified AI task execution. Generated code will still require explicit patch approval before touching any staging workspace.",
      onConfirm: async () => {
        setBusy("Approving execution plan...");
        try {
          await api.approveProjectPlan(projectId, planId);
          if (selectedId) {
            await loadSnapshot(selectedId);
          }
          await loadListAndApprovals();
          onNotify(`Execution plan (${scenarioType}) approved.`);
        } catch (err: any) {
          onNotify(err.message, true);
        } finally {
          setBusy(null);
        }
      },
    });
  }

  async function handlePatchDecision(approvalId: string, approve: boolean) {
    setConfirmAction({
      title: approve ? "Approve & Apply Patch to Isolated Staging?" : "Reject Generated Patch?",
      message: approve
        ? "ORBIT will record a pre-apply snapshot for atomic rollback and apply the patch strictly inside data/staging_patches/. Your original repository remains untouched."
        : "The generated patch will be marked rejected and will not be applied.",
      onConfirm: async () => {
        setBusy(approve ? "Applying patch to isolated staging..." : "Rejecting patch...");
        try {
          await api.decidePatchApproval(approvalId, {
            approve,
            apply_to_staging: approve,
            review_notes: approve ? "Approved in ORBIT Approval Center" : "Rejected in ORBIT Approval Center",
          });
          await loadListAndApprovals();
          if (selectedId) await loadSnapshot(selectedId);
          onNotify(approve ? "Patch applied to isolated staging with rollback snapshot." : "Patch rejected.");
        } catch (err: any) {
          onNotify(err.message, true);
        } finally {
          setBusy(null);
        }
      },
    });
  }

  async function handlePatchRollback(approvalId: string) {
    setConfirmAction({
      title: "Rollback Applied Patch?",
      message: "ORBIT will atomically restore all affected staging files from the saved pre-apply backup snapshot.",
      onConfirm: async () => {
        setBusy("Rolling back patch from backup snapshot...");
        try {
          await api.rollbackPatchApproval(approvalId, "Manual rollback from Approval Center");
          await loadListAndApprovals();
          if (selectedId) await loadSnapshot(selectedId);
          onNotify("Patch rolled back cleanly from backup snapshot.");
        } catch (err: any) {
          onNotify(err.message, true);
        } finally {
          setBusy(null);
        }
      },
    });
  }

  const pendingTotal =
    (approvals?.counts?.pending_plans || 0) +
    (approvals?.counts?.pending_replans || 0) +
    (approvals?.counts?.pending_patches || 0);

  return (
    <div className="space-y-5">
      <SectionHeader
        title="Unified Live Workflow Monitor & Approval Center"
        subtitle="16-stage crash-resumable orchestration, transactional budget reservations, SSE live telemetry, and explicit human approval gates."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded border border-[#D1CEC5] bg-white px-2.5 py-1 font-mono text-[16px] text-[#0052CC]">
              <Radio className="h-3 w-3 animate-pulse" />
              {streamMode === "sse" ? "SSE LIVE" : "POLLING SYNC"}
            </span>
            <button
              type="button"
              onClick={handleLaunchClickDemo}
              disabled={Boolean(busy)}
              className="inline-flex items-center gap-1.5 rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99] disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" /> Run pallets/click E2E Workflow
            </button>
          </div>
        }
      />

      {/* Confirmation Dialog Modal */}
      {confirmAction && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-md rounded-lg border border-[#D1CEC5] bg-white p-5 shadow-2xl">
            <h3 className="text-[16px] font-semibold text-[#0F172A]">{confirmAction.title}</h3>
            <p className="mt-2 text-[16px] text-[#334155]">{confirmAction.message}</p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmAction(null)}
                className="rounded border border-[#D1CEC5] px-3 py-1.5 text-[16px] text-[#334155] hover:bg-[#F3F1EC]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={async () => {
                  const fn = confirmAction.onConfirm;
                  setConfirmAction(null);
                  await fn();
                }}
                className="rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99]"
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Subview switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E4DD] pb-3">
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setSubview("monitor")}
            className={`rounded px-3 py-1.5 text-[16px] font-medium ${
              subview === "monitor"
                ? "bg-[#EBF3FF] text-[#0052CC] ring-1 ring-[#0052CC]/30"
                : "bg-white text-[#334155] hover:text-[#0F172A]"
            }`}
          >
            Live Workflow Monitor
          </button>
          <button
            type="button"
            onClick={() => setSubview("approvals")}
            className={`rounded px-3 py-1.5 text-[16px] font-medium ${
              subview === "approvals"
                ? "bg-[#FDF6EA] text-[#B45309] ring-1 ring-[#F0D7A7]"
                : "bg-white text-[#334155] hover:text-[#0F172A]"
            }`}
          >
            Approval Center ({pendingTotal} pending)
          </button>
          <button
            type="button"
            onClick={() => setSubview("audit")}
            className={`rounded px-3 py-1.5 text-[16px] font-medium ${
              subview === "audit"
                ? "bg-[#EBF3FF] text-[#0052CC] ring-1 ring-[#CEDAF8]"
                : "bg-white text-[#334155] hover:text-[#0F172A]"
            }`}
          >
            Data Consistency &amp; Security Audit
          </button>
        </div>

        <select
          aria-label="Select Unified Workflow"
          value={selectedId || ""}
          onChange={(e) => setSelectedId(e.target.value || null)}
          className="rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A]"
        >
          <option value="">-- Select Unified Workflow --</option>
          {workflows.map((w) => (
            <option key={w.workflow_id} value={w.workflow_id}>
              {w.name} ({w.completed_stages_count}/16 · {w.status})
            </option>
          ))}
        </select>
      </div>

      {busy && (
        <div className="flex items-center gap-2 rounded border border-[#C6E6D7] bg-[#E7F7F0] px-4 py-2 text-[16px] text-[#047857]">
          <RefreshCw className="h-3.5 w-3.5 animate-spin" />
          <span>{busy}</span>
        </div>
      )}

      {/* ============================================================
          VIEW 1: LIVE WORKFLOW MONITOR
      ============================================================ */}
      {subview === "monitor" && (
        <>
          {!snapshot ? (
            <EmptyState
              title="No Unified Workflow Selected"
              description='Click "Run pallets/click E2E Workflow" above to launch a complete 16-stage reproducible workflow grounded in real Harbor & benchmark data.'
            />
          ) : (
            <div className="space-y-4">
              {/* Top KPI Metrics — strictly separating ACTUAL vs PROJECTED */}
              <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
                <MetricTile
                  label="Workflow Status"
                  value={snapshot.status.toUpperCase()}
                  sub={`Stage ${snapshot.completed_stages_count}/${snapshot.total_stages_count}: ${snapshot.current_stage}`}
                />
                <MetricTile
                  label="Task Breakdown"
                  value={`${snapshot.task_counts.completed}/${snapshot.task_counts.total}`}
                  sub={`Run:${snapshot.task_counts.running} Fail:${snapshot.task_counts.failed} Blk:${snapshot.task_counts.blocked}`}
                />
                <MetricTile
                  label="ACTUAL Spent (Measured)"
                  value={`$${Number(snapshot.budget_ledger?.actual_spent_usd ?? snapshot.active_plan?.actual_spent_usd ?? 0).toFixed(5)}`}
                  sub={`Reserved: $${Number(snapshot.budget_ledger?.active_reserved_usd ?? 0).toFixed(5)}`}
                />
                <MetricTile
                  label="PROJECTED Remaining"
                  value={`$${Number(snapshot.active_plan?.projected_remaining_cost_usd ?? 0).toFixed(5)}`}
                  sub={`Budget Avail: $${Number(snapshot.budget_ledger?.available_for_new_tasks_usd ?? snapshot.project?.total_budget_usd ?? 0).toFixed(4)}`}
                />
                <MetricTile
                  label="ACTUAL Token Usage"
                  value={Number(snapshot.actual_token_usage?.total_tokens ?? 0).toLocaleString()}
                  sub={`In: ${snapshot.actual_token_usage?.input_tokens ?? 0} · Out: ${snapshot.actual_token_usage?.output_tokens ?? 0}`}
                />
              </div>

              {/* 16-Stage Progress Pipeline */}
              <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-[16px] font-semibold text-[#0F172A]">
                      16-Stage End-to-End Pipeline Checkpoints (Crash-Resumable)
                    </h3>
                    <p className="text-[16px] text-[#334155]">
                      Each completed stage is checkpointed idempotently in SQLAlchemy; interrupted workflows resume cleanly.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={Boolean(busy) || snapshot.status === "cancelled" || snapshot.status === "completed"}
                      onClick={() => handleAdvance("live", 1)}
                      className="inline-flex items-center gap-1 rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99] disabled:opacity-40"
                    >
                      <Play className="h-3.5 w-3.5" /> Advance / Execute (Live)
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(busy) || snapshot.status === "cancelled"}
                      onClick={handleResume}
                      className="inline-flex items-center gap-1 rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A] hover:bg-[#F3F1EC] disabled:opacity-40"
                    >
                      <RefreshCw className="h-3.5 w-3.5" /> Resume / Retry
                    </button>
                    <button
                      type="button"
                      disabled={Boolean(busy) || snapshot.status === "cancelled"}
                      onClick={() =>
                        setConfirmAction({
                          title: "Cancel Workflow & Release Reservations?",
                          message:
                            "All active transactional budget reservations will be released back to the plan budget and execution will stop cleanly.",
                          onConfirm: async () => {
                            await api.cancelOrchestratorWorkflow(snapshot.workflow_id, "Cancelled from Live Monitor");
                            await loadSnapshot(snapshot.workflow_id);
                            await loadListAndApprovals();
                            onNotify("Workflow cancelled and active budget reservations released.");
                          },
                        })
                      }
                      className="inline-flex items-center gap-1 rounded border border-[#EFCACA] bg-[#FDF0F0] px-3 py-1.5 text-[16px] text-[#B91C1C] hover:bg-rose-900/40 disabled:opacity-40"
                    >
                      <Square className="h-3 w-3" /> Cancel
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
                  {(snapshot.stages || []).map((st: string) => {
                    const done = Boolean(snapshot.stage_checkpoints?.[st]?.completed);
                    const isCur = snapshot.current_stage === st && !done;
                    return (
                      <div
                        key={st}
                        className={`rounded border px-2 py-2 text-[16px] ${
                          done
                            ? "border-[#C6E6D7] bg-[#E7F7F0] text-[#047857]"
                            : isCur
                            ? "border-[#F0D7A7] bg-[#FDF6EA] text-[#B45309]"
                            : "border-[#E6E4DD] bg-[#FAF9F6] text-[#526071]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="truncate font-mono">{STAGE_LABELS[st] || st}</span>
                          {done && <CheckCircle2 className="h-3 w-3 shrink-0 text-[#047857]" />}
                        </div>
                        {snapshot.retry_counts?.[st] ? (
                          <div className="mt-0.5 font-mono text-[16px] text-[#B45309]">
                            retries: {snapshot.retry_counts[st]}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Failure Recovery Banner if failed */}
              {snapshot.last_error && (
                <div className="rounded-lg border border-[#EFCACA] bg-[#FDF0F0] p-4 text-[16px]">
                  <div className="flex items-center gap-2 font-semibold text-[#B91C1C]">
                    <AlertTriangle className="h-4 w-4" />
                    Failure Recovery Policy — {snapshot.last_error.category} (attempt {snapshot.last_error.attempt_count}/{snapshot.last_error.max_retries})
                  </div>
                  <p className="mt-1 text-[#B91C1C]">{snapshot.last_error.message}</p>
                  <p className="mt-1 text-[#334155]">Recommended action: {snapshot.last_error.recommended_action}</p>
                </div>
              )}

              {/* Quick Plan Approval Gate if awaiting plan approval */}
              {snapshot.status === "awaiting_approval" && snapshot.current_stage === "plan_approved" && (
                <div className="rounded-lg border-2 border-[#F0D7A7] bg-[#FDF6EA] p-4">
                  <div className="text-[16px] font-semibold text-[#B45309]">
                    Human Approval Gate: Select &amp; Approve an Optimization Scenario
                  </div>
                  <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
                    {(snapshot.scenarios || []).map((sc: any) => (
                      <div key={sc.scenario_id} className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]">
                        <div className="flex items-center justify-between">
                          <span className="font-semibold capitalize text-[#0F172A]">{sc.scenario_type.replace("_", " ")}</span>
                          <StatusPill status={sc.feasible ? "ok" : "failed"} label={sc.feasible ? "Feasible" : "Over Cap"} />
                        </div>
                        <div className="mt-2 font-mono text-[#0052CC]">
                          Proj: ${Number(sc.projected_cost_usd).toFixed(5)} · P={(sc.expected_completion_prob * 100).toFixed(1)}%
                        </div>
                        <button
                          type="button"
                          onClick={() => handleApprovePlan(snapshot.project?.id ?? snapshot.project_id, sc.plan_id, sc.scenario_type)}
                          className="mt-3 w-full rounded bg-[#0052CC] py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99]"
                        >
                          Approve {sc.scenario_type.replace("_", " ")}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Live Task & Model Assignment Table */}
              <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-[16px] font-semibold text-[#0F172A]">Live Task Queue &amp; Model Assignments</h3>
                  <button
                    type="button"
                    onClick={() => onNavigate("report")}
                    className="text-[16px] text-[#047857] hover:underline"
                  >
                    Open Full Outcome Report →
                  </button>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[16px]">
                    <thead className="border-b border-[#E6E4DD] text-[16px] uppercase text-[#526071]">
                      <tr>
                        <th className="py-2 pr-3">Task</th>
                        <th className="py-2 pr-3">Wave</th>
                        <th className="py-2 pr-3">Assigned Implementer</th>
                        <th className="py-2 pr-3">Independent Verifier</th>
                        <th className="py-2 pr-3">Projected Cost</th>
                        <th className="py-2">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E4DD]">
                      {(snapshot.tasks || []).map((t: any) => (
                        <tr key={t.id}>
                          <td className="py-2 pr-3">
                            <span className="font-mono text-[#0052CC]">{t.task_key}</span> {t.title}
                          </td>
                          <td className="py-2 pr-3 font-mono text-[#334155]">W{t.parallel_group}</td>
                          <td className="py-2 pr-3 font-mono text-[#0F172A]">{t.assigned_model_id || "—"}</td>
                          <td className="py-2 pr-3 font-mono text-[#0052CC]">{t.verifier_model_id || "—"}</td>
                          <td className="py-2 pr-3 font-mono text-[#334155]">${Number(t.projected_cost_usd || 0).toFixed(5)}</td>
                          <td className="py-2">
                            <StatusPill status={t.status === "completed" ? "verified" : t.status} label={t.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Transactional Budget Ledger & Execution Logs */}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
                  <h3 className="mb-2 text-[16px] font-semibold text-[#0F172A]">Transactional Budget Reservation Ledger</h3>
                  {(snapshot.budget_ledger?.reservations || []).length === 0 ? (
                    <p className="text-[16px] text-[#334155]">No budget reservations recorded yet.</p>
                  ) : (
                    <div className="space-y-1.5 text-[16px]">
                      {snapshot.budget_ledger.reservations.slice(0, 8).map((r: any) => (
                        <div key={r.id} className="flex items-center justify-between rounded bg-[#FAF9F6] px-2.5 py-1.5">
                          <div>
                            <span className="font-mono text-[#0F172A]">{r.model_id}</span>
                            <div className="text-[16px] text-[#526071]">
                              Res: ${Number(r.estimated_max_cost_usd).toFixed(5)} · Act: {r.actual_cost_usd != null ? `$${Number(r.actual_cost_usd).toFixed(5)}` : "pending"}
                            </div>
                          </div>
                          <StatusPill status={r.status === "settled" ? "verified" : r.status === "rejected" ? "failed" : "pending"} label={r.status} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
                  <h3 className="mb-2 text-[16px] font-semibold text-[#0F172A]">Live Execution &amp; Orchestrator Audit Logs</h3>
                  <div className="max-h-60 space-y-1.5 overflow-y-auto text-[16px]">
                    {(snapshot.audit_log || [])
                      .slice()
                      .reverse()
                      .slice(0, 15)
                      .map((entry: any, i: number) => (
                        <div key={i} className="rounded bg-[#FAF9F6] px-2.5 py-1.5 font-mono text-[16px]">
                          <span className="text-[#047857]">[{entry.stage}]</span>{" "}
                          <span className="text-[#0F172A]">{entry.event}</span>
                        </div>
                      ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {/* ============================================================
          VIEW 2: UNIFIED APPROVAL CENTER (PLANS, REPLANS, PATCHES)
      ============================================================ */}
      {subview === "approvals" && (
        <div className="space-y-4">
          <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
            <h3 className="text-[16px] font-semibold text-[#0F172A]">
              Code Patch Approvals &amp; Safe Staging Rollback ({approvals?.patches?.length || 0})
            </h3>
            <p className="mt-0.5 text-[16px] text-[#334155]">
              ORBIT NEVER modifies your original repository directly. Every generated change requires explicit approval and saves a pre-apply rollback snapshot in isolated staging.
            </p>
            {(approvals?.patches || []).length === 0 ? (
              <p className="mt-3 text-[16px] text-[#526071]">No generated patches staged yet.</p>
            ) : (
              <div className="mt-3 space-y-3">
                {approvals.patches.map((pa: any) => (
                  <div key={pa.id} className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-[#0F172A]">{pa.project_name}</span>{" "}
                        <span className="font-mono text-[#334155]">({(pa.target_files || []).join(", ")})</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusPill status={pa.verification_passed ? "verified" : "failed"} label={pa.verification_passed ? "Indep Verified" : "Verif Failed"} />
                        <StatusPill status={pa.status === "applied" ? "verified" : pa.status === "rejected" ? "failed" : "pending"} label={pa.status} />
                      </div>
                    </div>
                    <div className="mt-1 font-mono text-[16px] text-[#334155]">
                      Impl: {pa.implementer_model_id} · Independent Verifier: {pa.verifier_model_id} · Original Repo Untouched: YES
                    </div>
                    <details className="mt-2">
                      <summary className="cursor-pointer text-[16px] text-[#047857]">Review generated patch diff</summary>
                      <pre className="mt-1 max-h-48 overflow-auto rounded bg-white p-2 font-mono text-[16px] text-[#334155]">
                        {pa.patch_preview}
                      </pre>
                    </details>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {pa.status === "pending_approval" && (
                        <>
                          <button
                            type="button"
                            onClick={() => handlePatchDecision(pa.id, true)}
                            className="inline-flex items-center gap-1 rounded bg-[#0052CC] px-3 py-1 text-[16px] font-semibold text-white hover:bg-[#003E99]"
                          >
                            <ThumbsUp className="h-3 w-3" /> Approve &amp; Apply to Staging
                          </button>
                          <button
                            type="button"
                            onClick={() => handlePatchDecision(pa.id, false)}
                            className="inline-flex items-center gap-1 rounded border border-[#EFCACA] bg-[#FDF0F0] px-3 py-1 text-[16px] text-[#B91C1C]"
                          >
                            <ThumbsDown className="h-3 w-3" /> Reject Patch
                          </button>
                        </>
                      )}
                      {pa.status === "applied" && pa.has_rollback_snapshot && (
                        <button
                          type="button"
                          onClick={() => handlePatchRollback(pa.id)}
                          className="inline-flex items-center gap-1 rounded border border-[#F0D7A7] bg-[#FDF6EA] px-3 py-1 text-[16px] text-[#B45309] hover:bg-amber-900/40"
                        >
                          <RotateCcw className="h-3 w-3" /> Rollback Staged Patch
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ============================================================
          VIEW 3: DATA CONSISTENCY & SECURITY AUDIT
      ============================================================ */}
      {subview === "audit" && audit && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-[16px] font-semibold text-[#0F172A]">Referential Integrity Audit</h3>
              <StatusPill status={audit.data_consistency_ok ? "verified" : "failed"} label={audit.data_consistency_ok ? "0 ORPHANS" : "ISSUES"} />
            </div>
            <ul className="mt-3 space-y-1.5 text-[16px] text-[#334155]">
              {Object.entries(audit.orphan_checks || {}).map(([k, v]: [string, any]) => (
                <li key={k} className="flex justify-between rounded bg-[#FAF9F6] px-3 py-1.5 font-mono">
                  <span>{k}</span>
                  <span className={v === 0 ? "text-[#047857]" : "text-rose-400"}>{v}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-lg border border-[#E6E4DD] bg-white p-4">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#047857]" />
              <h3 className="text-[16px] font-semibold text-[#0F172A]">Operational Security Controls</h3>
            </div>
            <ul className="mt-3 space-y-1.5 text-[16px] text-[#334155]">
              {Object.entries(audit.security_controls || {}).map(([k, v]: [string, any]) => (
                <li key={k} className="flex justify-between rounded bg-[#FAF9F6] px-3 py-1.5 font-mono">
                  <span>{k}</span>
                  <span className="text-[#0052CC]">{String(v)}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}

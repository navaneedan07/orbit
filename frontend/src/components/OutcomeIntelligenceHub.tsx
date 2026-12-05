"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Cpu,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { api } from "@/lib/api";
import { StatusPill } from "./ui";

function Card({
  title,
  subtitle,
  right,
  children,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="stripe-card p-6">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-[#E6E4DD] pb-3.5">
        <div>
          <h3 className="text-[16px] font-semibold tracking-tight text-[#0F172A]">{title}</h3>
          {subtitle ? <p className="mt-1 text-[16px] text-[#334155]">{subtitle}</p> : null}
        </div>
        {right ? <div>{right}</div> : null}
      </div>
      {children}
    </section>
  );
}

function MetricCard({
  label,
  value,
  sub,
  accent = "default",
}: {
  label: string;
  value: string | number;
  sub?: string;
  accent?: "default" | "emerald" | "amber";
}) {
  const valCls =
    accent === "emerald"
      ? "text-[#0052CC]"
      : accent === "amber"
      ? "text-[#D97706]"
      : "text-[#0F172A]";
  return (
    <div className="stripe-card p-5">
      <div className="text-[16px] font-semibold uppercase tracking-[0.06em] text-[#526071]">
        {label}
      </div>
      <div className={`mt-1.5 text-[34px] font-bold tracking-tight tabular-nums leading-none ${valCls}`}>{value}</div>
      {sub ? <div className="mt-2 text-[16px] text-[#334155]">{sub}</div> : null}
    </div>
  );
}

const CURRENCY_SYMBOLS: Record<string, string> = {
  INR: "₹",
  USD: "$",
  EUR: "€",
  GBP: "£",
};

const ECOMMERCE_DEMO_PRD = `- User Authentication & RBAC: Email/password + JWT authentication with customer and admin roles, password hashing, and session revocation.
- Product Catalog & Search: CRUD catalog for products, categories, SKU inventory counts, and filtered pagination search.
- Shopping Cart & Discount Codes: Persistent shopping cart with quantity validation, subtotal calculation, and promo/coupon validation.
- Payment Gateway Integration: Idempotent Stripe/Razorpay checkout webhook integration with signature verification and retry-safe order state updates.
- Order & Inventory Management: Atomic order placement, stock decrement, order status tracking, and invoice generation.
- Performance & Caching: Redis caching for hot product listings and indexed database queries under 150ms p95 latency.
- Automated Verification & Security Hardening: Pytest integration suite, negative authorization tests, and input sanitization.`;

export type HubSection =
  | "create"
  | "intelligence"
  | "tasks"
  | "graph"
  | "scenarios"
  | "execution"
  | "outcome";

function formatLocal(usd: number, currency: string, rateToUsd: number): string {
  const sym = CURRENCY_SYMBOLS[currency] || "$";
  const local = rateToUsd > 0 ? usd / rateToUsd : usd;
  if (currency === "INR") {
    return `${sym}${local.toFixed(2)}`;
  }
  return `${sym}${local.toFixed(4)}`;
}

export function OutcomeIntelligenceHub({
  initialSection = "create",
  selectedProjectId,
  onSelectProjectId,
  onNotify,
}: {
  initialSection?: HubSection;
  selectedProjectId: string | null;
  onSelectProjectId: (id: string | null) => void;
  onNotify: (msg: string, isErr?: boolean) => void;
}) {
  const [section, setSection] = useState<HubSection>(initialSection);
  useEffect(() => {
    setSection(initialSection);
  }, [initialSection]);

  const [projects, setProjects] = useState<any[]>([]);
  const [intelligenceData, setIntelligenceData] = useState<any | null>(null);
  const [tasksData, setTasksData] = useState<any | null>(null);
  const [scenariosData, setScenariosData] = useState<any | null>(null);
  const [fallbackLeaderboard, setFallbackLeaderboard] = useState<any[] | null>(null);
  const [executionData, setExecutionData] = useState<any | null>(null);
  const [outcomeData, setOutcomeData] = useState<any | null>(null);
  const [selectedTaskNode, setSelectedTaskNode] = useState<any | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Project Creation / Import form state
  const [projName, setProjName] = useState("E-Commerce SaaS Application");
  const [repoUrl, setRepoUrl] = useState("");
  const [description, setDescription] = useState(
    "Multi-tenant e-commerce SaaS platform with catalog, cart, checkout, payment webhooks, and admin analytics."
  );
  const [prdText, setPrdText] = useState(ECOMMERCE_DEMO_PRD);
  const [constraintsText, setConstraintsText] = useState(
    "Strict budget cap, independent code verification, Dockerized pytest suite, no plaintext secrets"
  );
  const [stackText, setStackText] = useState("Python, FastAPI, PostgreSQL, Redis, Next.js, Docker");
  const [deadlineDays, setDeadlineDays] = useState(7);
  const [budgetAmount, setBudgetAmount] = useState(5000);
  const [currency, setCurrency] = useState<"INR" | "USD" | "EUR" | "GBP">("INR");
  const [uploadedFiles, setUploadedFiles] = useState<{ path: string; content: string }[]>([]);

  // Optimizer controls
  const [optBudget, setOptBudget] = useState<number>(5000);
  const [optCurrency, setOptCurrency] = useState<"INR" | "USD" | "EUR" | "GBP">("INR");
  const [optDeadline, setOptDeadline] = useState<number>(7);
  const [onlyConfigured, setOnlyConfigured] = useState<boolean>(true);

  // Execution & Replan controls
  const [execMode, setExecMode] = useState<"live" | "demo">("live");
  const [simFailure, setSimFailure] = useState<boolean>(false);
  const [costMultiplier, setCostMultiplier] = useState<number>(1.0);
  const [replanBudgetInput, setReplanBudgetInput] = useState<string>("");

  // Editable tasks state
  const [editableTasks, setEditableTasks] = useState<any[]>([]);
  const [isEditingTasks, setIsEditingTasks] = useState(false);

  const loadProjects = useCallback(async () => {
    try {
      const res = await api.listProjects(30, 0);
      const list = res.projects || [];
      setProjects(list);
      if (!selectedProjectId && list.length > 0) {
        onSelectProjectId(list[0].id);
      }
    } catch (err: any) {
      onNotify(`Failed to load projects: ${err.message}`, true);
    }
  }, [selectedProjectId, onSelectProjectId, onNotify]);

  const loadProjectDetails = useCallback(
    async (pid: string) => {
      try {
        const [intel, tks, scen, exec] = await Promise.all([
          api.getProjectIntelligence(pid),
          api.getProjectTasks(pid),
          api.getProjectScenarios(pid),
          api.getProjectExecution(pid),
        ]);
        setIntelligenceData(intel);
        setTasksData(tks);
        setEditableTasks(tks.tasks || []);
        setScenariosData(scen);
        setExecutionData(exec);

        if (intel?.project) {
          setOptBudget(intel.project.total_budget_amount);
          setOptCurrency(intel.project.currency);
          setOptDeadline(intel.project.deadline_days);
        }

        if (exec?.active_plan) {
          try {
            const out = await api.getProjectOutcome(pid, false);
            setOutcomeData(out);
          } catch {
            setOutcomeData(null);
          }
        } else {
          setOutcomeData(null);
        }
      } catch (err: any) {
        onNotify(`Failed to load project state: ${err.message}`, true);
      }
    },
    [onNotify]
  );

  useEffect(() => {
    loadProjects();
    api
      .getLeaderboard(false)
      .then((res) => setFallbackLeaderboard(res?.leaderboard || []))
      .catch(() => setFallbackLeaderboard([]));
  }, [loadProjects]);

  useEffect(() => {
    if (selectedProjectId) {
      loadProjectDetails(selectedProjectId);
    }
  }, [selectedProjectId, loadProjectDetails]);

  const activeProject = useMemo(
    () => projects.find((p) => p.id === selectedProjectId) || intelligenceData?.project || null,
    [projects, selectedProjectId, intelligenceData]
  );

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files || []).slice(0, 25);
    const loaded: { path: string; content: string }[] = [];
    for (const f of files) {
      const content = await f.text();
      loaded.push({ path: (f as any).webkitRelativePath || f.name, content: content.slice(0, 120000) });
    }
    setUploadedFiles(loaded);
    onNotify(`Staged ${loaded.length} file(s) for controlled backend workspace import.`);
  }

  async function handleCreateAndAnalyze(e: React.FormEvent) {
    e.preventDefault();
    setBusy("Creating & analyzing project...");
    try {
      const created = await api.createProject({
        name: projName,
        repo_url: repoUrl.trim() || null,
        uploaded_files: uploadedFiles.length > 0 ? uploadedFiles : null,
        description,
        prd_text: prdText,
        technical_constraints: constraintsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        preferred_stack: stackText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        deadline_days: Number(deadlineDays),
        total_budget_amount: Number(budgetAmount),
        currency,
      });
      await api.analyzeProject(created.id);
      await api.decomposeProject(created.id);
      await api.optimizeProject(created.id, { only_configured_providers: onlyConfigured });
      await loadProjects();
      onSelectProjectId(created.id);
      await loadProjectDetails(created.id);
      setSection("intelligence");
      onNotify(
        `Project "${created.name}" analyzed, decomposed into a validated DAG, and optimized across 3 scenarios.`
      );
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleReanalyze() {
    if (!selectedProjectId) return;
    setBusy("Re-running Project Intelligence analysis...");
    try {
      await api.analyzeProject(selectedProjectId);
      await loadProjectDetails(selectedProjectId);
      onNotify("Project Intelligence Report refreshed.");
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleDecompose() {
    if (!selectedProjectId) return;
    setBusy("Decomposing requirements into task DAG...");
    try {
      await api.decomposeProject(selectedProjectId);
      await loadProjectDetails(selectedProjectId);
      setSection("tasks");
      onNotify("Requirements decomposed into conflict-free parallel execution waves.");
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveEditedTasks() {
    if (!selectedProjectId) return;
    setBusy("Validating DAG & saving tasks...");
    try {
      const payload = editableTasks.map((t) => ({
        task_key: t.task_key,
        title: t.title,
        description: t.description || "",
        task_category: t.task_category || "feature_development",
        difficulty: t.difficulty || undefined,
        required_capabilities: t.required_capabilities || [],
        expected_output: t.expected_output || "",
        acceptance_criteria: t.acceptance_criteria || [],
        dependencies: Array.isArray(t.dependencies)
          ? t.dependencies
          : String(t.dependencies || "")
              .split(",")
              .map((x) => x.trim())
              .filter(Boolean),
        relevant_files: Array.isArray(t.relevant_files)
          ? t.relevant_files
          : String(t.relevant_files || "")
              .split(",")
              .map((x) => x.trim())
              .filter(Boolean),
        verification_strategy: t.verification_strategy || "automated_pytest_and_independent_review",
      }));
      await api.updateProjectTasks(selectedProjectId, payload);
      setIsEditingTasks(false);
      await loadProjectDetails(selectedProjectId);
      onNotify("Task DAG validated (zero cycles, file-conflict waves assigned) and saved.");
    } catch (err: any) {
      onNotify(`Task graph validation failed: ${err.message}`, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleOptimize() {
    if (!selectedProjectId) return;
    setBusy("Computing deterministic 3-scenario optimization...");
    try {
      await api.optimizeProject(selectedProjectId, {
        total_budget_amount: Number(optBudget),
        currency: optCurrency,
        deadline_days: Number(optDeadline),
        only_configured_providers: onlyConfigured,
        include_synthetic: false,
      });
      await loadProjectDetails(selectedProjectId);
      setSection("scenarios");
      onNotify("Generated Budget Optimized, Balanced, and Quality Optimized scenarios from real benchmark data.");
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleApprovePlan(planId: string, scenarioType: string) {
    if (!selectedProjectId) return;
    setBusy(`Approving ${scenarioType} execution plan...`);
    try {
      await api.approveProjectPlan(selectedProjectId, planId);
      await loadProjectDetails(selectedProjectId);
      setSection("execution");
      onNotify(`Approved ${scenarioType.replace("_", " ")} plan. Ready for verified execution.`);
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleExecuteStep() {
    if (!selectedProjectId) return;
    setBusy(`Executing next ready task (${execMode} mode) with independent verification...`);
    try {
      const res = await api.executeProject(selectedProjectId, {
        execution_mode: execMode,
        simulate_failure: simFailure,
        cost_multiplier: Number(costMultiplier),
      });
      await loadProjectDetails(selectedProjectId);
      if (res.replan_triggered) {
        onNotify(
          `Adaptive replanning triggered after ${res.task_key}! Review and approve/reject the revised plan before continuing.`,
          false
        );
      } else if (res.status === "blocked") {
        onNotify(
          `Hard budget cap enforced: execution halted before ${res.task_key} to avoid exceeding budget.`,
          true
        );
      } else {
        onNotify(
          `Task ${res.task_key || ""} finished (${res.task_status || res.status}). Verified independently by ${res.verifier_model_id || "verifier"}.`
        );
      }
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleDecideReplan(approve: boolean) {
    if (!selectedProjectId) return;
    setBusy(approve ? "Applying approved replan..." : "Rejecting proposed replan...");
    try {
      const newBudget = replanBudgetInput.trim() ? Number(replanBudgetInput) : null;
      const res = await api.replanProject(selectedProjectId, {
        approve,
        new_budget_amount: approve ? newBudget : null,
        reason: approve ? "Approved by engineer in Outcome Intelligence Hub" : "Rejected by engineer",
      });
      setReplanBudgetInput("");
      await loadProjectDetails(selectedProjectId);
      onNotify(
        approve
          ? `Adaptive replan approved (Revision v${res.revision}). Execution resumed.`
          : "Proposed replan rejected. Original approved assignments kept."
      );
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  async function handleEvaluateOutcome() {
    if (!selectedProjectId) return;
    setBusy("Running independent project outcome evaluation...");
    try {
      const out = await api.getProjectOutcome(selectedProjectId, true);
      setOutcomeData(out);
      setSection("outcome");
      onNotify(`Independent outcome report generated: ${out.outcome_status.toUpperCase()}.`);
    } catch (err: any) {
      onNotify(err.message, true);
    } finally {
      setBusy(null);
    }
  }

  // Build SVG DAG positions grouped by parallel_group (wave)
  const dagLayout = useMemo(() => {
    const tasks = tasksData?.tasks || [];
    const byWave: Record<number, any[]> = {};
    tasks.forEach((t: any) => {
      const w = Number(t.parallel_group || 0);
      if (!byWave[w]) byWave[w] = [];
      byWave[w].push(t);
    });
    const waveNums = Object.keys(byWave)
      .map(Number)
      .sort((a, b) => a - b);

    const nodes: Record<string, { x: number; y: number; task: any }> = {};
    let maxRows = 1;
    waveNums.forEach((w, colIdx) => {
      const col = byWave[w];
      maxRows = Math.max(maxRows, col.length);
      col.forEach((t, rowIdx) => {
        nodes[t.task_key] = {
          x: 36 + colIdx * 230,
          y: 52 + rowIdx * 102,
          task: t,
        };
      });
    });

    const edges: { from: string; to: string; x1: number; y1: number; x2: number; y2: number }[] = [];
    tasks.forEach((t: any) => {
      const dst = nodes[t.task_key];
      if (!dst) return;
      (t.dependencies || []).forEach((depKey: string) => {
        const src = nodes[depKey];
        if (src) {
          edges.push({
            from: depKey,
            to: t.task_key,
            x1: src.x + 186,
            y1: src.y + 34,
            x2: dst.x,
            y2: dst.y + 34,
          });
        }
      });
    });

    return {
      waveNums,
      nodes: Object.values(nodes),
      edges,
      width: Math.max(760, waveNums.length * 235 + 60),
      height: Math.max(260, maxRows * 108 + 70),
    };
  }, [tasksData]);

  const intel = intelligenceData?.intelligence;
  const requirements = intelligenceData?.requirements || [];
  const tasks = tasksData?.tasks || [];
  const scenarios = scenariosData?.scenarios || [];
  const leaderboard =
    scenariosData?.empirical_leaderboard?.leaderboard && scenariosData.empirical_leaderboard.leaderboard.length > 0
      ? scenariosData.empirical_leaderboard.leaderboard
      : fallbackLeaderboard || [];
  const leaderboardLoading = scenariosData === null && fallbackLeaderboard === null;
  const activePlan = executionData?.active_plan;
  const events = executionData?.events || [];

  const curCode = activeProject?.currency || "INR";
  const curRate = activeProject?.exchange_rate_to_usd || 1 / 85;

  const SUBTABS: { id: HubSection; label: string }[] = [
    { id: "create", label: "1. Import" },
    { id: "intelligence", label: "2. Intelligence" },
    { id: "tasks", label: "3. Tasks" },
    { id: "graph", label: "4. Dependency DAG" },
    { id: "scenarios", label: "5. Budget & Plans" },
    { id: "execution", label: "6. Execution" },
    { id: "outcome", label: "7. Outcome Report" },
  ];

  return (
    <div className="space-y-5">
      {/* Header & Active Project Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E6E4DD] bg-white p-4">
        <div>
          <h2 className="text-[26px] font-semibold text-[#0F172A]">
            Outcome Intelligence Engine &amp; Budget Optimizer
          </h2>
          <p className="text-[16px] text-[#334155]">
            We optimize which combination of AI capabilities successfully builds your project within budget — grounded in real measured benchmarks.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Select Project"
            value={selectedProjectId || ""}
            onChange={(e) => onSelectProjectId(e.target.value || null)}
            className="rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A]"
          >
            <option value="">-- Select or Create Project --</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({CURRENCY_SYMBOLS[p.currency] || "$"}
                {Number(p.total_budget_amount).toLocaleString()} · {p.status})
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => {
              setSection("create");
            }}
            className="inline-flex items-center gap-1.5 rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-medium text-white hover:bg-[#003E99]"
          >
            <Plus className="h-3.5 w-3.5" /> New Project
          </button>
        </div>
      </div>

      {/* Sub-navigation bar — single crisp aligned row */}
      <div className="flex items-center gap-2 overflow-x-auto border-b border-[#E6E4DD] pb-3">
        {SUBTABS.map((tab) => {
          const active = section === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSection(tab.id)}
              className={`shrink-0 whitespace-nowrap rounded-lg px-3.5 py-2 text-[14px] font-semibold transition ${
                active
                  ? "bg-[#EBF3FF] text-[#0052CC] ring-1 ring-[#0052CC]/30"
                  : "bg-white text-[#334155] border border-[#E6E4DD] hover:bg-[#F3F1EC] hover:text-[#0F172A]"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {busy && (
        <div className="flex items-center gap-2 rounded border border-[#C6E6D7] bg-[#E7F7F0] px-4 py-2.5 text-[16px] text-[#047857]">
          <RefreshCw className="h-3.5 w-3.5 animate-spin" />
          <span>{busy}</span>
        </div>
      )}

      {/* ============================================================
          SCREEN 1: PROJECT CREATION & CONTROLLED IMPORT
      ============================================================ */}
      {section === "create" && (
        <Card
          title="1. Project Creation & Controlled Workspace Import"
          subtitle="Provide a GitHub repo URL, upload project files into a confined backend workspace, or supply a greenfield PRD + budget."
          right={
            <button
              type="button"
              onClick={() => {
                setProjName("E-Commerce SaaS Application");
                setRepoUrl("");
                setDescription(
                  "Multi-tenant e-commerce SaaS platform with user auth, catalog, shopping cart, Stripe/Razorpay webhooks, and order management."
                );
                setPrdText(ECOMMERCE_DEMO_PRD);
                setConstraintsText(
                  "Hard ₹5,000 budget cap, 7-day deadline, independent verification, zero regressions"
                );
                setStackText("Python, FastAPI, PostgreSQL, Redis, Next.js, Docker");
                setDeadlineDays(7);
                setBudgetAmount(5000);
                setCurrency("INR");
                onNotify("Loaded ₹5,000 / 7-day E-Commerce SaaS reference specification.");
              }}
              className="inline-flex items-center gap-1 rounded border border-[#C6E6D7] bg-[#E7F7F0] px-2.5 py-1 text-[16px] text-[#0052CC] hover:bg-[#E7F7F0]"
            >
              <Sparkles className="h-3.5 w-3.5" /> Load ₹5,000 E-Commerce Demo
            </button>
          }
        >
          <form onSubmit={handleCreateAndAnalyze} className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-[16px] text-[#334155]">Project Name</label>
              <input
                value={projName}
                onChange={(e) => setProjName(e.target.value)}
                required
                className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
              />
            </div>
            <div>
              <label className="mb-1 block text-[16px] text-[#334155]">
                GitHub Repository URL (optional — leave blank for greenfield or file import)
              </label>
              <input
                value={repoUrl}
                onChange={(e) => setRepoUrl(e.target.value)}
                placeholder="https://github.com/pallets/click"
                className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
              />
            </div>

            <div className="md:col-span-2">
              <label className="mb-1 block text-[16px] text-[#334155]">Project Description</label>
              <textarea
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
              />
            </div>

            <div className="md:col-span-2">
              <label className="mb-1 block text-[16px] text-[#334155]">
                Product Requirements Document (PRD) — bullet points or numbered requirements
              </label>
              <textarea
                rows={6}
                value={prdText}
                onChange={(e) => setPrdText(e.target.value)}
                className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 font-mono text-[16px] text-[#0F172A]"
              />
            </div>

            <div>
              <label className="mb-1 block text-[16px] text-[#334155]">Preferred Technology Stack (comma-separated)</label>
              <input
                value={stackText}
                onChange={(e) => setStackText(e.target.value)}
                className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
              />
            </div>
            <div>
              <label className="mb-1 block text-[16px] text-[#334155]">Technical Constraints (comma-separated)</label>
              <input
                value={constraintsText}
                onChange={(e) => setConstraintsText(e.target.value)}
                className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
              />
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="mb-1 block text-[16px] text-[#334155]">AI Budget</label>
                <input
                  type="number"
                  step="any"
                  min={0.001}
                  value={budgetAmount}
                  onChange={(e) => setBudgetAmount(Number(e.target.value))}
                  className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
                />
              </div>
              <div>
                <label className="mb-1 block text-[16px] text-[#334155]">Currency</label>
                <select
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value as any)}
                  className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
                >
                  <option value="INR">INR (₹)</option>
                  <option value="USD">USD ($)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="GBP">GBP (£)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[16px] text-[#334155]">Deadline (days)</label>
                <input
                  type="number"
                  min={1}
                  max={365}
                  value={deadlineDays}
                  onChange={(e) => setDeadlineDays(Number(e.target.value))}
                  className="w-full rounded border border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#0F172A]"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[16px] text-[#334155]">
                Controlled Local File Import (sandboxed under backend data/imports — never exposes host paths)
              </label>
              <label className="flex cursor-pointer items-center justify-between rounded border border-dashed border-[#D1CEC5] bg-white px-3 py-2 text-[16px] text-[#334155] hover:border-emerald-600">
                <span className="inline-flex items-center gap-2">
                  <Upload className="h-3.5 w-3.5" />
                  {uploadedFiles.length > 0
                    ? `${uploadedFiles.length} file(s) staged for import`
                    : "Click to upload source files (.py, .ts, .json, .md)"}
                </span>
                <input type="file" multiple className="hidden" onChange={handleFileUpload} />
              </label>
            </div>

            <div className="flex items-center justify-between border-t border-[#E6E4DD] pt-3 md:col-span-2">
              <label className="inline-flex items-center gap-2 text-[16px] text-[#334155]">
                <input
                  type="checkbox"
                  checked={onlyConfigured}
                  onChange={(e) => setOnlyConfigured(e.target.checked)}
                />
                Prefer live configured providers (Gemini / Groq) when optimizing
              </label>
              <button
                type="submit"
                disabled={Boolean(busy)}
                className="inline-flex items-center gap-2 rounded bg-[#0052CC] px-4 py-2 text-[16px] font-semibold text-white hover:bg-[#003E99] disabled:opacity-50"
              >
                <Cpu className="h-4 w-4" /> Analyze, Decompose &amp; Optimize Project
              </button>
            </div>
          </form>
        </Card>
      )}

      {/* ============================================================
          SCREEN 2: PROJECT INTELLIGENCE REPORT
      ============================================================ */}
      {section === "intelligence" && (
        <div className="space-y-4">
          {!intel ? (
            <Card title="Project Intelligence Report">
              <p className="text-[16px] text-[#334155]">Select or create a project first to generate a Project Intelligence Report.</p>
            </Card>
          ) : (
            <>
              {(intel.prompt_injection_warnings || []).length > 0 && (
                <div className="rounded-lg border border-[#F0D7A7] bg-[#FDF6EA] p-4">
                  <div className="flex items-center gap-2 text-[16px] font-semibold text-[#B45309]">
                    <ShieldAlert className="h-4 w-4" /> Prompt-Injection / Untrusted Directive Warnings ({intel.prompt_injection_warnings.length})
                  </div>
                  <p className="mt-1 text-[16px] text-[#334155]">
                    ORBIT detected and sanitized potentially adversarial instructions inside untrusted project/repository text:
                  </p>
                  <ul className="mt-2 space-y-1 text-[16px] text-[#0F172A]">
                    {intel.prompt_injection_warnings.map((w: any, i: number) => (
                      <li key={i} className="font-mono">
                        [{w.severity.toUpperCase()}] {w.kind} in {w.source}: &quot;{w.excerpt}&quot;
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <MetricCard
                  label="Budget Cap"
                  value={`${CURRENCY_SYMBOLS[curCode] || "$"}${Number(activeProject?.total_budget_amount || 0).toLocaleString()}`}
                  sub={`$${Number(activeProject?.total_budget_usd || 0).toFixed(2)} USD · ${activeProject?.deadline_days}d`}
                  accent="emerald"
                />
                <MetricCard
                  label="Requirements Extracted"
                  value={requirements.length}
                  sub={`${(intel.missing_functionality || []).length} to implement`}
                />
                <MetricCard
                  label="Source & Test Files"
                  value={`${intel.directory_structure?.source_files_count ?? 0} / ${intel.directory_structure?.test_files_count ?? 0}`}
                  sub={`${Number(intel.directory_structure?.total_loc || 0).toLocaleString()} LOC`}
                />
                <MetricCard
                  label="Tech Debt Signals"
                  value={(intel.tech_debt_indicators || []).length}
                  sub={`${(intel.frameworks || []).length} frameworks detected`}
                  accent={(intel.tech_debt_indicators || []).length > 3 ? "amber" : "default"}
                />
              </div>

              <Card
                title="Architecture & Codebase Intelligence Summary"
                right={
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={handleReanalyze}
                      className="rounded border border-[#D1CEC5] bg-white px-2.5 py-1 text-[16px] text-[#0F172A] hover:bg-[#F3F1EC]"
                    >
                      Re-Analyze
                    </button>
                    <button
                      type="button"
                      onClick={handleDecompose}
                      className="rounded bg-[#0052CC] px-2.5 py-1 text-[16px] font-medium text-white hover:bg-[#003E99]"
                    >
                      Decompose Tasks →
                    </button>
                  </div>
                }
              >
                <p className="text-[16px] text-[#0F172A]">{intel.architecture_summary}</p>
                <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                    <div className="text-[16px] font-semibold uppercase tracking-wider text-[#334155]">Languages &amp; Frameworks</div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {Object.entries(intel.languages || {}).map(([lang, meta]: [string, any]) => (
                        <span key={lang} className="rounded bg-[#F3F1EC] px-2 py-0.5 text-[16px] text-[#0F172A]">
                          {lang} ({meta.files}f)
                        </span>
                      ))}
                      {(intel.frameworks || []).map((fw: string) => (
                        <span key={fw} className="rounded bg-[#E7F7F0] px-2 py-0.5 text-[16px] text-[#0052CC] ring-1 ring-[#C6E6D7]">
                          {fw}
                        </span>
                      ))}
                    </div>
                  </div>
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                    <div className="text-[16px] font-semibold uppercase tracking-wider text-[#334155]">Build, Deploy &amp; Tests</div>
                    <div className="mt-2 space-y-1 text-[16px] text-[#334155]">
                      <div>Test command: <code className="text-[#0052CC]">{intel.existing_tests?.test_command || "pytest"}</code></div>
                      <div>Configs: {(intel.build_deploy_config || []).join(", ") || "None detected (greenfield)"}</div>
                    </div>
                  </div>
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                    <div className="text-[16px] font-semibold uppercase tracking-wider text-[#334155]">Tech Debt Indicators</div>
                    <ul className="mt-2 space-y-1 text-[16px] text-[#334155]">
                      {(intel.tech_debt_indicators || []).slice(0, 4).map((d: any, idx: number) => (
                        <li key={idx}>
                          <span className="font-mono text-[#B45309]">[{d.severity}]</span> {d.detail}
                        </li>
                      ))}
                      {(intel.tech_debt_indicators || []).length === 0 && (
                        <li className="text-[#047857]">No high-risk static debt detected.</li>
                      )}
                    </ul>
                  </div>
                </div>
              </Card>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <Card title="Existing Functionality Detected">
                  {(intel.existing_functionality || []).length === 0 ? (
                    <p className="text-[16px] text-[#334155]">Greenfield project — all features will be implemented from specification.</p>
                  ) : (
                    <ul className="space-y-1 text-[16px] text-[#334155]">
                      {intel.existing_functionality.slice(0, 12).map((item: string, i: number) => (
                        <li key={i} className="font-mono text-[16px]">{item}</li>
                      ))}
                    </ul>
                  )}
                </Card>
                <Card title="Missing / Target Functionality">
                  <ul className="space-y-1.5 text-[16px] text-[#334155]">
                    {(intel.missing_functionality || []).map((m: any, i: number) => (
                      <li key={i} className="flex items-center justify-between gap-2 rounded bg-[#FAF9F6] px-2.5 py-1.5">
                        <span><strong className="text-[#0052CC]">{m.req_code}</strong> {m.title}</span>
                        <StatusPill status={m.status === "partially_present" ? "pending" : "failed"} label={m.status} />
                      </li>
                    ))}
                  </ul>
                </Card>
              </div>
            </>
          )}
        </div>
      )}

      {/* ============================================================
          SCREEN 3: REQUIREMENTS & EDITABLE TASK DECOMPOSITION
      ============================================================ */}
      {section === "tasks" && (
        <div className="space-y-4">
          <Card
            title="Requirements Extracted from PRD"
            subtitle={`${requirements.length} structured requirements tracked through verification and final outcome reporting.`}
          >
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {requirements.map((r: any) => (
                <div key={r.id} className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[16px] font-semibold text-[#0052CC]">{r.req_code}</span>
                    <StatusPill status={r.priority === "must_have" ? "verified" : "pending"} label={r.priority} />
                  </div>
                  <div className="mt-1 text-[16px] font-medium text-[#0F172A]">{r.title}</div>
                  <p className="mt-0.5 text-[16px] text-[#334155]">{r.description}</p>
                </div>
              ))}
            </div>
          </Card>

          <Card
            title="Engineering Task Graph (Inspect & Edit Before Optimization)"
            subtitle="Edit task types, dependencies, or target files. ORBIT automatically validates acyclicity and file-conflict-free parallel waves."
            right={
              <div className="flex gap-2">
                {!isEditingTasks ? (
                  <button
                    type="button"
                    onClick={() => setIsEditingTasks(true)}
                    className="rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A] hover:bg-[#F3F1EC]"
                  >
                    Edit Task DAG
                  </button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setEditableTasks([
                          ...editableTasks,
                          {
                            task_key: `T-${String(editableTasks.length + 1).padStart(2, "0")}`,
                            title: "New engineering task",
                            description: "Custom task added before optimization.",
                            task_category: "feature_development",
                            dependencies: [],
                            relevant_files: [`backend/app/custom_${editableTasks.length + 1}.py`],
                            acceptance_criteria: ["Passes automated tests"],
                          },
                        ]);
                      }}
                      className="inline-flex items-center gap-1 rounded border border-[#D1CEC5] px-2.5 py-1.5 text-[16px] text-[#0F172A]"
                    >
                      <Plus className="h-3.5 w-3.5" /> Add Task
                    </button>
                    <button
                      type="button"
                      onClick={handleSaveEditedTasks}
                      className="rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-medium text-white hover:bg-[#003E99]"
                    >
                      Validate &amp; Save DAG
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setIsEditingTasks(false);
                        setEditableTasks(tasks);
                      }}
                      className="rounded border border-[#D1CEC5] px-2.5 py-1.5 text-[16px] text-[#334155]"
                    >
                      Cancel
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => setSection("scenarios")}
                  className="rounded bg-[#EBF3FF] px-3 py-1.5 text-[16px] font-medium text-[#0052CC] ring-1 ring-[#0052CC]/30"
                >
                  Optimize Budget →
                </button>
              </div>
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-[16px]">
                <thead className="border-b border-[#E6E4DD] text-[16px] uppercase text-[#526071]">
                  <tr>
                    <th className="py-2 pr-3">Key</th>
                    <th className="py-2 pr-3">Wave</th>
                    <th className="py-2 pr-3">Task &amp; Files</th>
                    <th className="py-2 pr-3">Category</th>
                    <th className="py-2 pr-3">Complexity / Risk</th>
                    <th className="py-2 pr-3">Dependencies</th>
                    <th className="py-2 pr-3">Status</th>
                    {isEditingTasks && <th className="py-2">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E6E4DD]">
                  {(isEditingTasks ? editableTasks : tasks).map((t: any, idx: number) => (
                    <tr key={t.task_key + idx} className="align-top">
                      <td className="py-2.5 pr-3 font-mono font-semibold text-[#0052CC]">{t.task_key}</td>
                      <td className="py-2.5 pr-3 font-mono text-[#334155]">W{t.parallel_group ?? 0}</td>
                      <td className="py-2.5 pr-3">
                        {isEditingTasks ? (
                          <div className="space-y-1">
                            <input
                              value={t.title}
                              onChange={(e) => {
                                const copy = [...editableTasks];
                                copy[idx] = { ...copy[idx], title: e.target.value };
                                setEditableTasks(copy);
                              }}
                              className="w-full rounded border border-[#D1CEC5] bg-white px-2 py-1 text-[16px]"
                            />
                            <input
                              value={(t.relevant_files || []).join(", ")}
                              onChange={(e) => {
                                const copy = [...editableTasks];
                                copy[idx] = {
                                  ...copy[idx],
                                  relevant_files: e.target.value.split(",").map((s) => s.trim()).filter(Boolean),
                                };
                                setEditableTasks(copy);
                              }}
                              placeholder="file1.py, file2.py"
                              className="w-full rounded border border-[#E6E4DD] bg-white px-2 py-0.5 font-mono text-[16px] text-[#334155]"
                            />
                          </div>
                        ) : (
                          <>
                            <div className="font-medium text-[#0F172A]">{t.title}</div>
                            <div className="mt-0.5 font-mono text-[16px] text-[#526071]">
                              {(t.relevant_files || []).join(", ")}
                            </div>
                          </>
                        )}
                      </td>
                      <td className="py-2.5 pr-3">
                        {isEditingTasks ? (
                          <select
                            value={t.task_category}
                            onChange={(e) => {
                              const copy = [...editableTasks];
                              copy[idx] = { ...copy[idx], task_category: e.target.value };
                              setEditableTasks(copy);
                            }}
                            className="rounded border border-[#D1CEC5] bg-white px-2 py-1 text-[16px]"
                          >
                            {[
                              "feature_development",
                              "bug_fixing",
                              "refactoring",
                              "testing",
                              "documentation",
                              "security_improvements",
                              "performance_optimization",
                              "integration_work",
                            ].map((c) => (
                              <option key={c} value={c}>{c}</option>
                            ))}
                          </select>
                        ) : (
                          <span className="rounded bg-[#F3F1EC] px-2 py-0.5 text-[16px] text-[#334155]">
                            {t.task_category}
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-1.5">
                          <StatusPill
                            status={t.complexity_level === "high" ? "failed" : t.complexity_level === "medium" ? "pending" : "verified"}
                            label={`${t.complexity_level} (${Number(t.complexity_score || 0).toFixed(2)})`}
                          />
                        </div>
                        <div className="mt-1 text-[16px] text-[#526071]">
                          conf: {t.risk_profile?.confidence || "low"} · sec: {t.risk_profile?.security_sensitivity ?? 0}
                        </div>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[16px] text-[#334155]">
                        {isEditingTasks ? (
                          <input
                            value={Array.isArray(t.dependencies) ? t.dependencies.join(", ") : t.dependencies || ""}
                            onChange={(e) => {
                              const copy = [...editableTasks];
                              copy[idx] = {
                                ...copy[idx],
                                dependencies: e.target.value.split(",").map((s) => s.trim()).filter(Boolean),
                              };
                              setEditableTasks(copy);
                            }}
                            placeholder="T-01, T-02"
                            className="w-28 rounded border border-[#D1CEC5] bg-white px-2 py-1 text-[16px]"
                          />
                        ) : (
                          (t.dependencies || []).join(", ") || "—"
                        )}
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusPill status={t.status === "completed" ? "verified" : t.status} label={t.status} />
                      </td>
                      {isEditingTasks && (
                        <td className="py-2.5">
                          <button
                            type="button"
                            onClick={() => setEditableTasks(editableTasks.filter((_, i) => i !== idx))}
                            className="text-[#B91C1C] hover:text-red-300"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}

      {/* ============================================================
          SCREEN 4: INTERACTIVE TASK DEPENDENCY GRAPH
      ============================================================ */}
      {section === "graph" && (
        <div className="space-y-4">
          <Card
            title="Interactive Task Dependency Graph (Parallel Execution Waves)"
            subtitle="Tasks in the same wave column have zero dependency conflicts AND disjoint file sets so they can execute safely in parallel. Click any node to inspect its 8-factor complexity & risk evidence."
          >
            {dagLayout.nodes.length === 0 ? (
              <p className="text-[16px] text-[#334155]">Decompose a project first to visualize its dependency DAG.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-[#E6E4DD] bg-white p-3">
                <svg width={dagLayout.width} height={dagLayout.height} className="block">
                  <defs>
                    <marker id="orbit-arrow" markerWidth="8" markerHeight="8" refX="7" refY="3.5" orient="auto">
                      <polygon points="0 0, 8 3.5, 0 7" fill="#89919D" />
                    </marker>
                  </defs>

                  {/* Wave headers */}
                  {dagLayout.waveNums.map((w, colIdx) => (
                    <g key={w}>
                      <rect
                        x={24 + colIdx * 230}
                        y={8}
                        width={210}
                        height={dagLayout.height - 20}
                        rx={8}
                        fill="#FAF9F6"
                        stroke="#E6E4DD"
                        strokeDasharray="4 4"
                      />
                      <text
                        x={129 + colIdx * 230}
                        y={28}
                        textAnchor="middle"
                        fill="#0052CC"
                        fontSize={11}
                        fontFamily="monospace"
                      >
                        WAVE {w}
                      </text>
                    </g>
                  ))}

                  {/* Dependency edges */}
                  {dagLayout.edges.map((e, i) => (
                    <path
                      key={i}
                      d={`M ${e.x1} ${e.y1} C ${e.x1 + 35} ${e.y1}, ${e.x2 - 35} ${e.y2}, ${e.x2} ${e.y2}`}
                      fill="none"
                      stroke="#89919D"
                      strokeWidth={1.6}
                      markerEnd="url(#orbit-arrow)"
                    />
                  ))}

                  {/* Task nodes */}
                  {dagLayout.nodes.map(({ x, y, task }) => {
                    const isSel = selectedTaskNode?.task_key === task.task_key;
                    const strokeColor =
                      task.status === "completed"
                        ? "#047857"
                        : task.status === "failed"
                        ? "#DC2626"
                        : isSel
                        ? "#0052CC"
                        : "#CBD5E1";
                    return (
                      <g
                        key={task.task_key}
                        transform={`translate(${x}, ${y})`}
                        onClick={() => setSelectedTaskNode(task)}
                        className="cursor-pointer"
                      >
                        <rect
                          width={186}
                          height={68}
                          rx={10}
                          fill={isSel ? "#EBF3FF" : "#FFFFFF"}
                          stroke={strokeColor}
                          strokeWidth={isSel ? 2.2 : 1.5}
                        />
                        <text x={12} y={20} fill="#0052CC" fontSize={12} fontWeight="bold" fontFamily="ui-monospace, monospace">
                          {task.task_key} · {task.complexity_level.toUpperCase()}
                        </text>
                        <text x={12} y={39} fill="#0F172A" fontSize={12} fontWeight="600">
                          {String(task.title).slice(0, 22)}
                          {String(task.title).length > 22 ? "…" : ""}
                        </text>
                        <text x={12} y={56} fill="#526071" fontSize={11} fontFamily="ui-monospace, monospace">
                          {task.task_category.slice(0, 22)}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            )}
          </Card>

          {selectedTaskNode && (
            <Card
              title={`Task Evidence Inspector — ${selectedTaskNode.task_key}: ${selectedTaskNode.title}`}
              subtitle={`Category: ${selectedTaskNode.task_category} -> Benchmark category: ${selectedTaskNode.benchmark_category}`}
            >
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <MetricCard label="Codebase Complexity" value={selectedTaskNode.risk_profile?.codebase_complexity ?? 0} />
                <MetricCard label="Regression Risk" value={selectedTaskNode.risk_profile?.regression_risk ?? 0} />
                <MetricCard label="Security Sensitivity" value={selectedTaskNode.risk_profile?.security_sensitivity ?? 0} />
                <MetricCard label="Impl Uncertainty" value={selectedTaskNode.risk_profile?.implementation_uncertainty ?? 0} />
              </div>
              <div className="mt-3 rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px] text-[#334155]">
                <div className="font-semibold text-[#0F172A]">Evidence &amp; Confidence ({selectedTaskNode.risk_profile?.confidence})</div>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-[#334155]">
                  {(selectedTaskNode.risk_profile?.evidence || []).map((ev: string, i: number) => (
                    <li key={i}>{ev}</li>
                  ))}
                </ul>
              </div>
            </Card>
          )}
        </div>
      )}

      {/* ============================================================
          SCREEN 5: BUDGET CONTROLS, MODEL EVIDENCE & 3 SCENARIOS
      ============================================================ */}
      {section === "scenarios" && (
        <div className="space-y-4">
          {/* Budget & Constraint Controls */}
          <Card
            title="Budget & Optimization Controls"
            subtitle="Deterministic constrained optimizer consuming ONLY real measured benchmark runs (synthetic runs excluded)."
          >
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label className="mb-1 block text-[16px] text-[#334155]">Total AI Budget</label>
                <input
                  type="number"
                  step="any"
                  min={0.0001}
                  value={optBudget}
                  onChange={(e) => setOptBudget(Number(e.target.value))}
                  className="w-36 rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A]"
                />
              </div>
              <div>
                <label className="mb-1 block text-[16px] text-[#334155]">Currency</label>
                <select
                  value={optCurrency}
                  onChange={(e) => setOptCurrency(e.target.value as any)}
                  className="rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A]"
                >
                  <option value="INR">INR (₹)</option>
                  <option value="USD">USD ($)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="GBP">GBP (£)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block text-[16px] text-[#334155]">Deadline (days)</label>
                <input
                  type="number"
                  min={1}
                  value={optDeadline}
                  onChange={(e) => setOptDeadline(Number(e.target.value))}
                  className="w-24 rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A]"
                />
              </div>
              <label className="inline-flex items-center gap-2 pb-1.5 text-[16px] text-[#334155]">
                <input
                  type="checkbox"
                  checked={onlyConfigured}
                  onChange={(e) => setOnlyConfigured(e.target.checked)}
                />
                Configured live providers only
              </label>
              <button
                type="button"
                onClick={handleOptimize}
                disabled={Boolean(busy)}
                className="rounded bg-[#0052CC] px-4 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99]"
              >
                Re-Compute 3 Scenarios
              </button>
            </div>
          </Card>

          {/* Real Model Performance Evidence Panel */}
          <Card
            title="Real Empirical Model Performance Evidence (Consumed by Optimizer)"
            subtitle="Zero fabricated scores: shows actual measured benchmark runs stored in ORBIT's database."
          >
            {leaderboardLoading ? (
              <div className="rounded-lg border border-[#E6E4DD] bg-[#FAF9F6] p-4 text-[16px] text-[#334155]">
                Loading measured empirical benchmark evidence from SQLite...
              </div>
            ) : leaderboard.length === 0 ? (
              <div className="rounded-lg border border-[#F0D7A7] bg-[#FDF6EA] p-4 text-[16px] text-[#B45309]">
                <strong>COLD-START MODE:</strong> Zero real benchmark runs recorded yet. Optimizer is using conservative priors and published token pricing until benchmarks are run.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[16px]">
                  <thead className="border-b border-[#E6E4DD] text-[16px] uppercase text-[#526071]">
                    <tr>
                      <th className="py-2 pr-3">Model</th>
                      <th className="py-2 pr-3">Valid Runs</th>
                      <th className="py-2 pr-3">Completion Rate</th>
                      <th className="py-2 pr-3">Avg Test Pass</th>
                      <th className="py-2 pr-3">Avg Cost / Success</th>
                      <th className="py-2 pr-3">Avg Duration</th>
                      <th className="py-2">Regressions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E6E4DD]">
                    {leaderboard.map((row: any) => (
                      <tr key={row.model_id}>
                        <td className="py-2 pr-3 font-mono text-[#0052CC]">{row.display_name}</td>
                        <td className="py-2 pr-3">{row.valid_runs}</td>
                        <td className="py-2 pr-3 font-semibold text-[#0F172A]">
                          {row.task_completion_rate != null ? `${(row.task_completion_rate * 100).toFixed(1)}%` : "N/A"}
                        </td>
                        <td className="py-2 pr-3">
                          {row.avg_test_pass_rate != null ? `${(row.avg_test_pass_rate * 100).toFixed(1)}%` : "N/A"}
                        </td>
                        <td className="py-2 pr-3 font-mono">
                          {row.avg_cost_per_success_usd != null ? `$${row.avg_cost_per_success_usd.toFixed(6)}` : "N/A"}
                        </td>
                        <td className="py-2 pr-3">{row.avg_duration_sec ?? "—"}s</td>
                        <td className="py-2">{row.regression_rate != null ? `${(row.regression_rate * 100).toFixed(0)}%` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Stripe-Style Visual Budget Allocation Strip */}
          {scenarios.length > 0 && (() => {
            const featured = scenarios.find((s: any) => s.plan_approved) || scenarios.find((s: any) => s.scenario_type === "balanced") || scenarios[0];
            const totalCapUsd = Math.max(
              0.0001,
              Number(featured.projected_cost_usd || 0) +
                Number(featured.verification_reserve_usd || 0) +
                Math.max(0, Number(featured.remaining_budget_usd || 0))
            );
            const spendPct = Math.min(100, Math.max(4, (Number(featured.projected_cost_usd || 0) / totalCapUsd) * 100));
            const reservePct = Math.min(100 - spendPct, Math.max(4, (Number(featured.verification_reserve_usd || 0) / totalCapUsd) * 100));
            const headroomPct = Math.max(0, 100 - spendPct - reservePct);
            return (
              <Card
                title="Budget Allocation Envelope"
                subtitle={`Active comparison baseline: ${featured.scenario_type.replace("_", " ")} plan vs. hard budget cap (${CURRENCY_SYMBOLS[curCode] || "$"}${Number(optBudget).toLocaleString()} ${curCode})`}
                right={
                  <span className="font-mono text-[16px] font-semibold text-[#047857]">
                    Hard Cap Enforced
                  </span>
                }
              >
                <div className="h-3.5 w-full overflow-hidden rounded-full bg-[#E6E4DD] flex">
                  <div className="h-full bg-[#0052CC] transition-all" style={{ width: `${spendPct}%` }} title="Projected AI Spend" />
                  <div className="h-full bg-[#047857] transition-all" style={{ width: `${reservePct}%` }} title="Verification Reserve" />
                  <div className="h-full bg-[#E6E4DD] transition-all" style={{ width: `${headroomPct}%` }} title="Remaining Budget Headroom" />
                </div>
                <div className="mt-3 flex flex-wrap items-center justify-between gap-4 text-[16px] font-medium text-[#334155]">
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#0052CC]" />
                    Projected AI Spend: <strong className="font-mono text-[#0F172A]">${Number(featured.projected_cost_usd || 0).toFixed(5)}</strong>
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#047857]" />
                    Verification Reserve: <strong className="font-mono text-[#0F172A]">${Number(featured.verification_reserve_usd || 0).toFixed(5)}</strong>
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#CBD5E1]" />
                    Remaining Headroom: <strong className="font-mono text-[#0F172A]">${Number(featured.remaining_budget_usd || 0).toFixed(4)}</strong>
                  </span>
                </div>
              </Card>
            );
          })()}

          {/* 3-Scenario Comparison Cards */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {scenarios.map((s: any) => (
              <div
                key={s.scenario_id}
                className={`flex flex-col justify-between rounded-lg border p-4 ${
                  s.plan_approved
                    ? "border-[#0052CC] bg-[#E7F7F0]"
                    : !s.feasible
                    ? "border-[#EFCACA] bg-[#FDF0F0]"
                    : "border-[#E6E4DD] bg-white"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-[16px] font-semibold capitalize text-[#0F172A]">
                      {s.scenario_type.replace("_", " ")}
                    </h3>
                    <div className="flex gap-1.5">
                      {s.cold_start_mode && <StatusPill status="pending" label="Cold Start" />}
                      <StatusPill
                        status={s.feasible ? (s.plan_approved ? "verified" : "ok") : "failed"}
                        label={s.plan_approved ? "APPROVED" : s.feasible ? "Feasible" : "Over Budget"}
                      />
                    </div>
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-2 text-[16px]">
                    <div className="rounded bg-[#FAF9F6] p-2">
                      <div className="text-[16px] uppercase text-[#526071]">Projected Cost</div>
                      <div className="mt-0.5 font-mono text-[16px] font-semibold text-[#0052CC]">
                        {formatLocal(s.projected_cost_usd, curCode, curRate)}
                      </div>
                      <div className="font-mono text-[16px] text-[#526071]">${s.projected_cost_usd.toFixed(5)} USD</div>
                    </div>
                    <div className="rounded bg-[#FAF9F6] p-2">
                      <div className="text-[16px] uppercase text-[#526071]">Joint Completion</div>
                      <div className="mt-0.5 font-mono text-[16px] font-semibold text-[#0F172A]">
                        {(s.expected_completion_prob * 100).toFixed(1)}%
                      </div>
                      <div className="text-[16px] text-[#526071]">
                        Risk: {s.risk_level} · Conf: {s.confidence_level}
                      </div>
                    </div>
                    <div className="rounded bg-[#FAF9F6] p-2">
                      <div className="text-[16px] uppercase text-[#526071]">Reserve / Remaining</div>
                      <div className="mt-0.5 font-mono text-[16px] text-[#0F172A]">
                        ${s.verification_reserve_usd.toFixed(4)} / ${s.remaining_budget_usd.toFixed(4)}
                      </div>
                    </div>
                    <div className="rounded bg-[#FAF9F6] p-2">
                      <div className="text-[16px] uppercase text-[#526071]">Critical-Path Duration</div>
                      <div className="mt-0.5 font-mono text-[16px] text-[#0F172A]">{s.expected_duration_sec}s</div>
                    </div>
                  </div>

                  {/* Per-task assignments preview */}
                  <div className="mt-3 space-y-1">
                    <div className="text-[16px] font-semibold uppercase text-[#526071]">Model Assignments (Impl / Verifier)</div>
                    {(s.assignments || []).slice(0, 6).map((a: any) => (
                      <div
                        key={a.task_key}
                        className="flex items-center justify-between gap-2 rounded bg-[#FAF9F6] px-2 py-1 text-[16px]"
                      >
                        <span className="truncate font-mono text-[#334155]">
                          {a.task_key}: {a.selected_display_name}
                        </span>
                        <span className="shrink-0 font-mono text-[#047857]">
                          {(a.effective_completion_prob * 100).toFixed(0)}% · ${a.expected_task_cost_usd.toFixed(4)}
                        </span>
                      </div>
                    ))}
                    {(s.assignments || []).length > 6 && (
                      <div className="text-[16px] text-[#526071]">
                        +{s.assignments.length - 6} more task assignment(s)
                      </div>
                    )}
                  </div>

                  {/* Infeasibility Trade-off Suggestions */}
                  {(s.tradeoff_suggestions || []).length > 0 && (
                    <div className="mt-3 rounded border border-[#EFCACA] bg-[#FDF0F0] p-2.5 text-[16px] text-[#B91C1C]">
                      <div className="font-semibold">Budget Shortfall Trade-Offs (Hard Cap Enforced):</div>
                      <ul className="mt-1 list-disc space-y-1 pl-4">
                        {s.tradeoff_suggestions.map((tr: any, i: number) => (
                          <li key={i}>{tr.description}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Explicit Assumptions */}
                  <details className="mt-3 text-[16px] text-[#334155]">
                    <summary className="cursor-pointer hover:text-[#0F172A]">
                      Assumptions &amp; evidence ({(s.assumptions || []).length})
                    </summary>
                    <ul className="mt-1 list-disc space-y-1 pl-4">
                      {(s.assumptions || []).map((as: string, i: number) => (
                        <li key={i}>{as}</li>
                      ))}
                    </ul>
                  </details>
                </div>

                <div className="mt-4 pt-3 border-t border-[#E6E4DD]">
                  <button
                    type="button"
                    disabled={!s.plan_id || s.plan_approved || Boolean(busy)}
                    onClick={() => handleApprovePlan(s.plan_id, s.scenario_type)}
                    className={`w-full rounded py-2 text-[16px] font-semibold transition ${
                      s.plan_approved
                        ? "bg-[#E7F7F0] text-[#0052CC] cursor-default"
                        : "bg-[#0052CC] text-white hover:bg-[#003E99] disabled:opacity-40"
                    }`}
                  >
                    {s.plan_approved ? "Approved Active Plan" : `Approve ${s.scenario_type.replace("_", " ")} Plan`}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ============================================================
          SCREEN 6: EXECUTION MONITOR & APPROVAL-GATED REPLANNING
      ============================================================ */}
      {section === "execution" && (
        <div className="space-y-4">
          {!activePlan || !activePlan.approved ? (
            <Card title="Execution Plan Not Yet Approved">
              <p className="text-[16px] text-[#334155]">
                Approve one of the 3 optimization scenarios first before executing tasks.
              </p>
              <button
                type="button"
                onClick={() => setSection("scenarios")}
                className="mt-3 rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-medium text-white"
              >
                Go to 3-Scenario Comparison →
              </button>
            </Card>
          ) : (
            <>
              {/* Approval-Gated Adaptive Replanning Panel */}
              {activePlan.pending_replan && (
                <div className="rounded-lg border-2 border-[#B45309] bg-[#FDF6EA] p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-[16px] font-semibold text-[#B45309]">
                      <AlertTriangle className="h-5 w-5" />
                      Adaptive Replanning Proposal — Human Approval Required ({activePlan.pending_replan.proposal_id})
                    </div>
                    <StatusPill status="pending" label="AWAITING APPROVAL" />
                  </div>
                  <p className="text-[16px] text-[#0F172A]">
                    Execution is paused. ORBIT NEVER silently alters an approved execution plan or budget without explicit human consent.
                  </p>
                  <div className="rounded border border-[#F0D7A7] bg-[#FAF9F6] p-3 text-[16px]">
                    <div className="font-semibold text-[#B45309]">Detected Deviations:</div>
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-[#0F172A]">
                      {(activePlan.pending_replan.deviations || []).map((d: string, i: number) => (
                        <li key={i}>{d}</li>
                      ))}
                    </ul>
                    {(activePlan.pending_replan.model_changes || []).length > 0 && (
                      <div className="mt-2">
                        <div className="font-semibold text-[#0052CC]">Proposed Model Reassignments:</div>
                        {activePlan.pending_replan.model_changes.map((c: any, i: number) => (
                          <div key={i} className="mt-1 font-mono text-[16px] text-[#334155]">
                            {c.task_key}: {c.previous_model_id} → <strong className="text-[#0052CC]">{c.proposed_model_id}</strong>
                          </div>
                        ))}
                      </div>
                    )}
                    <div className="mt-2 font-mono text-[16px] text-[#334155]">
                      Remaining Budget: ${Number(activePlan.pending_replan.remaining_budget_usd || 0).toFixed(5)} ·
                      Proposed Remaining Cost: ${Number(activePlan.pending_replan.projected_remaining_cost_usd || 0).toFixed(5)} ·
                      Feasible: {activePlan.pending_replan.feasible ? "YES" : "NO"}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-end gap-3">
                    <div>
                      <label className="mb-1 block text-[16px] text-[#B45309]">
                        Optional Approved Budget Update ({curCode})
                      </label>
                      <input
                        type="number"
                        step="any"
                        placeholder="Keep current cap"
                        value={replanBudgetInput}
                        onChange={(e) => setReplanBudgetInput(e.target.value)}
                        className="w-40 rounded border border-[#F0D7A7] bg-white px-2.5 py-1.5 text-[16px] text-[#0F172A]"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDecideReplan(true)}
                      disabled={Boolean(busy)}
                      className="rounded bg-[#0052CC] px-4 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99]"
                    >
                      Approve Revised Plan
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDecideReplan(false)}
                      disabled={Boolean(busy)}
                      className="rounded border border-[#D1CEC5] bg-white px-4 py-1.5 text-[16px] font-medium text-[#0F172A] hover:bg-[#F3F1EC]"
                    >
                      Reject &amp; Keep Current Plan
                    </button>
                  </div>
                </div>
              )}

              {/* Live Budget & Plan Metrics */}
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <MetricCard
                  label="Approved Scenario"
                  value={activePlan.scenario_type.replace("_", " ")}
                  sub={`Revision v${activePlan.revision} · ${activePlan.status}`}
                  accent="emerald"
                />
                <MetricCard
                  label="Actual Spend / Cap"
                  value={`$${Number(activePlan.spent_usd || 0).toFixed(5)}`}
                  sub={`Cap $${Number(activePlan.budget_cap_usd || 0).toFixed(4)} (${formatLocal(activePlan.spent_usd || 0, curCode, curRate)})`}
                />
                <MetricCard
                  label="Remaining Budget"
                  value={`$${Number(activePlan.remaining_budget_usd || 0).toFixed(5)}`}
                  sub={`Reserve $${Number(activePlan.verification_reserve_usd || 0).toFixed(4)}`}
                />
                <MetricCard
                  label="Completed Tasks"
                  value={`${tasks.filter((t: any) => t.status === "completed").length} / ${tasks.length}`}
                  sub={`${(activePlan.execution_waves || []).length} conflict-free waves`}
                />
              </div>

              {/* Execution Controls */}
              <Card
                title="Live Verified Execution Controls"
                subtitle="Each task runs under the assigned model and is verified by a strictly distinct independent verifier."
                right={
                  <button
                    type="button"
                    onClick={handleEvaluateOutcome}
                    className="rounded border border-[#C6E6D7] bg-[#E7F7F0] px-3 py-1.5 text-[16px] font-medium text-[#0052CC]"
                  >
                    Generate Final Outcome Report →
                  </button>
                }
              >
                <div className="flex flex-wrap items-end gap-3">
                  <div>
                    <label className="mb-1 block text-[16px] text-[#334155]">Execution Mode</label>
                    <select
                      value={execMode}
                      onChange={(e) => setExecMode(e.target.value as any)}
                      className="rounded border border-[#D1CEC5] bg-white px-3 py-1.5 text-[16px] text-[#0F172A]"
                    >
                      <option value="live">Live LLM Provider + Independent Verifier</option>
                      <option value="demo">Demo Mode (Explicitly Labeled, Zero Benchmark Pollution)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-[16px] text-[#334155]">Cost Multiplier (test overrun)</label>
                    <input
                      type="number"
                      step="0.25"
                      min={0.5}
                      max={10}
                      value={costMultiplier}
                      onChange={(e) => setCostMultiplier(Number(e.target.value))}
                      className="w-24 rounded border border-[#D1CEC5] bg-white px-2.5 py-1.5 text-[16px] text-[#0F172A]"
                    />
                  </div>
                  <label className="inline-flex items-center gap-1.5 pb-1.5 text-[16px] text-[#334155]">
                    <input
                      type="checkbox"
                      checked={simFailure}
                      onChange={(e) => setSimFailure(e.target.checked)}
                    />
                    Inject verification failure (test replanning)
                  </label>
                  <button
                    type="button"
                    disabled={Boolean(busy) || Boolean(activePlan.pending_replan)}
                    onClick={handleExecuteStep}
                    className="inline-flex items-center gap-1.5 rounded bg-[#0052CC] px-4 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99] disabled:opacity-40"
                  >
                    <Play className="h-3.5 w-3.5" /> Execute Next Ready Task
                  </button>
                </div>

                {/* Execution Waves */}
                <div className="mt-4 flex flex-wrap gap-2">
                  {(activePlan.execution_waves || []).map((w: any) => (
                    <div key={w.wave_index} className="rounded border border-[#E6E4DD] bg-[#FAF9F6] px-3 py-2 text-[16px]">
                      <div className="font-mono text-[16px] text-[#047857]">
                        WAVE {w.wave_index} {w.parallel_safe ? "(PARALLEL SAFE)" : "(SERIAL)"}
                      </div>
                      <div className="mt-1 font-mono text-[#0F172A]">{(w.task_keys || []).join(", ")}</div>
                    </div>
                  ))}
                </div>
              </Card>

              {/* Audit Trail of Execution & Verification Events */}
              <Card title="Execution & Independent Verification Audit Log">
                {events.length === 0 ? (
                  <p className="text-[16px] text-[#334155]">No execution events yet. Click &quot;Execute Next Ready Task&quot; to begin.</p>
                ) : (
                  <div className="space-y-2">
                    {events.map((ev: any) => (
                      <div key={ev.id} className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <StatusPill
                              status={
                                ev.verification_passed === true
                                  ? "verified"
                                  : ev.verification_passed === false
                                  ? "failed"
                                  : "ok"
                              }
                              label={ev.event_type}
                            />
                            {ev.details?.task_key && (
                              <span className="font-mono font-semibold text-[#0052CC]">{ev.details.task_key}</span>
                            )}
                            {ev.details?.is_demo_execution && (
                              <span className="rounded bg-[#FDF6EA] px-1.5 py-0.5 font-mono text-[16px] text-[#B45309]">
                                DEMO_EXECUTION
                              </span>
                            )}
                          </div>
                          <div className="font-mono text-[16px] text-[#334155]">
                            {ev.model_id && `Impl: ${ev.model_id}`}
                            {ev.verifier_model_id && ` · Verifier: ${ev.verifier_model_id}`}
                            {ev.actual_cost_usd > 0 && ` · $${Number(ev.actual_cost_usd).toFixed(5)}`}
                            {ev.duration_sec > 0 && ` · ${ev.duration_sec}s`}
                          </div>
                        </div>
                        {ev.details?.verification_notes && (
                          <p className="mt-1.5 text-[16px] text-[#334155]">{ev.details.verification_notes}</p>
                        )}
                        {ev.patch_preview && (
                          <details className="mt-2">
                            <summary className="cursor-pointer text-[16px] text-[#047857]">
                              View generated patch / deliverable preview
                            </summary>
                            <pre className="mt-1 max-h-48 overflow-auto rounded bg-white p-2 font-mono text-[16px] text-[#334155]">
                              {ev.patch_preview}
                            </pre>
                          </details>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </>
          )}
        </div>
      )}

      {/* ============================================================
          SCREEN 7: FINAL INDEPENDENT OUTCOME REPORT
      ============================================================ */}
      {section === "outcome" && (
        <div className="space-y-4">
          <Card
            title="Final Verified Project Outcome Report"
            subtitle="Independently evaluated against requirements, acceptance criteria, regressions, security checks, and budget variance."
            right={
              <button
                type="button"
                onClick={handleEvaluateOutcome}
                disabled={Boolean(busy)}
                className="inline-flex items-center gap-1.5 rounded bg-[#0052CC] px-3 py-1.5 text-[16px] font-semibold text-white hover:bg-[#003E99]"
              >
                <ShieldCheck className="h-3.5 w-3.5" /> Refresh Independent Evaluation
              </button>
            }
          >
            {!outcomeData ? (
              <p className="text-[16px] text-[#334155]">
                Approve a plan and click &quot;Refresh Independent Evaluation&quot; to generate the verified outcome report.
              </p>
            ) : (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-[#E6E4DD] bg-[#FAF9F6] p-4">
                  <div>
                    <div className="text-[16px] uppercase tracking-wider text-[#526071]">Official Outcome Classification</div>
                    <div className="mt-1 text-[26px] font-bold uppercase tracking-wide text-[#0F172A]">
                      {outcomeData.outcome_status.replaceAll("_", " ")}
                    </div>
                    <p className="mt-1 text-[16px] text-[#334155]">{outcomeData.quality_summary}</p>
                  </div>
                  <StatusPill
                    status={
                      outcomeData.outcome_status === "fully_completed"
                        ? "verified"
                        : outcomeData.outcome_status === "partially_completed" ||
                          outcomeData.outcome_status === "awaiting_human_approval"
                        ? "pending"
                        : "failed"
                    }
                    label={outcomeData.outcome_status.toUpperCase()}
                  />
                </div>

                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                  <MetricCard
                    label="Requirements Completed"
                    value={`${outcomeData.requirements_completed} / ${outcomeData.requirements_total}`}
                    accent="emerald"
                  />
                  <MetricCard
                    label="Acceptance Criteria Passed"
                    value={`${outcomeData.criteria_passed} / ${outcomeData.criteria_total}`}
                  />
                  <MetricCard
                    label="Actual vs Projected Cost"
                    value={`$${Number(outcomeData.actual_cost_usd).toFixed(5)}`}
                    sub={`Proj $${Number(outcomeData.projected_cost_usd).toFixed(5)} (var ${outcomeData.budget_variance_usd >= 0 ? "+" : ""}$${Number(outcomeData.budget_variance_usd).toFixed(5)})`}
                  />
                  <MetricCard
                    label="Execution Duration"
                    value={`${outcomeData.actual_duration_sec}s`}
                    sub={`Independent verifier: ${outcomeData.evidence?.independent_verification_enforced ? "ENFORCED" : "CHECK"}`}
                  />
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]">
                    <div className="text-[#526071]">Regression Status</div>
                    <div className="mt-1 font-semibold uppercase text-[#0F172A]">{outcomeData.regression_status}</div>
                  </div>
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]">
                    <div className="text-[#526071]">Security Status</div>
                    <div className="mt-1 font-semibold uppercase text-[#0F172A]">{outcomeData.security_status}</div>
                  </div>
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3 text-[16px]">
                    <div className="text-[#526071]">Build Status</div>
                    <div className="mt-1 font-semibold uppercase text-[#0F172A]">{outcomeData.build_status}</div>
                  </div>
                </div>

                {(outcomeData.remaining_tasks || []).length > 0 && (
                  <div className="rounded border border-[#E6E4DD] bg-[#FAF9F6] p-3">
                    <div className="text-[16px] font-semibold text-[#0F172A]">
                      Remaining / Unverified Tasks ({outcomeData.remaining_tasks.length})
                    </div>
                    <ul className="mt-2 space-y-1 text-[16px] text-[#334155]">
                      {outcomeData.remaining_tasks.map((rt: any) => (
                        <li key={rt.task_key} className="flex items-center justify-between">
                          <span>
                            <code className="text-[#0052CC]">{rt.task_key}</code> — {rt.title}
                          </span>
                          <StatusPill status={rt.status} label={rt.status} />
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

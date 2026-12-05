export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = body.detail || JSON.stringify(body);
    } catch {
      // ignore json error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export interface HealthResponse {
  status: string;
  version: string;
  harbor: { installed: boolean; version: string; required: string };
  docker: { available: boolean; info: string };
  providers: Record<string, { configured: boolean; env_var: string }>;
}

export const api = {
  runFactory: (repo_url: string, baseline_commit: string, run_harbor = false) =>
    request<{tasks: {task_id: string; slug: string; verification_status?: string; package: {schema_valid: boolean; package_location?: string} | null}[]}>(
      "/api/v1/task-factory/generate", {
        method: "POST", body: JSON.stringify({repo_url, baseline_commit, run_harbor}),
      }
    ),
  factoryStatus: () => request<{
    running: boolean;
    stage: string;
    current_task: string | null;
    completed_tasks: number;
    total_tasks: number;
    message: string;
  }>("/api/v1/task-factory/status"),
  listFactoryPackages: () => request<any[]>("/api/v1/task-factory/packages"),
  getTaskVerification: (taskId: string) =>
    request<any>(`/api/v1/task-factory/tasks/${taskId}/verification`),
  health: () => request<HealthResponse>("/api/health"),

  listRepos: () => request<any[]>("/api/repositories"),
  analyzeRepo: (body: {
    repo_url: string;
    baseline_commit: string;
    name?: string;
    run_baseline_tests?: boolean;
  }) =>
    request<any>("/api/repositories/analyze", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getRepoAnalysis: (repoId: string) =>
    request<any>(`/api/repositories/${repoId}/analysis`),

  generateTasks: (repoId: string, max_tasks = 4) =>
    request<any>(`/api/repositories/${repoId}/generate-tasks`, {
      method: "POST",
      body: JSON.stringify({ max_tasks }),
    }),
  listTasks: () => request<any[]>("/api/v1/task-factory/tasks"),
  getTaskDetail: (taskId: string) => request<any>(`/api/v1/task-factory/tasks/${taskId}`),
  verifyTask: (taskId: string) =>
    request<any>(`/api/tasks/${taskId}/verify`, { method: "POST" }),
  buildHarbor: (taskId: string) =>
    request<any>(`/api/tasks/${taskId}/build-harbor`, { method: "POST" }),
  runHarbor: (taskId: string, agents = ["oracle", "nop"]) =>
    request<any>(`/api/v1/task-factory/tasks/${taskId}/run-harbor`, {
      method: "POST",
      body: JSON.stringify({ agents }),
    }),
  listVerifications: () => request<any[]>("/api/verifications"),

  listModels: () => request<any[]>("/api/v1/models"),
  discoverModels: (provider: string) =>
    request<any>(`/api/v1/models/discover/${encodeURIComponent(provider)}`),
  getLeaderboard: (includeSynthetic = false, category?: string, difficulty?: string) => {
    const params = new URLSearchParams({ include_synthetic: String(includeSynthetic) });
    if (category) params.set("category", category);
    if (difficulty) params.set("difficulty", difficulty);
    return request<any>(`/api/v1/models/leaderboard?${params.toString()}`);
  },
  getModelAnalytics: (includeSynthetic = false) =>
    request<any>(`/api/v1/analytics/model-performance?include_synthetic=${includeSynthetic}`),
  getModelPerformance: (modelId: string, includeSynthetic = false) =>
    request<any>(
      `/api/v1/models/${encodeURIComponent(modelId)}/performance?include_synthetic=${includeSynthetic}`
    ),
  recommendModel: (body: {
    task_description: string;
    task_category: string;
    task_difficulty: "easy" | "medium" | "hard";
    max_budget_usd?: number | null;
    max_latency_ms?: number | null;
    available_models?: string[] | null;
    include_synthetic?: boolean;
    only_configured_providers?: boolean;
  }) =>
    request<any>("/api/v1/models/recommend", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  runV1Benchmarks: (body: {
    task_ids: string[];
    model_ids: string[];
    repeats: number;
    max_retries: number;
    use_streaming?: boolean;
  }) =>
    request<any>("/api/v1/benchmarks/run", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getBenchmarkStatus: () => request<any>("/api/v1/benchmarks/status"),
  listV1Benchmarks: (includeSynthetic = false, limit = 50, offset = 0) =>
    request<any>(
      `/api/v1/benchmarks?include_synthetic=${includeSynthetic}&limit=${limit}&offset=${offset}`
    ),
  getV1BenchmarkDetail: (id: string) => request<any>(`/api/v1/benchmarks/${id}`),
  seedDemoBenchmarks: () =>
    request<any>("/api/benchmarks/seed-demo", { method: "POST" }),
  getBenchmarkProfiles: (includeSynthetic = false) =>
    request<any>(`/api/benchmarks/profiles?include_synthetic=${includeSynthetic}`),

  planWorkflow: (body: {
    name: string;
    project_requirements: string;
    repository_id?: string | null;
    total_budget: number;
    currency: "USD" | "INR" | "EUR";
    quality_threshold: number;
    verification_reserve_ratio: number;
  }) =>
    request<any>("/api/workflows/plan", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listWorkflows: () => request<any[]>("/api/workflows"),
  getWorkflowDetail: (workflowId: string) =>
    request<any>(`/api/workflows/${workflowId}`),
  executeWorkflowStep: (workflowId: string) =>
    request<any>(`/api/workflows/${workflowId}/execute-step`, { method: "POST" }),
  simulateWorkflowStep: (
    workflowId: string,
    body: { task_key?: string; force_fail?: boolean; failure_category?: string }
  ) =>
    request<any>(`/api/workflows/${workflowId}/simulate-step`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Prompt 4 — Outcome Intelligence Engine & Budget Optimizer (/api/v1/projects)
  listProjects: (limit = 25, offset = 0) =>
    request<any>(`/api/v1/projects?limit=${limit}&offset=${offset}`),
  createProject: (body: {
    name: string;
    repo_url?: string | null;
    baseline_commit?: string | null;
    uploaded_files?: { path: string; content: string }[] | null;
    description: string;
    prd_text: string;
    technical_constraints: string[];
    preferred_stack: string[];
    deadline_days: number;
    total_budget_amount: number;
    currency: "USD" | "INR" | "EUR" | "GBP";
  }) =>
    request<any>("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  analyzeProject: (projectId: string) =>
    request<any>(`/api/v1/projects/${projectId}/analyze`, { method: "POST" }),
  getProjectIntelligence: (projectId: string) =>
    request<any>(`/api/v1/projects/${projectId}/intelligence`),
  decomposeProject: (projectId: string) =>
    request<any>(`/api/v1/projects/${projectId}/decompose`, { method: "POST" }),
  getProjectTasks: (projectId: string) =>
    request<any>(`/api/v1/projects/${projectId}/tasks`),
  updateProjectTasks: (projectId: string, tasks: any[]) =>
    request<any>(`/api/v1/projects/${projectId}/tasks`, {
      method: "PUT",
      body: JSON.stringify({ tasks }),
    }),
  optimizeProject: (
    projectId: string,
    body: {
      total_budget_amount?: number;
      currency?: "USD" | "INR" | "EUR" | "GBP";
      deadline_days?: number;
      only_configured_providers?: boolean;
      allowed_providers?: string[] | null;
      include_synthetic?: boolean;
    } = {}
  ) =>
    request<any>(`/api/v1/projects/${projectId}/optimize`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getProjectScenarios: (projectId: string) =>
    request<any>(`/api/v1/projects/${projectId}/scenarios`),
  approveProjectPlan: (projectId: string, planId: string) =>
    request<any>(`/api/v1/projects/${projectId}/plans/${planId}/approve`, {
      method: "POST",
    }),
  executeProject: (
    projectId: string,
    body: {
      task_key?: string | null;
      execution_mode?: "live" | "demo";
      run_all_ready_in_wave?: boolean;
      simulate_failure?: boolean;
      cost_multiplier?: number;
    } = {}
  ) =>
    request<any>(`/api/v1/projects/${projectId}/execute`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getProjectExecution: (projectId: string) =>
    request<any>(`/api/v1/projects/${projectId}/execution`),
  replanProject: (
    projectId: string,
    body: { approve: boolean; new_budget_amount?: number | null; reason?: string }
  ) =>
    request<any>(`/api/v1/projects/${projectId}/replan`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getProjectOutcome: (projectId: string, refresh = true) =>
    request<any>(`/api/v1/projects/${projectId}/outcome?refresh=${refresh}`),

  // Prompt 5 — Unified 16-Stage Workflow Orchestrator, SSE Stream, Approval Center & Audit
  listOrchestratorWorkflows: (limit = 25, offset = 0) =>
    request<any>(`/api/v1/orchestrator/workflows?limit=${limit}&offset=${offset}`),
  createOrchestratorWorkflow: (body: {
    name: string;
    project_id?: string | null;
    repo_url?: string | null;
    baseline_commit?: string | null;
    description: string;
    prd_text: string;
    technical_constraints: string[];
    preferred_stack: string[];
    deadline_days: number;
    total_budget_amount: number;
    currency: "USD" | "INR" | "EUR" | "GBP";
    execution_mode: "live" | "demo";
    only_configured_providers: boolean;
    auto_advance_to_approval: boolean;
  }) =>
    request<any>("/api/v1/orchestrator/workflows", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getOrchestratorWorkflow: (workflowId: string) =>
    request<any>(`/api/v1/orchestrator/workflows/${workflowId}`),
  advanceOrchestratorWorkflow: (
    workflowId: string,
    body: {
      run_until_gate?: boolean;
      max_exec_steps?: number;
      execution_mode_override?: "live" | "demo" | null;
      simulate_failure?: boolean;
      cost_multiplier?: number;
    } = {}
  ) =>
    request<any>(`/api/v1/orchestrator/workflows/${workflowId}/advance`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  resumeOrchestratorWorkflow: (
    workflowId: string,
    body: { max_exec_steps?: number; execution_mode_override?: "live" | "demo" | null } = {}
  ) =>
    request<any>(`/api/v1/orchestrator/workflows/${workflowId}/resume`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  cancelOrchestratorWorkflow: (workflowId: string, reason = "Cancelled by user") =>
    request<any>(`/api/v1/orchestrator/workflows/${workflowId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  getApprovalCenter: () => request<any>("/api/v1/orchestrator/approvals"),
  decidePatchApproval: (
    approvalId: string,
    body: { approve: boolean; apply_to_staging?: boolean; review_notes?: string }
  ) =>
    request<any>(`/api/v1/orchestrator/patches/${approvalId}/decide`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  rollbackPatchApproval: (approvalId: string, reason = "Rolled back by engineer") =>
    request<any>(`/api/v1/orchestrator/patches/${approvalId}/rollback`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  getSystemAudit: () => request<any>("/api/v1/orchestrator/audit"),
  orchestratorStreamUrl: (workflowId: string) =>
    `${API_BASE}/api/v1/orchestrator/workflows/${workflowId}/stream?max_events=120&interval_sec=2.0`,
};

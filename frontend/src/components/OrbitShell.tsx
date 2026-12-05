"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  Box,
  ChevronRight,
  Cpu,
  FileBarChart2,
  FolderGit2,
  FolderKanban,
  Layers,
  LayoutDashboard,
  Menu,
  Network,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import { api, HealthResponse } from "@/lib/api";
import {
  HarborExecutionsView,
  ProjectDashboardView,
  ProjectsListView,
  RepoIntelView,
  TaskFactoryView,
  VerificationCenterView,
} from "./FactoryViews";
import { ArchitectureView } from "./ArchitectureView";
import { ModelIntelligenceDashboard } from "./ModelIntelligenceDashboard";
import { OutcomeIntelligenceHub } from "./OutcomeIntelligenceHub";
import { UnifiedWorkflowCenter } from "./UnifiedWorkflowCenter";
import { ErrorState, LoadingState, StatusBadge } from "./ui";

const NAV_GROUPS = [
  {
    group: "WORKSPACE",
    items: [
      { id: "dashboard", label: "Overview", icon: LayoutDashboard },
      { id: "projects", label: "Projects", icon: FolderKanban },
    ],
  },
  {
    group: "ENGINEERING",
    items: [
      { id: "repo-intel", label: "Repository Intelligence", icon: FolderGit2 },
      { id: "task-factory", label: "Task Factory", icon: Layers },
      { id: "verification", label: "Verification Center", icon: ShieldCheck },
      { id: "harbor", label: "Harbor Executions", icon: Box },
    ],
  },
  {
    group: "INTELLIGENCE",
    items: [
      { id: "models", label: "Model Intelligence", icon: BarChart3 },
      { id: "budget", label: "Budget Optimizer", icon: Cpu },
    ],
  },
  {
    group: "OPERATIONS",
    items: [
      { id: "execution", label: "Execution Monitor", icon: Activity },
      { id: "report", label: "Outcome Reports", icon: FileBarChart2 },
    ],
  },
  {
    group: "SYSTEM",
    items: [{ id: "architecture", label: "System Architecture", icon: Network }],
  },
] as const;

const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) =>
  g.items.map((item) => ({ ...item, group: g.group }))
);

export function OrbitShell() {
  const [activeTab, setActiveTab] = useState<string>("dashboard");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    const syncSection = () => {
      const section = window.location.hash.slice(1);
      setActiveTab(ALL_NAV_ITEMS.some((item) => item.id === section) ? section : "dashboard");
    };
    syncSection();
    window.addEventListener("hashchange", syncSection);
    return () => window.removeEventListener("hashchange", syncSection);
  }, []);

  function navigateToSection(id: string) {
    window.location.hash = id;
    setMobileMenuOpen(false);
  }

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [repos, setRepos] = useState<any[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<any | null>(null);
  const [tasks, setTasks] = useState<any[]>([]);
  const [verifications, setVerifications] = useState<any[]>([]);
  const [models, setModels] = useState<any[]>([]);
  const [projects, setProjects] = useState<any[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [workflows, setWorkflows] = useState<any[]>([]);
  const [banner, setBanner] = useState<{ msg: string; isErr: boolean } | null>(null);
  const [loading, setLoading] = useState(true);
  const [offlineError, setOfflineError] = useState<string | null>(null);

  const notify = useCallback((msg: string, isErr = false) => {
    setBanner({ msg, isErr });
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [h, r, t, v, m, pr, wf] = await Promise.all([
        api.health(),
        api.listRepos(),
        api.listTasks(),
        api.listVerifications(),
        api.listModels(),
        api.listProjects(30, 0).catch(() => ({ projects: [] })),
        api.listOrchestratorWorkflows(25, 0).catch(() => ({ workflows: [] })),
      ]);
      setHealth(h);
      setRepos(r);
      setTasks(t);
      setVerifications(v);
      setModels(m);
      const projList = pr.projects || [];
      setProjects(projList);
      setWorkflows(wf.workflows || []);
      setOfflineError(null);

      setSelectedRepoId((id) => (r.some((repo) => repo.id === id) ? id : r[0]?.id ?? null));
      setSelectedProjectId((id) =>
        projList.some((p: any) => p.id === id) ? id : projList[0]?.id ?? null
      );
    } catch (err: any) {
      setOfflineError(
        `Unable to reach ORBIT FastAPI backend (${err.message}). Start uvicorn orbit.api.main:app --port 8000.`
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    if (!selectedRepoId) return;
    let current = true;
    api
      .getRepoAnalysis(selectedRepoId)
      .then((result) => {
        if (current) setAnalysis(result);
      })
      .catch(() => {
        if (current) setAnalysis(null);
      });
    return () => {
      current = false;
    };
  }, [selectedRepoId, repos]);

  const currentNav = ALL_NAV_ITEMS.find((i) => i.id === activeTab) || ALL_NAV_ITEMS[0];

  const SidebarContent = (
    <div className="flex h-full flex-col bg-white">
      {/* Brand header */}
      <div className="flex h-16 shrink-0 items-center justify-between border-b border-[#E6E4DD] px-5">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#0F172A] font-mono text-[14px] font-bold text-white">
            OF
          </div>
          <div className="min-w-0">
            <div className="truncate text-[16px] font-bold leading-tight tracking-[-0.02em] text-[#0F172A]">
              ORBIT Forge
            </div>
            <div className="truncate text-[12px] font-medium leading-tight text-[#526071]">
              Engineering Intelligence
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileMenuOpen(false)}
          className="rounded p-1 text-[#334155] hover:bg-[#F3F1EC] lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Grouped Navigation */}
      <nav className="flex-1 overflow-y-auto px-3.5 py-5" aria-label="Main navigation">
        <div className="space-y-5">
          {NAV_GROUPS.map((grp) => (
            <div key={grp.group}>
              <div className="mb-2 px-3 text-[11px] font-bold uppercase tracking-[0.08em] text-[#64748B]">
                {grp.group}
              </div>
              <ul className="space-y-1">
                {grp.items.map((item) => {
                  const Icon = item.icon;
                  const active = activeTab === item.id;
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => navigateToSection(item.id)}
                        className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition-colors ${
                          active
                            ? "bg-[#EBF3FF] font-semibold text-[#0052CC]"
                            : "font-medium text-[#334155] hover:bg-[#F3F1EC] hover:text-[#0F172A]"
                        }`}
                      >
                        <Icon
                          className={`h-[18px] w-[18px] shrink-0 ${
                            active ? "text-[#0052CC]" : "text-[#64748B]"
                          }`}
                        />
                        <span className="truncate">{item.label}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
      </nav>

      {/* Runtime footer */}
      <div className="border-t border-[#E6E4DD] bg-[#FAF9F6] px-5 py-3.5 text-[14px]">
        <div className="flex items-center justify-between text-[#334155]">
          <span>Harbor CLI</span>
          <span className="font-mono font-medium text-[#0F172A]">
            {health?.harbor?.version ? `v${health.harbor.version}` : "—"}
          </span>
        </div>
        <div className="mt-1 flex items-center justify-between text-[#334155]">
          <span>Docker Engine</span>
          <span
            className={`font-mono font-medium ${
              health?.docker?.available ? "text-[#047857]" : "text-[#B45309]"
            }`}
          >
            {health?.docker?.available ? "connected" : "offline"}
          </span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#FAF9F6] text-[#0F172A]">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-[#E6E4DD] lg:block">
        <div className="sticky top-0 h-screen">{SidebarContent}</div>
      </aside>

      {/* Mobile Drawer Sidebar */}
      {mobileMenuOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64 border-r border-[#E6E4DD] bg-white shadow-xl">
            {SidebarContent}
          </div>
          <div
            className="flex-1 bg-[#0F172A]/30"
            onClick={() => setMobileMenuOpen(false)}
          />
        </div>
      ) : null}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Bar */}
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-[#E6E4DD] bg-white px-5 sm:px-8">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="rounded-lg border border-[#E6E4DD] p-2 text-[#334155] hover:bg-[#F3F1EC] lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-[15px]">
              <span className="hidden text-[#526071] sm:inline">ORBIT Forge</span>
              <ChevronRight className="hidden h-4 w-4 text-[#94A3B8] sm:inline" />
              <span className="hidden text-[#334155] md:inline">
                {currentNav.group.charAt(0) + currentNav.group.slice(1).toLowerCase()}
              </span>
              <ChevronRight className="hidden h-4 w-4 text-[#94A3B8] md:inline" />
              <span className="truncate font-semibold text-[#0F172A]">{currentNav.label}</span>
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            {projects.length > 0 ? (
              <select
                aria-label="Active project selector"
                value={selectedProjectId || ""}
                onChange={(e) => setSelectedProjectId(e.target.value || null)}
                className="hidden h-9 max-w-[260px] truncate rounded-lg border border-[#D1CEC5] bg-white px-3 text-[14px] font-medium text-[#0F172A] sm:block"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            ) : null}

            <StatusBadge
              status={health?.status === "ok" ? "ok" : "failed"}
              label={health?.status === "ok" ? "API Live" : "Offline"}
            />

            <button
              type="button"
              onClick={refreshAll}
              className="inline-flex h-9 items-center gap-2 rounded-lg border border-[#D1CEC5] bg-white px-3.5 text-[14px] font-semibold text-[#0F172A] hover:bg-[#F3F1EC]"
              title="Refresh workspace state"
            >
              <RefreshCw className="h-4 w-4 text-[#334155]" />
              <span className="hidden sm:inline">Sync</span>
            </button>
          </div>
        </header>

        {/* Action Toast Banner */}
        {banner ? (
          <div
            className={`flex items-center justify-between gap-3 border-b px-4 py-2 text-[16px] sm:px-6 ${
              banner.isErr
                ? "border-[#EFCACA] bg-[#FDF0F0] text-[#B91C1C]"
                : "border-[#C6E6D7] bg-[#E7F7F0] text-[#047857]"
            }`}
          >
            <span>{banner.msg}</span>
            <button
              type="button"
              onClick={() => setBanner(null)}
              className="rounded p-0.5 hover:bg-black/5"
              aria-label="Dismiss notification"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ) : null}

        {/* Page Container */}
        <main className="mx-auto w-full max-w-[1360px] flex-1 px-4 py-6 sm:px-6">
          {loading ? (
            <LoadingState />
          ) : offlineError ? (
            <ErrorState title="Backend Connection Unavailable" message={offlineError} onRetry={refreshAll} />
          ) : (
            <>
              {activeTab === "dashboard" && (
                <ProjectDashboardView
                  health={health}
                  repos={repos}
                  tasks={tasks}
                  projects={projects}
                  workflows={workflows}
                  onRefresh={refreshAll}
                  onNavigate={navigateToSection}
                  onSelectRepo={setSelectedRepoId}
                  onNotify={notify}
                />
              )}
              {activeTab === "projects" && (
                <ProjectsListView
                  projects={projects}
                  onSelectProject={(pid) => {
                    setSelectedProjectId(pid);
                    navigateToSection("budget");
                  }}
                  onNewProject={() => navigateToSection("budget")}
                />
              )}
              {activeTab === "repo-intel" && (
                <RepoIntelView
                  repos={repos}
                  analysis={analysis?.repository?.id === selectedRepoId ? analysis : null}
                  selectedRepoId={selectedRepoId}
                  onSelectRepo={setSelectedRepoId}
                />
              )}
              {activeTab === "task-factory" && (
                <TaskFactoryView
                  key={selectedRepoId}
                  repos={repos}
                  tasks={tasks.filter((task) => !selectedRepoId || task.repository_id === selectedRepoId)}
                  onSelectRepo={setSelectedRepoId}
                  selectedRepoId={selectedRepoId}
                  onRefresh={refreshAll}
                  onNotify={notify}
                />
              )}
              {activeTab === "verification" && (
                <VerificationCenterView
                  verifications={verifications}
                  onRefresh={refreshAll}
                  onNotify={notify}
                />
              )}
              {activeTab === "harbor" && (
                <HarborExecutionsView
                  verifications={verifications}
                  tasks={tasks}
                  onRefresh={refreshAll}
                  onNotify={notify}
                />
              )}
              {activeTab === "models" && (
                <ModelIntelligenceDashboard
                  models={models}
                  tasks={tasks}
                  onRefreshGlobal={refreshAll}
                  onNotify={notify}
                />
              )}
              {activeTab === "budget" && (
                <OutcomeIntelligenceHub
                  initialSection="scenarios"
                  selectedProjectId={selectedProjectId}
                  onSelectProjectId={setSelectedProjectId}
                  onNotify={notify}
                />
              )}
              {activeTab === "execution" && (
                <UnifiedWorkflowCenter onNotify={notify} onNavigate={navigateToSection} />
              )}
              {activeTab === "report" && (
                <OutcomeIntelligenceHub
                  initialSection="outcome"
                  selectedProjectId={selectedProjectId}
                  onSelectProjectId={setSelectedProjectId}
                  onNotify={notify}
                />
              )}
              {activeTab === "architecture" && <ArchitectureView />}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

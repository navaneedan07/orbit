"use client";

import React from "react";
import { Loader2 } from "lucide-react";

/**
 * Editorial high-readability status badge (13px bold, crisp contrast).
 */
export function StatusBadge({
  status,
  label,
}: {
  status: string;
  label?: string;
}) {
  const s = (status || "").toLowerCase();
  let cls = "bg-[#F3F1EC] text-[#334155] border-[#D1CEC5]";
  let dot = "bg-[#64748B]";

  if (
    ["verified", "passed", "completed", "approved", "ok", "true", "ready", "configured", "connected"].some((k) =>
      s.includes(k)
    )
  ) {
    cls = "bg-[#E7F7F0] text-[#047857] border-[#A7DFC8]";
    dot = "bg-[#047857]";
  } else if (
    ["failed", "rejected", "error", "rolled_back", "over", "false", "offline", "disconnected"].some((k) =>
      s.includes(k)
    )
  ) {
    cls = "bg-[#FEE2E2] text-[#B91C1C] border-[#FCA5A5]";
    dot = "bg-[#B91C1C]";
  } else if (
    ["running", "executing", "in_progress", "pending", "awaiting", "warning", "blocked", "unset", "cold"].some((k) =>
      s.includes(k)
    )
  ) {
    cls = "bg-[#FEF3C7] text-[#B45309] border-[#FCD34D]";
    dot = "bg-[#D97706]";
  } else if (["info", "balanced", "pareto", "active"].some((k) => s.includes(k))) {
    cls = "bg-[#EBF3FF] text-[#0052CC] border-[#BFDBFE]";
    dot = "bg-[#0052CC]";
  }

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 font-mono text-[13px] font-semibold leading-none whitespace-nowrap ${cls}`}
    >
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      {label ?? status}
    </span>
  );
}

export const StatusPill = StatusBadge;

/**
 * Generous editorial page header (34px bold title, 16px readable subtitle).
 */
export function PageHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4 border-b border-[#E6E4DD] pb-6">
      <div className="min-w-0">
        <h1 className="text-[34px] font-bold tracking-[-0.03em] text-[#0F172A] leading-tight">
          {title}
        </h1>
        {subtitle ? (
          <p className="mt-2 max-w-3xl text-[16px] leading-relaxed text-[#334155]">
            {subtitle}
          </p>
        ) : null}
      </div>
      {action ? <div className="flex shrink-0 items-center gap-3">{action}</div> : null}
    </div>
  );
}

export const SectionHeader = PageHeader;

/**
 * Clean elevated panel with spacious 28px padding and 20px title.
 */
export function Panel({
  title,
  subtitle,
  right,
  action,
  noPadding = false,
  children,
  className = "",
}: {
  title?: string;
  subtitle?: string;
  right?: React.ReactNode;
  action?: React.ReactNode;
  noPadding?: boolean;
  children: React.ReactNode;
  className?: string;
}) {
  const headerRight = right ?? action;
  return (
    <section className={`stripe-card ${noPadding ? "overflow-hidden" : "p-7"} ${className}`}>
      {(title || headerRight) && (
        <div
          className={`flex flex-wrap items-start justify-between gap-3 border-b border-[#E6E4DD] ${
            noPadding ? "px-7 py-5" : "mb-5 pb-4"
          }`}
        >
          <div className="min-w-0">
            {title ? (
              <h2 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
                {title}
              </h2>
            ) : null}
            {subtitle ? (
              <p className="mt-1 text-[15px] text-[#526071]">{subtitle}</p>
            ) : null}
          </div>
          {headerRight ? <div className="shrink-0">{headerRight}</div> : null}
        </div>
      )}
      {children}
    </section>
  );
}

/**
 * Large, effortlessly legible KPI metric card (36px bold tabular-nums).
 */
export function MetricDisplay({
  label,
  value,
  sub,
  accent,
  tone,
}: {
  label: string;
  value: string | number;
  sub?: string;
  accent?: string;
  tone?: string;
}) {
  const mode = accent ?? tone;
  let valCls = "text-[#0F172A]";
  if (mode === "primary" || mode === "cyan" || mode === "info") valCls = "text-[#0052CC]";
  if (mode === "success" || mode === "emerald") valCls = "text-[#047857]";
  if (mode === "warning" || mode === "amber") valCls = "text-[#B45309]";
  if (mode === "danger" || mode === "error") valCls = "text-[#B91C1C]";

  return (
    <div className="stripe-card p-6">
      <div className="text-[14px] font-semibold text-[#526071]">
        {label}
      </div>
      <div className={`mt-2.5 text-[36px] font-bold tracking-tight tabular-nums leading-none ${valCls}`}>
        {value}
      </div>
      {sub ? <div className="mt-2.5 text-[14px] text-[#334155] leading-snug">{sub}</div> : null}
    </div>
  );
}

export const MetricTile = MetricDisplay;

/**
 * Primary and Secondary buttons (15px crisp semibold, Deep Cobalt primary).
 */
export function PrimaryButton({
  children,
  onClick,
  disabled,
  type = "button",
  className = "",
}: {
  children: React.ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  type?: "button" | "submit";
  className?: string;
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center justify-center gap-2 rounded-lg bg-[#0052CC] px-5 py-2.5 text-[15px] font-semibold text-white shadow-sm transition hover:bg-[#003E99] disabled:cursor-not-allowed disabled:opacity-50 ${className}`}
    >
      {children}
    </button>
  );
}

export function SecondaryButton({
  children,
  onClick,
  disabled,
  type = "button",
  className = "",
}: {
  children: React.ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  type?: "button" | "submit";
  className?: string;
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center justify-center gap-2 rounded-lg border border-[#D1CEC5] bg-white px-5 py-2.5 text-[15px] font-semibold text-[#0F172A] shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition hover:border-[#94A3B8] hover:bg-[#FAF9F6] disabled:cursor-not-allowed disabled:opacity-50 ${className}`}
    >
      {children}
    </button>
  );
}

/**
 * Clean empty state.
 */
export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-dashed border-[#D1CEC5] bg-white px-8 py-14 text-center">
      <div className="text-[18px] font-semibold text-[#0F172A]">{title}</div>
      <p className="mx-auto mt-2 max-w-md text-[15px] text-[#526071]">{description}</p>
      {action ? <div className="mt-5 flex justify-center">{action}</div> : null}
    </div>
  );
}

/**
 * Clean error state.
 */
export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-xl border border-[#FCA5A5] bg-[#FEE2E2] p-6">
      <div className="text-[18px] font-semibold text-[#B91C1C]">{title}</div>
      <p className="mt-1.5 text-[15px] text-[#7F1D1D]">{message}</p>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 rounded-lg border border-[#FCA5A5] bg-white px-4 py-2 text-[14px] font-semibold text-[#B91C1C] hover:bg-[#FEF2F2]"
        >
          Retry Connection
        </button>
      ) : null}
    </div>
  );
}

/**
 * Clean loading state.
 */
export function LoadingState({ label = "Loading workspace telemetry..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 rounded-xl border border-[#E6E4DD] bg-white py-12 text-[16px] text-[#334155]">
      <Loader2 className="h-5 w-5 animate-spin text-[#0052CC]" />
      <span>{label}</span>
    </div>
  );
}

/**
 * Editorial underline tab bar (15px bold).
 */
export function TabBar<T extends string>({
  tabs,
  items,
  active,
  onChange,
}: {
  tabs?: { id: T; label: string }[];
  items?: { id: T; label: string }[];
  active: T;
  onChange: (id: T) => void;
}) {
  const list = items ?? tabs ?? [];
  return (
    <div className="mb-6 flex flex-wrap gap-2 border-b border-[#E6E4DD]">
      {list.map((t) => {
        const isActive = t.id === active;
        return (
          <button
            key={t.id}
            type="button"
            onClick={() => onChange(t.id)}
            className={`-mb-px border-b-2 px-4 py-3 text-[15px] font-semibold transition ${
              isActive
                ? "border-[#0052CC] text-[#0052CC]"
                : "border-transparent text-[#526071] hover:text-[#0F172A]"
            }`}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );
}

export const Tabs = TabBar;

export function FilterBar({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`mb-5 flex flex-wrap items-center gap-3 ${className}`}>{children}</div>;
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Search...",
  className = "",
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  className?: string;
}) {
  return (
    <input
      type="text"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      className={`w-full max-w-sm rounded-lg border border-[#D1CEC5] bg-white px-4 py-2.5 text-[15px] text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0052CC] focus:outline-none ${className}`}
    />
  );
}

export function CodeViewer({
  code,
  language,
  title,
  maxHeight = "max-h-[460px]",
}: {
  code: string;
  language?: string;
  title?: string;
  maxHeight?: string;
}) {
  const header = title || language;
  return (
    <div className="overflow-hidden rounded-xl border border-[#E6E4DD] bg-[#FAF9F6]">
      {header ? (
        <div className="border-b border-[#E6E4DD] bg-[#F3F1EC] px-4 py-2 font-mono text-[13px] font-semibold uppercase tracking-wider text-[#526071]">
          {header}
        </div>
      ) : null}
      <pre
        className={`overflow-auto p-5 font-mono text-[14px] leading-relaxed text-[#0F172A] ${maxHeight}`}
      >
        <code>{code || "(empty)"}</code>
      </pre>
    </div>
  );
}

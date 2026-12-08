"use client";

import { AlertTriangle, ChevronDown, Loader2 } from "lucide-react";
import { useState } from "react";
import { ApiError } from "@/lib/api/client";
import { FINDING_STATUS, OUTCOME, SEVERITY, STATUS } from "@/lib/theme";
import type { FindingStatus, Outcome, Severity } from "@/lib/types";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

// --------------------------------------------------------------------------- layout

export function PageHeader({ title, sub, right }: { title: string; sub?: string; right?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[2rem] font-bold leading-tight">{title}</h1>
        {sub && <p className="mt-1 text-[0.95rem] text-muted">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

export function Card({ children, className, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cx("rounded-card border border-line bg-card p-5", className)} {...rest}>
      {children}
    </div>
  );
}

export function PanelTitle({ title, sub, right }: { title: string; sub?: string; right?: React.ReactNode }) {
  return (
    <div className="mb-3 flex items-start justify-between gap-3">
      <div>
        <div className="text-[1.1rem] font-semibold">{title}</div>
        {sub && <div className="text-sm text-muted">{sub}</div>}
      </div>
      {right}
    </div>
  );
}

export function Notice({ children, tone = "warning" }: { children: React.ReactNode; tone?: "warning" | "info" }) {
  const styles =
    tone === "warning"
      ? "border-[#5a4318] bg-[#1d1710] text-[#f3d9a4]"
      : "border-[#23395a] bg-[#121a26] text-[#cfe2fb]";
  return (
    <div className={cx("mb-4 flex gap-2 rounded-2xl border px-4 py-2.5 text-sm", styles)}>
      {tone === "warning" && <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />}
      <div>{children}</div>
    </div>
  );
}

// --------------------------------------------------------------------------- status

export function Chip({ label, color, icon }: { label: string; color: string; icon?: string }) {
  return (
    <span
      className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs"
      style={{ color, borderColor: `${color}55`, background: `${color}14` }}
    >
      {icon && <span aria-hidden>{icon}</span>}
      {label}
    </span>
  );
}

export const OutcomeChip = ({ outcome }: { outcome: string }) => {
  const o = OUTCOME[outcome as Outcome] ?? { label: outcome, color: STATUS.neutral, icon: "" };
  return <Chip label={o.label} color={o.color} icon={o.icon} />;
};

export const SeverityChip = ({ severity }: { severity: string }) => {
  const s = SEVERITY[severity as Severity] ?? { label: severity, color: STATUS.neutral, icon: "" };
  return <Chip label={s.label} color={s.color} icon={s.icon} />;
};

export const StatusChip = ({ status }: { status: string }) => {
  const s = FINDING_STATUS[status as FindingStatus] ?? { label: status, color: STATUS.neutral };
  return <Chip label={s.label} color={s.color} />;
};

export function Kpi({ label, value, foot, icon, iconBg, valueColor, heroBg }: {
  label: string; value: string; foot: string; icon: string; iconBg?: string; valueColor?: string; heroBg?: string;
}) {
  return (
    <div
      className={cx("relative min-h-[150px] rounded-card p-5", heroBg ? "text-[#1a0f0e]" : "border border-line bg-card")}
      style={heroBg ? { background: heroBg } : undefined}
    >
      <div
        className="absolute right-4 top-4 flex h-10 w-10 items-center justify-center rounded-full text-base font-bold"
        style={heroBg ? { background: "#1a0f0e", color: heroBg } : { background: iconBg, color: "#0a0a0b" }}
        aria-hidden
      >
        {icon}
      </div>
      <div className={cx("pr-12 text-[0.95rem]", heroBg ? "text-[#2a1412]" : "text-soft")}>{label}</div>
      <div className="mb-1 mt-3 text-[2.4rem] font-bold leading-none" style={valueColor ? { color: valueColor } : undefined}>
        {value}
      </div>
      <div className={cx("text-sm", heroBg ? "text-[#2a1412]" : "text-muted")}>{foot}</div>
    </div>
  );
}

export function Mini({ label, value, icon }: { label: string; value: string; icon: string }) {
  return (
    <div className="flex min-h-[92px] items-center gap-4 rounded-card border border-line bg-card px-5">
      <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full border-[3px] border-line-strong text-lg text-[#cfcfcf]" aria-hidden>
        {icon}
      </div>
      <div>
        <div className="text-sm text-muted">{label}</div>
        <div className="text-[1.75rem] font-bold leading-tight">{value}</div>
      </div>
    </div>
  );
}

export function RowItem({ name, num, color, icon }: { name: React.ReactNode; num: React.ReactNode; color: string; icon: string }) {
  return (
    <div className="flex items-center gap-3 border-b border-line py-2.5 last:border-b-0">
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold text-[#0a0a0b]"
        style={{ background: color }} aria-hidden>
        {icon}
      </div>
      <div className="flex-1">{name}</div>
      <div className="font-semibold">{num}</div>
    </div>
  );
}

// --------------------------------------------------------------------------- controls

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger" | "ghost";
  loading?: boolean;
  size?: "sm" | "md";
};

export function Button({ variant = "secondary", loading, size = "md", className, children, disabled, ...rest }: ButtonProps) {
  const styles = {
    primary: "bg-accent text-white hover:bg-[#4a9bf0] border-transparent",
    secondary: "bg-card-2 text-text hover:bg-hover border-line-strong",
    danger: "bg-transparent text-[#ff8a8a] hover:bg-[#2a1416] border-[#5a2326]",
    ghost: "bg-transparent text-soft hover:bg-hover border-transparent",
  }[variant];
  return (
    <button
      className={cx(
        "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-full border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "px-3 py-1 text-xs" : "px-4 py-2 text-sm",
        styles, className,
      )}
      disabled={disabled || loading}
      {...rest}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Label({ children, hint }: { children: React.ReactNode; hint?: string }) {
  return (
    <span className="mb-1 block text-sm text-soft">
      {children}
      {hint && <span className="ml-1 text-muted">({hint})</span>}
    </span>
  );
}

export function Checkbox({ label, checked, onChange, disabled }: {
  label: React.ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-2.5 text-sm text-soft">
      <input type="checkbox" className="mt-0.5 shrink-0" checked={checked} disabled={disabled}
        onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: {
  tabs: { id: T; label: string; count?: number }[]; value: T; onChange: (v: T) => void;
}) {
  return (
    <div className="mb-4 flex flex-wrap gap-1 border-b border-line" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cx(
            "-mb-px border-b-2 px-4 py-2 text-sm transition-colors",
            value === t.id ? "border-accent text-text" : "border-transparent text-muted hover:text-soft",
          )}>
          {t.label}
          {t.count != null && <span className="ml-1.5 text-xs text-muted">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Toggle buttons for filtering by a set of values. */
export function FilterChips<T extends string>({ label, options, selected, onChange }: {
  label: string; options: { id: T; label: string }[]; selected: T[]; onChange: (v: T[]) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-sm text-muted">{label}</span>
      {options.map((o) => {
        const on = selected.includes(o.id);
        return (
          <button key={o.id} aria-pressed={on}
            onClick={() => onChange(on ? selected.filter((x) => x !== o.id) : [...selected, o.id])}
            className={cx(
              "rounded-full border px-3 py-1 text-xs transition-colors",
              on ? "border-accent bg-[#13253f] text-accent-soft" : "border-line-strong text-muted hover:text-soft",
            )}>
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function Collapsible({ title, right, defaultOpen = false, children }: {
  title: React.ReactNode; right?: React.ReactNode; defaultOpen?: boolean; children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-2xl border border-line bg-card">
      <button className="flex w-full items-center gap-3 px-4 py-3 text-left" onClick={() => setOpen(!open)}
        aria-expanded={open}>
        <ChevronDown className={cx("h-4 w-4 shrink-0 text-muted transition-transform", !open && "-rotate-90")} aria-hidden />
        <div className="min-w-0 flex-1">{title}</div>
        {right}
      </button>
      {open && <div className="border-t border-line px-4 py-4">{children}</div>}
    </div>
  );
}

// --------------------------------------------------------------------------- feedback

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-8 text-sm text-muted">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const problems = error instanceof ApiError ? error.problems : [];
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="my-3 rounded-2xl border border-[#5a2326] bg-[#1f1012] px-4 py-3 text-sm text-[#ffb4b4]" role="alert">
      <div>{message}</div>
      {problems.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {problems.map((p) => <li key={p}>{p}</li>)}
        </ul>
      )}
    </div>
  );
}

export function Success({ children }: { children: React.ReactNode }) {
  return (
    <div className="my-3 rounded-2xl border border-[#1d4a26] bg-[#0f1d12] px-4 py-3 text-sm text-[#9fe3ac]" role="status">
      {children}
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="rounded-2xl border border-dashed border-line-strong px-4 py-8 text-center text-sm text-muted">{children}</div>;
}

// --------------------------------------------------------------------------- tables

export function Table({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={cx("overflow-auto rounded-2xl border border-line", className)}>
      <table className="w-full border-collapse text-sm">{children}</table>
    </div>
  );
}

export function Th({ children, className }: { children?: React.ReactNode; className?: string }) {
  return (
    <th className={cx("sticky top-0 z-10 border-b border-line bg-card-2 px-3 py-2 text-left text-xs font-medium uppercase tracking-wide text-muted", className)}>
      {children}
    </th>
  );
}

export function Td({ children, className, ...rest }: React.TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cx("border-b border-line px-3 py-2 align-top", className)} {...rest}>{children}</td>;
}

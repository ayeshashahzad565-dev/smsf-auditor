"use client";

import { AlertTriangle, BookOpen, Briefcase, ClipboardCheck, FileText, Gauge, History, Landmark, ListChecks, Scale, Settings2, Sparkles } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSyncExternalStore } from "react";
import { setUser, subscribeUser } from "@/lib/api/client";
import { useCurrentAuditId } from "@/lib/current";
import { useHealth } from "@/lib/hooks";
import { cx } from "../ui";

const AUDIT_PAGES = [
  { href: "", label: "Dashboard", icon: Gauge },
  { href: "/engagement", label: "Engagement details", icon: Settings2 },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/financial", label: "Financial audit (Part A)", icon: Landmark },
  { href: "/compliance", label: "Compliance (Part B)", icon: Scale },
  { href: "/anomalies", label: "Anomalies", icon: AlertTriangle },
  { href: "/findings", label: "Findings review", icon: ListChecks },
  { href: "/reports", label: "Reports & sign-off", icon: ClipboardCheck },
  { href: "/trail", label: "Audit trail", icon: History },
];

function NavLink({ href, label, icon: Icon, active, disabled }: {
  href: string; label: string; icon: React.ComponentType<{ className?: string }>; active: boolean; disabled?: boolean;
}) {
  if (disabled) {
    return (
      <span className="flex cursor-not-allowed items-center gap-3 rounded-2xl px-3 py-2 text-sm text-[#5c5c60]">
        <Icon className="h-4 w-4" /> {label}
      </span>
    );
  }
  return (
    <Link href={href} aria-current={active ? "page" : undefined}
      className={cx(
        "flex items-center gap-3 rounded-2xl px-3 py-2 text-sm transition-colors",
        active ? "bg-hover text-text shadow-[inset_3px_0_0_var(--color-accent)]" : "text-soft hover:bg-[#1b1b1e]",
      )}>
      <Icon className="h-4 w-4 shrink-0" /> {label}
    </Link>
  );
}

function UserBox() {
  // Stored in this browser; "auditor" until the page has loaded on the client.
  const name = useSyncExternalStore(subscribeUser, () => window.localStorage.getItem("smsf-user") ?? "", () => "auditor");
  return (
    <label className="block">
      <span className="mb-1 block text-xs text-muted">Signed in as</span>
      <input className="field" value={name}
        placeholder="auditor" onChange={(e) => setUser(e.target.value)}
        title="Recorded against every action in the audit trail. Real logins replace this in roadmap Phase 4." />
    </label>
  );
}

function SystemStatus() {
  const { data: h, isError } = useHealth();
  if (isError) return <div className="text-xs text-[#ff8a8a]">API offline</div>;
  if (!h) return null;
  const rules = h.approved_rules;
  return (
    <div className="space-y-1 text-xs text-muted">
      <div className="flex justify-between"><span>API</span>
        <span className="text-text">Online <span className="ml-1 inline-block h-2 w-2 rounded-full bg-accent" /></span></div>
      <div className="flex justify-between gap-2"><span>AI for fund data</span>
        <span className="truncate text-soft" title={h.llm_for_client_data}>{h.llm_for_client_data}</span></div>
      <div className="flex justify-between"><span>Firm AI rules</span>
        <span className={rules.in_prompts ? "text-good" : "text-warning"}>
          {rules.in_prompts ? `approved v${rules.version}` : rules.status}
        </span></div>
      <div className="flex justify-between"><span>OCR · Knowledge</span>
        <span className="text-soft">{h.ocr_available ? "on" : "off"} · {h.knowledge_passages} passages</span></div>
    </div>
  );
}

export function Sidebar() {
  const pathname = usePathname();
  const auditId = useCurrentAuditId();
  const base = auditId != null ? `/audits/${auditId}` : null;

  return (
    <aside className="sticky top-0 flex h-screen w-64 shrink-0 flex-col border-r border-line bg-sidebar px-4 py-5">
      <Link href="/" className="mb-1 text-[1.45rem] font-extrabold tracking-wide">
        SMSF<span className="text-accent">.</span>AUDIT
      </Link>
      <p className="mb-5 text-xs text-muted">AI-assisted audit support for approved SMSF auditors</p>

      <nav className="flex-1 space-y-1 overflow-y-auto">
        <NavLink href="/engagements" label="Engagements" icon={Briefcase} active={pathname === "/engagements"} />
        <div className="px-3 pb-1 pt-4 text-[11px] font-medium uppercase tracking-wider text-[#6f6f74]">This engagement</div>
        {AUDIT_PAGES.map((p) => {
          const href = base ? `${base}${p.href}` : "#";
          return <NavLink key={p.label} href={href} label={p.label} icon={p.icon} disabled={!base}
            active={base != null && pathname === `${base}${p.href}`} />;
        })}
        <div className="px-3 pb-1 pt-4 text-[11px] font-medium uppercase tracking-wider text-[#6f6f74]">Reference</div>
        <NavLink href="/knowledge" label="Knowledge base" icon={BookOpen} active={pathname === "/knowledge"} />
        <NavLink href="/research" label="Regulatory research" icon={Sparkles} active={pathname === "/research"} />
      </nav>

      <div className="space-y-4 border-t border-line pt-4">
        <UserBox />
        <SystemStatus />
      </div>
    </aside>
  );
}

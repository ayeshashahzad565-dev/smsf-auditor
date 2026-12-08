"use client";

import { Play, Sparkles } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { rememberAudit, useCurrentAuditId } from "@/lib/current";
import { useAudits, useFunds, useHealth, useRunTests, useSeedDemo } from "@/lib/hooks";
import { Button, ErrorBox } from "../ui";

function RunTests({ auditId, locked }: { auditId: number; locked: boolean }) {
  const run = useRunTests(auditId);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    if (!note) return;
    const t = setTimeout(() => setNote(null), 6000);
    return () => clearTimeout(t);
  }, [note]);
  return (
    <div className="flex items-center gap-3">
      {note && <span className="text-sm text-good" role="status">{note}</span>}
      <Button variant="primary" loading={run.isPending} disabled={locked}
        title={locked ? "Signed off: the engagement is locked" : undefined}
        onClick={() => run.mutate(undefined, {
          onSuccess: (r) => setNote(`${r.checks} tests run · ${r.new_findings} new finding(s)`),
        })}>
        {!run.isPending && <Play className="h-4 w-4" />} {run.isPending ? "Running tests…" : "Run all tests"}
      </Button>
      {run.error && <div className="absolute right-8 top-16 z-20 w-96"><ErrorBox error={run.error} /></div>}
    </div>
  );
}

export function TopBar() {
  const router = useRouter();
  const pathname = usePathname();
  const auditId = useCurrentAuditId();
  const health = useHealth();
  const { data: audits } = useAudits();
  const { data: funds } = useFunds();
  const seed = useSeedDemo();

  const currentAudit = audits?.find((a) => a.id === auditId);
  const fundName = (id: number) => funds?.find((f) => f.id === id)?.name ?? `Fund ${id}`;
  const subpage = pathname.startsWith("/audits/") ? pathname.split("/").slice(3).join("/") : "";

  if (health.isError) {
    return (
      <div className="border-b border-line bg-[#1f1012] px-8 py-3 text-sm text-[#ffb4b4]">
        The audit API is not reachable. Start it with <code className="rounded bg-black/40 px-1.5">scripts/mac/start.sh</code>,
        or for development <code className="rounded bg-black/40 px-1.5">uvicorn smsf_auditor.api.main:app --reload</code>.
      </div>
    );
  }

  return (
    <div className="sticky top-0 z-30 border-b border-line bg-bg/90 backdrop-blur">
      <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-3 px-8 py-3">
        <select className="field max-w-md" aria-label="Engagement" value={auditId ?? ""}
          onChange={(e) => {
            const id = Number(e.target.value);
            rememberAudit(id);
            router.push(`/audits/${id}${subpage ? `/${subpage}` : ""}`);
          }}>
          {auditId == null && <option value="">Select an engagement…</option>}
          {(audits ?? []).map((a) => (
            <option key={a.id} value={a.id}>{fundName(a.fund_id)} · FY{a.financial_year}</option>
          ))}
        </select>
        <div className="flex-1" />
        <Button loading={seed.isPending} title="Creates a fictional fund, renders its documents as PDFs, extracts them and runs every test."
          onClick={() => seed.mutate(undefined, {
            onSuccess: (r) => { rememberAudit(r.audit_id); router.push(`/audits/${r.audit_id}`); },
          })}>
          {!seed.isPending && <Sparkles className="h-4 w-4" />} {seed.isPending ? "Building demo…" : "Load synthetic demo"}
        </Button>
        {auditId != null && currentAudit && <RunTests auditId={auditId} locked={!!currentAudit.signed_off_at} />}
      </div>
      {seed.error && <div className="px-8"><ErrorBox error={seed.error} /></div>}
    </div>
  );
}

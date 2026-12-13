"use client";

import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { useState } from "react";
import {
  Button, Card, Checkbox, Collapsible, ErrorBox, Label, Notice, PageHeader, PanelTitle, Spinner, Success, Table, Td, Th,
} from "@/components/ui";
import { download } from "@/lib/api/client";
import { useAuditId } from "@/lib/current";
import { dateTime, sentence } from "@/lib/format";
import { useAudit, useSignOff, useWorkingPapers } from "@/lib/hooks";
import type { Audit } from "@/lib/types";

const REPORTS = [
  { kind: "audit-report", label: "Draft audit report", sub: "Part A and Part B" },
  { kind: "acr", label: "Draft contravention report", sub: "ACR, for the auditor to consider" },
  { kind: "management-letter", label: "Draft management letter", sub: "Matters for the trustees" },
  { kind: "working-papers", label: "Working paper pack", sub: "A1 to E2, evidence-linked" },
];

const EXPORTS = [
  { kind: "working-papers", label: "Working papers", sub: "Index and one sheet per paper, with conclusion cells" },
  { kind: "findings-register", label: "Findings register", sub: "Every finding, its evidence, citations and review" },
  { kind: "financial-schedules", label: "Financial schedules", sub: "Bank lead, transactions, investments, members" },
];

function ExportCard({ auditId, kind, label, sub }: { auditId: number; kind: string; label: string; sub: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <Card>
      <FileSpreadsheet className="mb-3 h-6 w-6 text-accent" aria-hidden />
      <div className="font-semibold">{label}</div>
      <div className="mb-4 text-sm text-muted">{sub}</div>
      <Button className="w-full" loading={busy} onClick={async () => {
        setBusy(true); setError(null);
        try { await download(`/audits/${auditId}/exports/${kind}.xlsx`, `${kind}.xlsx`); } catch (e) { setError(e); }
        setBusy(false);
      }}>{!busy && <Download className="h-4 w-4" />} {busy ? "Generating…" : "Download Excel"}</Button>
      <ErrorBox error={error} />
    </Card>
  );
}

function ReportCard({ auditId, kind, label, sub }: { auditId: number; kind: string; label: string; sub: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <Card>
      <FileText className="mb-3 h-6 w-6 text-accent" aria-hidden />
      <div className="font-semibold">{label}</div>
      <div className="mb-4 text-sm text-muted">{sub}</div>
      <Button className="w-full" loading={busy} onClick={async () => {
        setBusy(true); setError(null);
        try { await download(`/audits/${auditId}/reports/${kind}.pdf`, `${kind}.pdf`); } catch (e) { setError(e); }
        setBusy(false);
      }}>{!busy && <Download className="h-4 w-4" />} {busy ? "Generating…" : "Generate PDF"}</Button>
      <ErrorBox error={error} />
    </Card>
  );
}

function cell(v: unknown) {
  if (v == null) return "–";
  if (Array.isArray(v)) return v.join("; ");
  if (typeof v === "number") return v.toLocaleString("en-AU", { maximumFractionDigits: 2 });
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function WorkingPapersList({ auditId }: { auditId: number }) {
  const { data: wp, isLoading } = useWorkingPapers(auditId);
  if (isLoading || !wp) return <Spinner />;
  return (
    <>
      <p className="mb-3 text-sm text-muted">Prepared by {wp.prepared_by} on {wp.prepared_at}</p>
      <div className="space-y-2">
        {wp.papers.map((p) => {
          const cols = [...new Set(p.results.flatMap((r) => Object.keys(r)))].filter((c) => c !== "evidence");
          return (
            <Collapsible key={p.ref} title={<span><b className="mr-2 font-mono">{p.ref}</b>{p.title}</span>}
              right={<span className="text-xs text-muted">{p.results.length} result(s)</span>}>
              <p className="mb-2 text-sm"><b>Objective.</b> {p.objective}</p>
              <p className="mb-3 text-sm"><b>Procedures (automated).</b> {p.procedures.join("; ")}</p>
              {p.results.length > 0 && (
                <Table>
                  <thead><tr>{cols.map((c) => <Th key={c}>{sentence(c)}</Th>)}</tr></thead>
                  <tbody>{p.results.map((r, i) => (
                    <tr key={i}>{cols.map((c) => <Td key={c} className="text-soft">{cell(r[c])}</Td>)}</tr>
                  ))}</tbody>
                </Table>
              )}
            </Collapsible>
          );
        })}
      </div>
    </>
  );
}

const OPINIONS = ["unmodified", "qualified", "adverse", "disclaimer"] as const;
type Opinion = (typeof OPINIONS)[number];

function SignOff({ audit }: { audit: Audit }) {
  const signOff = useSignOff(audit.id);
  const [name, setName] = useState(audit.auditor_name ?? "");
  const [san, setSan] = useState(audit.auditor_san ?? "");
  const [partA, setPartA] = useState<Opinion | "">("");
  const [partB, setPartB] = useState<Opinion | "">("");
  const [basis, setBasis] = useState("");
  const [declaration, setDeclaration] = useState(false);

  if (audit.signed_off_at) {
    return (
      <Success>
        Signed off by {audit.signed_off_by} (SAN {audit.auditor_san}) on {dateTime(audit.signed_off_at)}.
        Part A: {audit.part_a_opinion} · Part B: {audit.part_b_opinion}. The engagement is locked.
      </Success>
    );
  }
  return (
    <form className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      if (!partA || !partB) return;
      signOff.mutate({ auditor_name: name, auditor_san: san, part_a_opinion: partA, part_b_opinion: partB,
        opinion_basis: basis, declaration });
    }}>
      <p className="text-sm text-muted">The system checks readiness: independence confirmed, tests current, high-severity findings reviewed and figures confirmed. It does not suggest or choose the opinion.</p>
      <div className="grid gap-4 md:grid-cols-2">
        <label><Label>Approved SMSF auditor name</Label>
          <input className="field" required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <label><Label hint="9 digits">SAN</Label>
          <input className="field" required inputMode="numeric" pattern="\d{9}" value={san} onChange={(e) => setSan(e.target.value)} /></label>
        <label><Label>Part A opinion (your judgement)</Label>
          <select className="field" required value={partA} onChange={(e) => setPartA(e.target.value as Opinion)}>
            <option value="">Select…</option>{OPINIONS.map((o) => <option key={o} value={o}>{sentence(o)}</option>)}
          </select></label>
        <label><Label>Part B opinion (your judgement)</Label>
          <select className="field" required value={partB} onChange={(e) => setPartB(e.target.value as Opinion)}>
            <option value="">Select…</option>{OPINIONS.map((o) => <option key={o} value={o}>{sentence(o)}</option>)}
          </select></label>
      </div>
      <label className="block"><Label>Basis for opinion</Label>
        <textarea className="field min-h-28" required minLength={10} value={basis} onChange={(e) => setBasis(e.target.value)} /></label>
      <Checkbox checked={declaration} onChange={setDeclaration}
        label="I am the ASIC-registered approved SMSF auditor for this engagement and these opinions are my own professional judgement." />
      <ErrorBox error={signOff.error} />
      <Button variant="primary" type="submit" loading={signOff.isPending}>Record sign-off</Button>
    </form>
  );
}

export default function ReportsPage() {
  const id = useAuditId();
  const { data: audit } = useAudit(id);
  return (
    <>
      <PageHeader title="Working papers & reports" sub="Evidence-linked documentation and draft reports for auditor review" />
      <Notice>Reports are drafts watermarked &ldquo;DRAFT - NOT AN AUDIT OPINION&rdquo; until the approved auditor records their own opinions below. The final report must be issued in the ATO approved form.</Notice>
      <div className="mb-7 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {REPORTS.map((r) => <ReportCard key={r.kind} auditId={id} {...r} />)}
      </div>
      <h2 className="mb-3 text-lg font-semibold">Excel exports</h2>
      <div className="mb-7 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {EXPORTS.map((r) => <ExportCard key={r.kind} auditId={id} {...r} />)}
      </div>
      <h2 className="mb-3 text-lg font-semibold">Working papers</h2>
      <WorkingPapersList auditId={id} />
      <Card className="mt-7">
        <PanelTitle title="Auditor sign-off" sub="Records the approved auditor's own opinions and locks the engagement" />
        {audit ? <SignOff key={audit.id} audit={audit} /> : <Spinner />}
      </Card>
    </>
  );
}

"use client";

import { Sparkles } from "lucide-react";
import { useState } from "react";
import { EvidenceList } from "@/components/evidence";
import {
  Button, Card, Chip, Collapsible, Empty, ErrorBox, FilterChips, Label, PageHeader, SeverityChip, Spinner, StatusChip,
} from "@/components/ui";
import { useAuditId } from "@/lib/current";
import { dateTime, money } from "@/lib/format";
import { useAudit, useExplainFinding, useFindings, useHealth, useReviewFinding } from "@/lib/hooks";
import { STATUS } from "@/lib/theme";
import type { AcrScreening, Citation, Evidence, Finding, FindingStatus, Severity } from "@/lib/types";

const PARTS = [{ id: "A", label: "Part A financial" }, { id: "B", label: "Part B compliance" }, { id: "analytics", label: "Analytics" }];

function Explanation({ finding, auditId, locked }: { finding: Finding; auditId: number; locked: boolean }) {
  const explain = useExplainFinding(auditId);
  const isAi = finding.ai_provider != null && finding.ai_provider !== "template";
  const { data: health } = useHealth();
  const modelOffline = health?.llm_for_client_data === "offline";
  return (
    <div className="rounded-xl border border-[#23395a] bg-[#121a26] px-4 py-3 text-sm">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">
          {isAi ? "AI-generated explanation" : "Template explanation"}
          {finding.ai_provider && <span className="ml-1 font-normal text-muted">({finding.ai_provider})</span>}
        </span>
        {!locked && (
          <Button size="sm" loading={explain.isPending} onClick={() => explain.mutate(finding.id)}>
            {!explain.isPending && <Sparkles className="h-3.5 w-3.5" />}
            {explain.isPending ? "Asking the local model…" : isAi ? "Regenerate" : "Explain with AI"}
          </Button>
        )}
      </div>
      <p className="text-soft">{finding.ai_explanation ?? "No explanation yet."}</p>
      {isAi && <p className="mt-1 text-xs text-muted">Verify before relying on it.</p>}
      {!isAi && modelOffline && !locked && (
        <p className="mt-1 text-xs text-muted">The local model is not running, so only the template explanation is available. Start Ollama to get AI explanations.</p>
      )}
      <ErrorBox error={explain.error} />
    </div>
  );
}

function Sources({ citations }: { citations: Citation[] }) {
  if (!citations.length) return <p className="text-sm text-muted">No sources matched.</p>;
  return (
    <div className="space-y-2">
      {citations.map((c) => (
        <details key={c.id} className="rounded-lg border-l-[3px] border-accent bg-[#18181b] px-3 py-2 text-sm">
          <summary className="cursor-pointer">
            <b>[{c.reference}]</b> {c.title}
            <div className="text-xs text-muted">{c.source}</div>
          </summary>
          <p className="mt-2 text-soft">{c.text}</p>
          <p className="mt-1 text-xs text-muted">Retrieval summary: verify against the authoritative source.</p>
        </details>
      ))}
    </div>
  );
}

function ReviewForm({ finding, auditId, locked }: { finding: Finding; auditId: number; locked: boolean }) {
  const review = useReviewFinding(auditId);
  const [status, setStatus] = useState(finding.status as FindingStatus);
  const [severity, setSeverity] = useState(finding.severity as Severity);
  const [notes, setNotes] = useState(finding.auditor_notes ?? "");
  return (
    <form className="space-y-3 rounded-xl border border-line bg-card-2 p-4" onSubmit={(e) => {
      e.preventDefault();
      review.mutate({ findingId: finding.id, body: { status, severity, auditor_notes: notes || null } });
    }}>
      <fieldset disabled={locked} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <label><Label>Auditor review</Label>
            <select className="field" value={status} onChange={(e) => setStatus(e.target.value as FindingStatus)}>
              <option value="open">Open</option><option value="confirmed">Confirmed</option>
              <option value="dismissed">Dismissed</option><option value="rectified">Rectified</option>
            </select></label>
          <label><Label>Severity</Label>
            <select className="field" value={severity} onChange={(e) => setSeverity(e.target.value as Severity)}>
              <option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
            </select></label>
        </div>
        <label className="block"><Label>Auditor notes: work performed, conclusion, rectification</Label>
          <textarea className="field min-h-24" value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      </fieldset>
      {finding.reviewed_by && <p className="text-xs text-muted">Last reviewed by {finding.reviewed_by}, {dateTime(finding.reviewed_at)}</p>}
      <ErrorBox error={review.error} />
      {!locked && <Button variant="primary" type="submit" loading={review.isPending}>Save review</Button>}
    </form>
  );
}

function FindingCard({ finding: f, auditId, locked }: { finding: Finding; auditId: number; locked: boolean }) {
  const acr = f.acr_screening as Partial<AcrScreening> & { criteria_met?: string[] };
  return (
    <Collapsible
      title={<div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-xs text-muted">#{f.id}</span>
        <span className="font-medium">{f.title}</span>
        {f.amount != null && <span className="text-sm text-muted">{money(f.amount)}</span>}
      </div>}
      right={<div className="flex shrink-0 gap-2"><SeverityChip severity={f.severity} /><StatusChip status={f.status} /></div>}>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <Chip label={f.kind === "insufficient_evidence" ? "Insufficient evidence" : "Exception"} color="#9c9c9c" />
        {f.provisions && <span className="text-muted">{f.provisions}</span>}
        <span className="text-xs text-muted">{f.rule_id}</span>
      </div>
      <p className="mb-2 text-sm"><b>What the test found.</b> {f.description}</p>
      {f.suggested_procedures && <p className="mb-3 text-sm"><b>Suggested procedures.</b> {f.suggested_procedures}</p>}
      <Explanation finding={f} auditId={auditId} locked={locked} />
      <div className="my-4 grid gap-5 lg:grid-cols-2">
        <div><div className="mb-1 text-sm font-medium">Evidence</div><EvidenceList items={f.evidence as Evidence[]} /></div>
        <div><div className="mb-1 text-sm font-medium">Sources</div><Sources citations={f.citations as Citation[]} /></div>
      </div>
      {acr.criteria_met && acr.criteria_met.length > 0 && (
        <div className="mb-4">
          <Chip label="ACR screening criteria met" color={STATUS.critical} icon="!" />
          <ul className="mt-1 list-disc pl-5 text-sm text-muted">{acr.criteria_met.map((c) => <li key={c}>{c}</li>)}</ul>
        </div>
      )}
      <ReviewForm key={`${f.id}-${f.status}-${f.severity}`} finding={f} auditId={auditId} locked={locked} />
    </Collapsible>
  );
}

export default function FindingsPage() {
  const id = useAuditId();
  const { data: findings, isLoading, error } = useFindings(id);
  const { data: audit } = useAudit(id);
  const [sev, setSev] = useState<Severity[]>(["high", "medium", "low"]);
  const [status, setStatus] = useState<FindingStatus[]>(["open", "confirmed"]);
  const [parts, setParts] = useState<string[]>(["A", "B", "analytics"]);
  if (isLoading) return <Spinner />;
  if (error) return <ErrorBox error={error} />;
  const all = findings ?? [];
  const shown = all.filter((f) => sev.includes(f.severity as Severity) && status.includes(f.status as FindingStatus) && parts.includes(f.part));
  const locked = !!audit?.signed_off_at;

  return (
    <>
      <PageHeader title="Findings review" sub="Evidence-linked findings for the approved auditor's judgement" />
      <Card className="mb-4 space-y-2 py-4">
        <FilterChips label="Severity" selected={sev} onChange={setSev}
          options={[{ id: "high", label: "High" }, { id: "medium", label: "Medium" }, { id: "low", label: "Low" }]} />
        <FilterChips label="Status" selected={status} onChange={setStatus}
          options={[{ id: "open", label: "Open" }, { id: "confirmed", label: "Confirmed" }, { id: "dismissed", label: "Dismissed" }, { id: "rectified", label: "Rectified" }]} />
        <FilterChips label="Area" selected={parts} onChange={setParts} options={PARTS} />
      </Card>
      <p className="mb-3 text-sm text-muted">{shown.length} of {all.length} active findings</p>
      {shown.length === 0 ? <Empty>No findings match these filters.</Empty> : (
        <div className="space-y-2">
          {shown.map((f) => <FindingCard key={f.id} finding={f} auditId={id} locked={locked} />)}
        </div>
      )}
    </>
  );
}

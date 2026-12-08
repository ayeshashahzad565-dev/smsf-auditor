"use client";

import { useEffect, useState } from "react";
import {
  Button, Card, Checkbox, Chip, ErrorBox, Label, PageHeader, PanelTitle, Spinner, Success, Table, Td, Th,
} from "@/components/ui";
import { useAuditId } from "@/lib/current";
import { date } from "@/lib/format";
import { useAudit, useFunds, useUpdateAudit } from "@/lib/hooks";
import { SERIES_BLUE, STATUS } from "@/lib/theme";
import type { Audit } from "@/lib/types";

const releaseText = (v: boolean | null | undefined) => (v == null ? "not evidenced" : v ? "met" : "not met");

function AuditForm({ audit }: { audit: Audit }) {
  const update = useUpdateAudit(audit.id);
  const locked = !!audit.signed_off_at;
  const [form, setForm] = useState({
    auditor_name: audit.auditor_name ?? "", auditor_san: audit.auditor_san ?? "",
    independence_confirmed: audit.independence_confirmed, independence_notes: audit.independence_notes ?? "",
    engagement_letter_received: audit.engagement_letter_received,
    representation_letter_received: audit.representation_letter_received,
    prior_year_unrectified_contraventions: audit.prior_year_unrectified_contraventions,
    materiality: +(audit.materiality_pct * 100).toFixed(2),
  });
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (saved) { const t = setTimeout(() => setSaved(false), 4000); return () => clearTimeout(t); } }, [saved]);
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });

  return (
    <form className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      update.mutate({
        auditor_name: form.auditor_name || null, auditor_san: form.auditor_san || null,
        independence_confirmed: form.independence_confirmed, independence_notes: form.independence_notes || null,
        engagement_letter_received: form.engagement_letter_received,
        representation_letter_received: form.representation_letter_received,
        prior_year_unrectified_contraventions: form.prior_year_unrectified_contraventions,
        materiality_pct: form.materiality / 100,
      }, { onSuccess: () => setSaved(true) });
    }}>
      <fieldset disabled={locked} className="space-y-4">
        <div className="grid gap-4 md:grid-cols-2">
          <label><Label>Approved SMSF auditor</Label>
            <input className="field" value={form.auditor_name} onChange={(e) => set({ auditor_name: e.target.value })} /></label>
          <label><Label hint="9 digits">SMSF Auditor Number (SAN)</Label>
            <input className="field" inputMode="numeric" value={form.auditor_san} onChange={(e) => set({ auditor_san: e.target.value })} /></label>
        </div>
        <Checkbox checked={form.independence_confirmed} onChange={(v) => set({ independence_confirmed: v })}
          label="I confirm I am independent of this fund and its trustees (APES 110), and that neither I nor my firm prepared its financial statements" />
        <label className="block"><Label>Independence notes: threats and safeguards</Label>
          <textarea className="field min-h-20" value={form.independence_notes} onChange={(e) => set({ independence_notes: e.target.value })} /></label>
        <Checkbox checked={form.engagement_letter_received} onChange={(v) => set({ engagement_letter_received: v })} label="Signed engagement letter received" />
        <Checkbox checked={form.representation_letter_received} onChange={(v) => set({ representation_letter_received: v })} label="Trustee representation letter received" />
        <Checkbox checked={form.prior_year_unrectified_contraventions} onChange={(v) => set({ prior_year_unrectified_contraventions: v })}
          label="Prior-year contravention reported and not yet rectified" />
        <label className="block max-w-xs"><Label hint="% of net assets">Performance materiality</Label>
          <input type="number" className="field" min={0.1} max={10} step={0.1} value={form.materiality}
            onChange={(e) => set({ materiality: Number(e.target.value) })} /></label>
      </fieldset>
      <ErrorBox error={update.error} />
      {saved && <Success>Saved.</Success>}
      {locked
        ? <p className="text-sm text-muted">This engagement is signed off and locked.</p>
        : <Button variant="primary" type="submit" loading={update.isPending}>Save engagement details</Button>}
    </form>
  );
}

export default function EngagementPage() {
  const id = useAuditId();
  const { data: audit, error } = useAudit(id);
  const { data: funds } = useFunds();
  if (error) return <ErrorBox error={error} />;
  if (!audit || !funds) return <Spinner />;
  const fund = funds.find((f) => f.id === audit.fund_id)!;
  const trustees = fund.trustees as { name: string; is_member?: boolean; appointed_date?: string; disqualified?: boolean }[];

  return (
    <>
      <PageHeader title="Engagement details" sub="Fund profile, auditor details and independence" />
      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <PanelTitle title={fund.name} sub={`ABN ${fund.abn ?? "–"} · ${fund.trustee_type} trustee${fund.corporate_trustee_name ? ` (${fund.corporate_trustee_name})` : ""} · established ${date(fund.establishment_date)}`} />
          <div className="mb-4 flex items-center gap-2 text-sm">
            <span className="text-muted">Data classification</span>
            <Chip label={fund.data_classification} color={fund.data_classification === "client" ? STATUS.warning : SERIES_BLUE} />
          </div>
          <p className="mb-4 text-sm text-muted">Text from client funds is only ever read by a local model (Ollama on this Mac or the private network), never a cloud AI.</p>
          <div className="mb-1 text-sm font-medium">Members</div>
          <Table className="mb-4">
            <thead><tr><Th>Name</Th><Th>Date of birth</Th><Th>TFN</Th><Th>Condition of release</Th><Th>Trustee</Th></tr></thead>
            <tbody>
              {fund.members.map((m) => (
                <tr key={m.id}><Td>{m.name}</Td><Td>{date(m.date_of_birth)}</Td><Td>{m.tfn_provided ? "Provided" : "Not provided"}</Td>
                  <Td>{releaseText(m.condition_of_release_met)}</Td><Td>{m.is_trustee ? "Yes" : "No"}</Td></tr>
              ))}
            </tbody>
          </Table>
          <div className="mb-1 text-sm font-medium">Trustees and directors</div>
          <Table className="mb-4">
            <thead><tr><Th>Name</Th><Th>Member</Th><Th>Appointed</Th><Th>Disqualified</Th></tr></thead>
            <tbody>
              {trustees.map((t) => (
                <tr key={t.name}><Td>{t.name}</Td><Td>{t.is_member === false ? "No" : "Yes"}</Td><Td>{date(t.appointed_date)}</Td>
                  <Td>{t.disqualified ? "Yes" : "No"}</Td></tr>
              ))}
            </tbody>
          </Table>
          <div className="text-sm"><span className="font-medium">Related parties</span>
            <span className="text-muted"> (used to match related-party transactions): </span>
            {fund.related_parties.length ? fund.related_parties.join(", ") : <span className="text-muted">none recorded</span>}</div>
        </Card>
        <Card>
          <PanelTitle title={`Audit FY${audit.financial_year}`} sub="Recorded against the engagement and checked at sign-off" />
          <AuditForm key={audit.id} audit={audit} />
        </Card>
      </div>
    </>
  );
}

"use client";

import { Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  Button, Card, Checkbox, Chip, Empty, ErrorBox, Label, Notice, PageHeader, PanelTitle, Spinner, Success, Table, Td, Th,
} from "@/components/ui";
import type { Schemas } from "@/lib/api/client";
import { rememberAudit } from "@/lib/current";
import { dateTime, sentence } from "@/lib/format";
import { useAudits, useCreateAudit, useCreateFund, useFunds } from "@/lib/hooks";
import { SERIES_BLUE, STATUS } from "@/lib/theme";

type MemberRow = { name: string; date_of_birth: string; tfn_provided: boolean; condition_of_release_met: "" | "yes" | "no"; is_trustee: boolean };
const blankMember = (): MemberRow => ({ name: "", date_of_birth: "", tfn_provided: true, condition_of_release_met: "", is_trustee: true });

function EngagementList() {
  const { data: audits, isLoading } = useAudits();
  const { data: funds } = useFunds();
  if (isLoading) return <Spinner />;
  if (!audits?.length) return <Empty>No engagements yet. Load the synthetic demo, or create a fund and an audit below.</Empty>;
  const fund = (id: number) => funds?.find((f) => f.id === id);
  return (
    <Table>
      <thead><tr><Th>Fund</Th><Th>Year</Th><Th>Data</Th><Th>Status</Th><Th>Auditor</Th><Th>Tests last run</Th></tr></thead>
      <tbody>
        {[...audits].sort((a, b) => b.id - a.id).map((a) => {
          const f = fund(a.fund_id);
          return (
            <tr key={a.id} className="hover:bg-card-2">
              <Td><Link href={`/audits/${a.id}`} onClick={() => rememberAudit(a.id)} className="font-medium text-accent-soft hover:underline">
                {f?.name ?? `Fund ${a.fund_id}`}</Link></Td>
              <Td>FY{a.financial_year}</Td>
              <Td>{f && <Chip label={f.data_classification} color={f.data_classification === "client" ? STATUS.warning : SERIES_BLUE} />}</Td>
              <Td>{sentence(a.status)}</Td>
              <Td>{a.auditor_name ?? <span className="text-muted">–</span>}</Td>
              <Td className="text-muted">{a.last_run_at ? dateTime(a.last_run_at) : "not yet run"}</Td>
            </tr>
          );
        })}
      </tbody>
    </Table>
  );
}

function NewFund() {
  const create = useCreateFund();
  const [name, setName] = useState("");
  const [abn, setAbn] = useState("");
  const [trusteeType, setTrusteeType] = useState<"corporate" | "individual">("corporate");
  const [corp, setCorp] = useState("");
  const [est, setEst] = useState("2015-07-01");
  const [cls, setCls] = useState<"synthetic" | "client">("synthetic");
  const [members, setMembers] = useState<MemberRow[]>([blankMember()]);
  const [related, setRelated] = useState("");
  const [created, setCreated] = useState<string | null>(null);

  const setMember = (i: number, patch: Partial<MemberRow>) =>
    setMembers(members.map((m, j) => (i === j ? { ...m, ...patch } : m)));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const mem = members.filter((m) => m.name.trim()).map((m) => ({
      name: m.name.trim(), date_of_birth: m.date_of_birth || null, tfn_provided: m.tfn_provided,
      condition_of_release_met: m.condition_of_release_met === "" ? null : m.condition_of_release_met === "yes",
      is_trustee: m.is_trustee,
    }));
    const body: Schemas["FundIn"] = {
      name: name.trim(), abn: abn || null, trustee_type: trusteeType, corporate_trustee_name: corp || null,
      establishment_date: est || null, data_classification: cls,
      trustees: mem.filter((m) => m.is_trustee).map((m) => ({ name: m.name, is_member: true, disqualified: false })),
      related_parties: related.split("\n").map((x) => x.trim()).filter(Boolean), members: mem,
    };
    create.mutate(body, {
      onSuccess: (f) => {
        setCreated(`Created ${f.name}. Now create an audit for it.`);
        setName(""); setAbn(""); setCorp(""); setMembers([blankMember()]); setRelated("");
      },
    });
  };

  return (
    <Card>
      <PanelTitle title="New fund" sub="Fund profile, members and related parties" />
      <Notice>Start with synthetic data. Real client records need logins, access controls and a privacy assessment first (roadmap Phase 4).</Notice>
      <form onSubmit={submit} className="space-y-4">
        <label className="block"><Label>Fund name</Label>
          <input className="field" required value={name} onChange={(e) => setName(e.target.value)} /></label>
        <div className="grid gap-4 md:grid-cols-3">
          <label><Label>ABN</Label><input className="field" value={abn} onChange={(e) => setAbn(e.target.value)} /></label>
          <label><Label>Trustee type</Label>
            <select className="field" value={trusteeType} onChange={(e) => setTrusteeType(e.target.value as typeof trusteeType)}>
              <option value="corporate">Corporate</option><option value="individual">Individual</option>
            </select></label>
          <label><Label>Corporate trustee name</Label>
            <input className="field" value={corp} disabled={trusteeType !== "corporate"} onChange={(e) => setCorp(e.target.value)} /></label>
          <label><Label>Establishment date</Label>
            <input type="date" className="field" value={est} onChange={(e) => setEst(e.target.value)} /></label>
          <label><Label>Data classification</Label>
            <select className="field" value={cls} onChange={(e) => setCls(e.target.value as typeof cls)}>
              <option value="synthetic">Synthetic</option><option value="client">Client</option>
            </select></label>
        </div>
        <div>
          <Label>Members</Label>
          <div className="space-y-2">
            {members.map((m, i) => (
              <div key={i} className="grid items-center gap-2 rounded-xl border border-line p-2 md:grid-cols-[1.3fr_1fr_1.3fr]">
                <input className="field" placeholder="Name" value={m.name} onChange={(e) => setMember(i, { name: e.target.value })} />
                <input type="date" className="field" aria-label="Date of birth" value={m.date_of_birth}
                  onChange={(e) => setMember(i, { date_of_birth: e.target.value })} />
                <select className="field" aria-label="Condition of release" value={m.condition_of_release_met}
                  onChange={(e) => setMember(i, { condition_of_release_met: e.target.value as MemberRow["condition_of_release_met"] })}>
                  <option value="">Release: not evidenced</option><option value="yes">Release: met</option><option value="no">Release: not met</option>
                </select>
                <div className="flex items-center gap-4 px-1 md:col-span-3">
                <Checkbox label="TFN provided" checked={m.tfn_provided} onChange={(v) => setMember(i, { tfn_provided: v })} />
                <Checkbox label="Trustee" checked={m.is_trustee} onChange={(v) => setMember(i, { is_trustee: v })} />
                <Button type="button" variant="ghost" size="sm" aria-label="Remove member" disabled={members.length === 1}
                  className="ml-auto"
                  onClick={() => setMembers(members.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /> Remove</Button>
                </div>
              </div>
            ))}
          </div>
          <Button type="button" size="sm" className="mt-2" onClick={() => setMembers([...members, blankMember()])}>
            <Plus className="h-3.5 w-3.5" /> Add member</Button>
        </div>
        <label className="block"><Label hint="one per line">Related parties: relatives, related companies and trusts</Label>
          <textarea className="field min-h-20" value={related} onChange={(e) => setRelated(e.target.value)} /></label>
        <ErrorBox error={create.error} />
        {created && <Success>{created}</Success>}
        <Button variant="primary" type="submit" loading={create.isPending}>Create fund</Button>
      </form>
    </Card>
  );
}

function NewAudit() {
  const router = useRouter();
  const { data: funds } = useFunds();
  const create = useCreateAudit();
  const [fundId, setFundId] = useState<number | "">("");
  const [fy, setFy] = useState(2026);
  const [mat, setMat] = useState(1);
  if (!funds?.length) return <Card><PanelTitle title="New audit" /><Empty>Create a fund first.</Empty></Card>;
  const selected = fundId === "" ? funds[funds.length - 1].id : fundId;
  return (
    <Card>
      <PanelTitle title="New audit" sub="An engagement for one fund and financial year" />
      <form className="space-y-4" onSubmit={(e) => {
        e.preventDefault();
        create.mutate({ fund_id: selected, financial_year: fy, materiality_pct: mat / 100 }, {
          onSuccess: (a) => { rememberAudit(a.id); router.push(`/audits/${a.id}/documents`); },
        });
      }}>
        <label className="block"><Label>Fund</Label>
          <select className="field" value={selected} onChange={(e) => setFundId(Number(e.target.value))}>
            {funds.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select></label>
        <label className="block"><Label hint="year in which 30 June falls">Financial year</Label>
          <input type="number" className="field" min={2015} max={2100} value={fy} onChange={(e) => setFy(Number(e.target.value))} /></label>
        <label className="block"><Label hint="% of net assets">Performance materiality</Label>
          <input type="number" className="field" min={0.1} max={10} step={0.1} value={mat} onChange={(e) => setMat(Number(e.target.value))} /></label>
        <ErrorBox error={create.error} />
        <Button variant="primary" type="submit" loading={create.isPending}>Create audit and upload documents</Button>
      </form>
    </Card>
  );
}

export default function EngagementsPage() {
  return (
    <>
      <PageHeader title="Engagements" sub="Funds and their audit engagements" />
      <div className="mb-6"><EngagementList /></div>
      <div className="grid gap-5 xl:grid-cols-[1.6fr_1fr]">
        <NewFund />
        <NewAudit />
      </div>
    </>
  );
}

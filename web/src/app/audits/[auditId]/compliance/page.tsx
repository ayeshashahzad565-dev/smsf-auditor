"use client";

import { useState } from "react";
import { CheckList } from "@/components/check-list";
import {
  Button, Card, Checkbox, Empty, ErrorBox, Label, Notice, PageHeader, PanelTitle, Spinner, Success, Table, Tabs, Td, Th, cx,
} from "@/components/ui";
import type { Schemas } from "@/lib/api/client";
import { useAuditId } from "@/lib/current";
import { date, money, titleCase } from "@/lib/format";
import { useAssets, useAudit, useChecks, useRules, useUpdateAssets } from "@/lib/hooks";
import { NOT_AN_OPINION } from "@/lib/theme";
import type { Asset } from "@/lib/types";

type Patch = Schemas["AssetPatch"];

const FLAGS: [keyof Asset & keyof Patch, string][] = [
  ["related_party", "Related party asset"], ["in_house_asset", "In-house asset"],
  ["acquired_from_related_party", "Acquired from a related party"], ["leased_to_related_party", "Leased to a related party"],
  ["business_real_property", "Business real property"], ["used_by_related_party", "Used by a related party"],
  ["encumbered", "Encumbered (charge or mortgage)"], ["lrba", "Held under an LRBA"],
];

function AssetCard({ asset, patch, onChange, locked }: {
  asset: Asset; patch: Patch; onChange: (p: Patch) => void; locked: boolean;
}) {
  const v = <K extends keyof Patch>(k: K) => (k in patch ? patch[k] : asset[k as keyof Asset]) as Patch[K];
  const set = (p: Patch) => onChange({ ...patch, ...p });
  const num = (s: string) => (s === "" ? null : Number(s));
  const dirty = Object.keys(patch).length > 0;
  return (
    <Card className={cx(dirty && "border-warning")}>
      <PanelTitle title={asset.name} sub={`${titleCase(asset.asset_class)} · reported ${money(asset.reported_value)}${asset.prior_year_value != null ? ` · prior year ${money(asset.prior_year_value)}` : ""}`} />
      <div className="mb-3 text-sm text-muted">
        Valuation: {asset.valuation_value != null ? `${money(asset.valuation_value)} on ${date(asset.valuation_date)} (${asset.valuation_source ?? "source not recorded"})` : "none linked"}
      </div>
      <fieldset disabled={locked} className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
        {FLAGS.map(([k, label]) => (
          <Checkbox key={k} label={label} checked={!!v(k)} onChange={(c) => set({ [k]: c })} />
        ))}
        <div className="flex items-center gap-2 text-sm text-soft">
          <span>Insured in the fund&apos;s name</span>
          <select className="field w-36 py-1" value={v("insured_in_fund_name") == null ? "" : v("insured_in_fund_name") ? "yes" : "no"}
            onChange={(e) => set({ insured_in_fund_name: e.target.value === "" ? null : e.target.value === "yes" })}>
            <option value="">Not evidenced</option><option value="yes">Yes</option><option value="no">No</option>
          </select>
        </div>
      </fieldset>
      <fieldset disabled={locked} className="mt-4 grid gap-3 sm:grid-cols-2">
        <label><Label>Registered owner</Label>
          <input className="field" value={v("registered_owner") ?? ""} onChange={(e) => set({ registered_owner: e.target.value || null })} /></label>
        <label><Label>Storage location</Label>
          <input className="field" value={v("storage_location") ?? ""} onChange={(e) => set({ storage_location: e.target.value || null })} /></label>
        <label><Label hint="per year">Annual rent</Label>
          <input type="number" step="0.01" className="field" value={v("annual_rent") ?? ""} onChange={(e) => set({ annual_rent: num(e.target.value) })} /></label>
        <label><Label hint="per year">Market rent</Label>
          <input type="number" step="0.01" className="field" value={v("market_rent") ?? ""} onChange={(e) => set({ market_rent: num(e.target.value) })} /></label>
      </fieldset>
    </Card>
  );
}

function AssetFacts({ auditId }: { auditId: number }) {
  const { data: assets, isLoading } = useAssets(auditId);
  const { data: audit } = useAudit(auditId);
  const update = useUpdateAssets(auditId);
  const [patches, setPatches] = useState<Record<number, Patch>>({});
  if (isLoading) return <Spinner />;
  if (!assets?.length) return <Empty>Upload an investment schedule or asset register.</Empty>;
  const changes = Object.entries(patches).filter(([, p]) => Object.keys(p).length).map(([id, patch]) => ({ id: Number(id), patch }));
  const locked = !!audit?.signed_off_at;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <p className="flex-1 text-sm text-muted">The facts the compliance tests rely on, from the investment schedule and valuations. Verify them against title searches, leases and registry records, correct them here, then re-run the tests.</p>
        {!locked && <Button variant="primary" disabled={!changes.length} loading={update.isPending}
          onClick={() => update.mutate(changes, { onSuccess: () => setPatches({}) })}>
          Save verified facts{changes.length ? ` (${changes.length} asset${changes.length > 1 ? "s" : ""})` : ""}</Button>}
      </div>
      <ErrorBox error={update.error} />
      {update.isSuccess && <Success>Saved. Re-run the tests.</Success>}
      <div className="grid gap-4 xl:grid-cols-2">
        {assets.map((a) => (
          <AssetCard key={a.id} asset={a} locked={locked} patch={patches[a.id] ?? {}}
            onChange={(p) => setPatches({ ...patches, [a.id]: p })} />
        ))}
      </div>
    </>
  );
}

function RuleCatalogue() {
  const { data: rules, isLoading } = useRules();
  if (isLoading) return <Spinner />;
  return (
    <Table>
      <thead><tr><Th>Rule</Th><Th>Title</Th><Th>Provisions</Th><Th>What it tests</Th></tr></thead>
      <tbody>
        {(rules ?? []).map((r) => (
          <tr key={r.id}><Td className="whitespace-nowrap font-mono text-xs">{r.id}</Td><Td>{r.title}</Td>
            <Td className="whitespace-nowrap text-muted">{r.provisions}</Td><Td className="text-soft">{r.description}</Td></tr>
        ))}
      </tbody>
    </Table>
  );
}

export default function CompliancePage() {
  const id = useAuditId();
  const { data: checks, isLoading } = useChecks(id, "compliance");
  const [tab, setTab] = useState<"tests" | "assets" | "rules">("tests");
  return (
    <>
      <PageHeader title="Compliance engine (Part B)" sub="Deterministic tests against SISA and SISR" />
      <Notice>{NOT_AN_OPINION} &ldquo;No exception identified&rdquo; means only that the automated test found none on the evidence available.</Notice>
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "tests", label: "Test results", count: checks?.length }, { id: "assets", label: "Asset facts" },
        { id: "rules", label: "Rule catalogue" },
      ]} />
      {tab === "tests" && (isLoading ? <Spinner /> : <CheckList checks={checks ?? []} />)}
      {tab === "assets" && <AssetFacts auditId={id} />}
      {tab === "rules" && <RuleCatalogue />}
    </>
  );
}

"use client";

import { AssetMixChart, OutcomesChart } from "@/components/charts";
import {
  Card, Chip, ErrorBox, Kpi, Mini, Notice, OutcomeChip, PageHeader, PanelTitle, RowItem, Spinner, Success,
} from "@/components/ui";
import { useAuditId } from "@/lib/current";
import { dateTime, money, pct, sentence } from "@/lib/format";
import { useAudit, useSummary } from "@/lib/hooks";
import { NOT_AN_OPINION, RISK_BG, SERIES_BLUE, SEVERITY, STATUS } from "@/lib/theme";
import type { Severity } from "@/lib/types";

export default function DashboardPage() {
  const id = useAuditId();
  const { data: s, error, isLoading } = useSummary(id);
  const { data: audit } = useAudit(id);
  if (isLoading) return <Spinner />;
  if (error || !s) return <ErrorBox error={error} />;

  const { risk, findings: fnd, checks: chk, documents: docs, financials: fin, acr_screening: acr } = s;
  const partBExceptions = s.provision_matrix.reduce((n, r) => n + r.exceptions, 0);
  const half = Math.ceil(s.provision_matrix.length / 2);

  return (
    <>
      <PageHeader title="Compliance & risk dashboard" sub={`${s.fund} · ${s.period} · ${sentence(s.status)}`}
        right={<Card className="px-5 py-3 text-center text-sm">Tests last run<br />
          <b>{s.last_run_at ? dateTime(s.last_run_at) : "not yet run"}</b></Card>} />
      <Notice>{NOT_AN_OPINION}</Notice>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <Kpi label="Automated risk indicator" value={String(risk.score)} foot={`${risk.label} · prioritisation aid`}
          icon="✱" heroBg={RISK_BG[risk.label]} />
        <Kpi label="Findings awaiting review" value={String(fnd.awaiting_review)} foot={`of ${fnd.active} active findings`}
          icon="!" iconBg={STATUS.serious} valueColor={STATUS.serious} />
        <Kpi label="Part B exceptions" value={String(partBExceptions)} foot="across SIS provisions tested"
          icon="§" iconBg={SERIES_BLUE} valueColor="#7fb5f5" />
        <Kpi label="Evidence coverage" value={pct(docs.evidence_coverage)}
          foot={`${docs.total} documents · ${docs.missing_types.length} type(s) missing`} icon="✓" iconBg={STATUS.good}
          valueColor={STATUS.good} />
      </div>
      <div className="mt-4 grid gap-4 md:grid-cols-3">
        <Mini label="Performance materiality" value={money(fin.performance_materiality)} icon="◎" />
        <Mini label="Insufficient-evidence items" value={String(fnd.insufficient_evidence)} icon="?" />
        <Mini label="Automated tests run" value={String(chk.total)} icon="✓" />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-[1.75fr_1fr]">
        <Card>
          <PanelTitle title="Test outcomes by module" sub="Count of automated test results" />
          <OutcomesChart byModule={chk.by_module} />
          {Object.keys(s.asset_mix).length > 0 && (
            <>
              <div className="mb-1 mt-5 font-semibold">Asset mix at year end</div>
              <AssetMixChart mix={s.asset_mix} />
            </>
          )}
        </Card>
        <div className="space-y-4">
          <Card>
            <PanelTitle title="Active findings" sub="By severity"
              right={<span className="rounded-full bg-[#13253f] px-3 py-1 text-xs text-accent-soft">{fnd.active} total</span>} />
            {(["high", "medium", "low"] as Severity[]).map((sev) => (
              <RowItem key={sev} name={SEVERITY[sev].label} num={fnd.by_severity[sev] ?? 0}
                color={SEVERITY[sev].color} icon={SEVERITY[sev].icon} />
            ))}
          </Card>
          <Card>
            <PanelTitle title="Contravention report screening" sub="ACR-style criteria · screening aid only" />
            <RowItem name="Potential contraventions" num={acr.candidate_count} color={STATUS.critical} icon="§" />
            <RowItem name="Total value" num={money(acr.total_value)} color={STATUS.serious} icon="$" />
            <RowItem name="Share of total assets" num={pct(acr.pct_of_total_assets, 1)} color={STATUS.warning} icon="%" />
            <div className="mt-3">
              {acr.suggest_auditor_consider_acr
                ? <Chip label="Criteria met: auditor to consider an ACR" color={STATUS.critical} icon="!" />
                : <Chip label="No screening criteria met" color={STATUS.good} icon="✓" />}
            </div>
            {acr.fund_level_criteria.length > 0 && (
              <ul className="mt-2 list-disc pl-5 text-sm text-muted">
                {acr.fund_level_criteria.map((c) => <li key={c}>{c}</li>)}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <h2 className="mb-3 mt-7 text-lg font-semibold">Part B provisions: automated results</h2>
      <div className="grid gap-4 lg:grid-cols-2">
        {[s.provision_matrix.slice(0, half), s.provision_matrix.slice(half)].map((rows, i) => (
          <Card key={i} className="py-2">
            {rows.map((r) => (
              <div key={r.provision} className="flex items-center gap-3 border-b border-line py-2.5 last:border-b-0">
                <div className="flex-1 text-sm"><b>{r.provision}</b> <span className="text-muted">{r.title}</span></div>
                <OutcomeChip outcome={r.automated_result} />
              </div>
            ))}
          </Card>
        ))}
      </div>

      <h2 className="mb-3 mt-7 text-lg font-semibold">Financial position</h2>
      <div className="grid gap-4 md:grid-cols-3">
        <Kpi label="Total assets" value={money(fin.total_assets)} foot="per financial statements" icon="Σ" iconBg={SERIES_BLUE} />
        <Kpi label="Net assets" value={money(fin.net_assets)}
          foot={fin.confirmed ? "figures confirmed by auditor" : "extracted: awaiting confirmation"} icon="="
          iconBg={fin.confirmed ? STATUS.good : STATUS.warning} />
        <Kpi label="Transactions analysed" value={s.transactions.toLocaleString("en-AU")} foot="from bank statements"
          icon="⇄" iconBg={SERIES_BLUE} />
      </div>
      {audit?.signed_off_at && (
        <Success>Signed off by {audit.signed_off_by}: Part A {audit.part_a_opinion}, Part B {audit.part_b_opinion}.</Success>
      )}
    </>
  );
}

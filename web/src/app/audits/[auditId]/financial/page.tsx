"use client";

import { useMemo, useState } from "react";
import { CheckList } from "@/components/check-list";
import {
  Button, Card, Chip, Empty, ErrorBox, Notice, PageHeader, PanelTitle, Spinner, Success, Table, Tabs, Td, Th, cx,
} from "@/components/ui";
import { useAuditId } from "@/lib/current";
import { date, money, titleCase } from "@/lib/format";
import { useAudit, useChecks, useMembers, useSaveFinancials, useTransactions, useUpdateTransaction } from "@/lib/hooks";
import { STATUS } from "@/lib/theme";
import type { Audit, FinancialFigure } from "@/lib/types";

const CATEGORIES = [
  "contribution", "pension_payment", "lump_sum_benefit", "dividend", "interest", "rent", "distribution", "tax",
  "audit_fee", "accounting_fee", "insurance", "investment_purchase", "investment_sale", "property_expense",
  "personal_expense", "loan", "transfer", "rollover", "uncategorised", "refund_or_reversal",
];

function Figures({ audit }: { audit: Audit }) {
  const save = useSaveFinancials(audit.id);
  const figures = audit.reported_financials as Record<string, FinancialFigure>;
  const [edits, setEdits] = useState<Record<string, string>>({});
  const locked = !!audit.signed_off_at;
  if (!Object.keys(figures).length) return <Empty>Upload the financial statements to extract their figures.</Empty>;

  const changed = Object.fromEntries(
    Object.entries(edits).filter(([k, v]) => v !== "" && Number(v) !== figures[k]?.current).map(([k, v]) => [k, Number(v)]),
  );
  return (
    <>
      <p className="mb-3 text-sm text-muted">Figures extracted from the financial statements. Correct any extraction errors, then confirm. Sign-off needs confirmed figures.</p>
      <div className="mb-3">{audit.financials_confirmed
        ? <Chip label="Confirmed by auditor" color={STATUS.good} icon="✓" />
        : <Chip label="Awaiting confirmation" color={STATUS.warning} icon="!" />}</div>
      <Table className="mb-4">
        <thead><tr><Th>Line</Th><Th className="text-right">Current year</Th><Th className="text-right">Prior year</Th><Th>Page</Th></tr></thead>
        <tbody>
          {Object.entries(figures).map(([key, f]) => (
            <tr key={key}>
              <Td>{f.label ?? titleCase(key)}</Td>
              <Td className="text-right">
                <input type="number" step="0.01" disabled={locked} aria-label={`${f.label ?? key} current year`}
                  className={cx("field w-44 text-right", key in changed && "border-warning")}
                  value={edits[key] ?? (f.current ?? "")} onChange={(e) => setEdits({ ...edits, [key]: e.target.value })} />
              </Td>
              <Td className="text-right text-muted">{money(f.prior)}</Td>
              <Td className="text-muted">{f.page ?? "–"}</Td>
            </tr>
          ))}
        </tbody>
      </Table>
      <ErrorBox error={save.error} />
      {save.isSuccess && <Success>Saved and confirmed. Re-run the tests.</Success>}
      {!locked && (
        <Button variant="primary" loading={save.isPending}
          onClick={() => save.mutate({ figures: changed, confirm: true }, { onSuccess: () => setEdits({}) })}>
          {Object.keys(changed).length ? `Save ${Object.keys(changed).length} correction(s) and confirm` : "Confirm figures"}
        </Button>
      )}
    </>
  );
}

function Transactions({ auditId }: { auditId: number }) {
  const { data: tx, isLoading } = useTransactions(auditId);
  const update = useUpdateTransaction(auditId);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [filter, setFilter] = useState("");
  const summary = useMemo(() => {
    const m = new Map<string, { count: number; sum: number }>();
    for (const t of tx ?? []) {
      const s = m.get(t.category) ?? { count: 0, sum: 0 };
      m.set(t.category, { count: s.count + 1, sum: s.sum + t.amount });
    }
    return [...m.entries()].sort((a, b) => a[1].sum - b[1].sum);
  }, [tx]);
  if (isLoading) return <Spinner />;
  if (!tx?.length) return <Empty>No bank transactions extracted yet.</Empty>;
  const changes = Object.entries(edits).filter(([id, c]) => tx.find((t) => t.id === Number(id))?.category !== c)
    .map(([id, category]) => ({ id: Number(id), category }));
  const shown = filter ? tx.filter((t) => `${t.description} ${t.category}`.toLowerCase().includes(filter.toLowerCase())) : tx;
  const categories = [...new Set([...CATEGORIES, ...tx.map((t) => t.category)])].sort();

  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <div>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <input className="field max-w-xs" placeholder="Filter by description or category" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <span className="text-sm text-muted">Categories drive the tests. Correct a category, save, then re-run the tests.</span>
          <div className="flex-1" />
          <Button variant="primary" disabled={!changes.length} loading={update.isPending}
            onClick={() => update.mutate(changes, { onSuccess: () => setEdits({}) })}>
            Save {changes.length || ""} change{changes.length === 1 ? "" : "s"}</Button>
        </div>
        <ErrorBox error={update.error} />
        {update.isSuccess && <Success>Saved. Re-run the tests.</Success>}
        <Table className="max-h-[620px]">
          <thead><tr><Th>Date</Th><Th>Description</Th><Th className="text-right">Amount</Th><Th className="text-right">Balance</Th><Th>Category</Th><Th>Page</Th></tr></thead>
          <tbody>
            {shown.map((t) => {
              const value = edits[t.id] ?? t.category;
              return (
                <tr key={t.id} className="hover:bg-card-2">
                  <Td className="whitespace-nowrap">{date(t.txn_date)}</Td>
                  <Td>{t.description}</Td>
                  <Td className={cx("whitespace-nowrap text-right tabular-nums", t.amount < 0 ? "text-[#ff9b9b]" : "text-[#9fe3ac]")}>{money(t.amount)}</Td>
                  <Td className="whitespace-nowrap text-right tabular-nums text-muted">{money(t.balance)}</Td>
                  <Td>
                    <select aria-label={`Category for ${t.description}`} className={cx("field py-1", value !== t.category && "border-warning")}
                      value={value} onChange={(e) => setEdits({ ...edits, [t.id]: e.target.value })}>
                      {categories.map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}
                    </select>
                  </Td>
                  <Td className="text-muted">{t.page ?? "–"}</Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </div>
      <Card className="self-start">
        <PanelTitle title="By category" sub={`${tx.length} transactions`} />
        <Table>
          <thead><tr><Th>Category</Th><Th className="text-right">Count</Th><Th className="text-right">Total</Th></tr></thead>
          <tbody>
            {summary.map(([c, s]) => (
              <tr key={c}><Td>{titleCase(c)}</Td><Td className="text-right">{s.count}</Td>
                <Td className="whitespace-nowrap text-right tabular-nums">{money(s.sum)}</Td></tr>
            ))}
          </tbody>
        </Table>
      </Card>
    </div>
  );
}

const BALANCE_FIELDS: [string, string][] = [
  ["opening_balance", "Opening balance"], ["concessional_contributions", "Concessional contributions"],
  ["non_concessional_contributions", "Non-concessional contributions"], ["investment_earnings", "Investment earnings"],
  ["lump_sum_benefits", "Lump sum benefits"], ["pension_payments", "Pension payments"],
  ["taxes_and_expenses", "Taxes and expenses"], ["closing_balance", "Closing balance"],
  ["pension_balance_1_july", "Pension balance at 1 July"], ["total_super_balance_prior_30_june", "Total super balance (prior 30 June)"],
];

function Members({ auditId }: { auditId: number }) {
  const { data: rows, isLoading } = useMembers(auditId);
  if (isLoading) return <Spinner />;
  if (!rows?.length) return <Empty>No members recorded.</Empty>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {rows.map(({ member: m, balance: b }) => (
        <Card key={m.id}>
          <PanelTitle title={m.name}
            sub={`Born ${date(m.date_of_birth)} · TFN ${m.tfn_provided ? "provided" : "not provided"} · condition of release ${m.condition_of_release_met == null ? "not evidenced" : m.condition_of_release_met ? "met" : "not met"}`}
            right={b?.phase ? <Chip label={titleCase(String(b.phase))} color="#7fb5f5" /> : undefined} />
          {b ? (
            <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm">
              {BALANCE_FIELDS.filter(([k]) => b[k] != null).map(([k, label]) => (
                <div key={k} className="contents">
                  <dt className={cx("text-muted", k === "closing_balance" && "font-medium text-text")}>{label}</dt>
                  <dd className={cx("text-right tabular-nums", k === "closing_balance" && "font-semibold")}>{money(Number(b[k]))}</dd>
                </div>
              ))}
            </dl>
          ) : <p className="text-sm text-muted">No member statement extracted.</p>}
        </Card>
      ))}
    </div>
  );
}

export default function FinancialPage() {
  const id = useAuditId();
  const { data: audit } = useAudit(id);
  const { data: checks, isLoading } = useChecks(id, "financial");
  const [tab, setTab] = useState<"tests" | "figures" | "transactions" | "members">("tests");
  return (
    <>
      <PageHeader title="Financial audit (Part A)" sub="Reconciliations, statement integrity and member roll-forwards" />
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "tests", label: "Test results", count: checks?.length }, { id: "figures", label: "Financial statement figures" },
        { id: "transactions", label: "Transactions" }, { id: "members", label: "Members" },
      ]} />
      {tab === "tests" && (isLoading ? <Spinner /> : <CheckList checks={checks ?? []} />)}
      {tab === "figures" && (audit ? <Figures key={audit.id} audit={audit} /> : <Spinner />)}
      {tab === "transactions" && <Transactions auditId={id} />}
      {tab === "members" && (
        <>
          <Notice tone="info">Member balances come from the member statements and financial statements. The roll-forward tests compare them.</Notice>
          <Members auditId={id} />
        </>
      )}
    </>
  );
}

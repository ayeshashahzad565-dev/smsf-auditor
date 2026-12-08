"use client";

import { useState } from "react";
import { OUTCOME_ORDER } from "@/lib/theme";
import type { Check, Evidence, Outcome } from "@/lib/types";
import { EvidenceList } from "./evidence";
import { Collapsible, Empty, FilterChips, OutcomeChip } from "./ui";
import { OUTCOME } from "@/lib/theme";

/** Automated test results, worst first; exceptions open by default. */
export function CheckList({ checks }: { checks: Check[] }) {
  const present = OUTCOME_ORDER.filter((o) => checks.some((c) => c.outcome === o));
  const [shown, setShown] = useState<Outcome[]>(present);
  if (!checks.length) return <Empty>No results yet. Run the tests.</Empty>;
  const rank = (o: string) => OUTCOME_ORDER.indexOf(o as Outcome);
  const items = checks.filter((c) => shown.includes(c.outcome as Outcome)).sort((a, b) => rank(a.outcome) - rank(b.outcome));
  return (
    <div className="space-y-2">
      <div className="mb-3">
        <FilterChips label="Show" selected={shown} onChange={setShown}
          options={present.map((o) => ({ id: o, label: `${OUTCOME[o].label} (${checks.filter((c) => c.outcome === o).length})` }))} />
      </div>
      {items.map((c) => (
        <Collapsible key={c.id} defaultOpen={c.outcome === "exception"}
          title={<div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="font-medium">{c.title}</span>
            <span className="text-xs text-muted">{c.rule_id}</span>
          </div>}
          right={<OutcomeChip outcome={c.outcome} />}>
          {c.provisions && <div className="mb-2 text-xs text-muted">{c.provisions}</div>}
          <p className="mb-3 text-sm">{c.summary}</p>
          {c.evidence?.length > 0 && (
            <>
              <div className="mb-1 text-sm font-medium">Evidence</div>
              <EvidenceList items={c.evidence as Evidence[]} />
            </>
          )}
          {c.details && Object.keys(c.details).length > 0 && (
            <details className="mt-3">
              <summary className="cursor-pointer text-sm text-muted hover:text-soft">Calculation details</summary>
              <pre className="mt-2 max-h-72 overflow-auto rounded-xl bg-black/40 p-3 text-xs text-soft">
                {JSON.stringify(c.details, null, 2)}
              </pre>
            </details>
          )}
        </Collapsible>
      ))}
    </div>
  );
}

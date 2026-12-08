"use client";

import { useMemo } from "react";
import { TransactionsScatter } from "@/components/charts";
import { CheckList } from "@/components/check-list";
import { Card, PageHeader, PanelTitle, Spinner } from "@/components/ui";
import { useAuditId } from "@/lib/current";
import { useChecks, useTransactions } from "@/lib/hooks";
import type { Evidence } from "@/lib/types";

export default function AnomaliesPage() {
  const id = useAuditId();
  const { data: checks, isLoading } = useChecks(id, "anomaly");
  const { data: tx } = useTransactions(id);
  // Anomaly evidence describes each transaction as "<date> <description>".
  const flagged = useMemo(() => {
    const keys = new Set((checks ?? []).filter((c) => c.outcome !== "no_exception")
      .flatMap((c) => (c.evidence as Evidence[]).map((e) => e.description)));
    return new Set((tx ?? []).filter((t) => keys.has(`${t.txn_date} ${t.description}`)).map((t) => t.id));
  }, [checks, tx]);

  return (
    <>
      <PageHeader title="Anomaly detection" sub="Unusual transactions, missing evidence and discrepancies" />
      {tx && tx.length > 0 && (
        <Card className="mb-5">
          <PanelTitle title="Transactions over the year"
            sub={`Payments and receipts; ${flagged.size} selected by the anomaly tests are shown in red`} />
          <TransactionsScatter transactions={tx} flagged={flagged} />
        </Card>
      )}
      {isLoading ? <Spinner /> : <CheckList checks={checks ?? []} />}
    </>
  );
}

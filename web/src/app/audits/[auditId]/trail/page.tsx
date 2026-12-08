"use client";

import { useState } from "react";
import { Empty, ErrorBox, PageHeader, Spinner, Table, Td, Th } from "@/components/ui";
import { useAuditId } from "@/lib/current";
import { dateTime } from "@/lib/format";
import { useLog } from "@/lib/hooks";

export default function TrailPage() {
  const id = useAuditId();
  const { data: log, isLoading, error } = useLog(id);
  const [filter, setFilter] = useState("");
  if (isLoading) return <Spinner />;
  if (error) return <ErrorBox error={error} />;
  const rows = [...(log ?? [])].reverse()
    .filter((e) => !filter || `${e.actor} ${e.action} ${JSON.stringify(e.detail)}`.toLowerCase().includes(filter.toLowerCase()));
  return (
    <>
      <PageHeader title="Audit trail" sub="Every upload, test run, review and report: who did it and when, newest first" />
      <input className="field mb-4 max-w-sm" placeholder="Filter by person, action or detail" value={filter} onChange={(e) => setFilter(e.target.value)} />
      {!rows.length ? <Empty>No entries.</Empty> : (
        <Table className="max-h-[75vh]">
          <thead><tr><Th>When</Th><Th>Who</Th><Th>Action</Th><Th>Detail</Th></tr></thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.id} className="hover:bg-card-2">
                <Td className="whitespace-nowrap text-muted">{dateTime(e.created_at)}</Td>
                <Td className="whitespace-nowrap">{e.actor}</Td>
                <Td className="whitespace-nowrap font-mono text-xs">{e.action}</Td>
                <Td className="text-xs text-soft">
                  {Object.entries(e.detail).map(([k, v]) => (
                    <span key={k} className="mr-3 inline-block"><span className="text-muted">{k}:</span> {typeof v === "object" ? JSON.stringify(v) : String(v)}</span>
                  ))}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </>
  );
}

"use client";

import { FileText } from "lucide-react";
import { API_BASE } from "@/lib/api/client";
import type { Evidence } from "@/lib/types";

function valueText(v: unknown) {
  if (typeof v === "number") return v.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (v && typeof v === "object") {
    return Object.entries(v as Record<string, unknown>)
      .map(([k, x]) => `${k} ${typeof x === "number" ? x.toLocaleString("en-AU", { minimumFractionDigits: 2 }) : String(x)}`)
      .join(" · ");
  }
  return v ? String(v) : "";
}

/** Evidence lines; each document reference opens the original at the cited page. */
export function EvidenceList({ items, emptyText = "No document evidence: this is an evidence gap." }: {
  items: Evidence[]; emptyText?: string;
}) {
  if (!items?.length) return <p className="text-sm text-muted">{emptyText}</p>;
  return (
    <ul className="space-y-1.5">
      {items.map((e, i) => {
        const where = `${e.filename ?? "record"}${e.page ? ` p.${e.page}` : ""}`;
        const val = valueText(e.value);
        return (
          <li key={i} className="flex gap-2 text-sm text-soft">
            <FileText className="mt-0.5 h-4 w-4 shrink-0 text-muted" aria-hidden />
            <span>
              {e.document_id ? (
                <a className="text-accent-soft hover:underline" target="_blank" rel="noreferrer"
                  href={`${API_BASE}/documents/${e.document_id}/file${e.page ? `#page=${e.page}` : ""}`}>{where}</a>
              ) : <span className="text-muted">{where}</span>}
              {": "}{e.description}{val && <span className="text-muted"> · {val}</span>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

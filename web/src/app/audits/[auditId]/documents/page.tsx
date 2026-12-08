"use client";

import { ExternalLink, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import {
  Button, Card, Chip, cx, Empty, ErrorBox, Label, Notice, PageHeader, PanelTitle, Spinner, Table, Tabs, Td, Th,
} from "@/components/ui";
import { API_BASE } from "@/lib/api/client";
import { useAuditId } from "@/lib/current";
import { dateTime } from "@/lib/format";
import { useDeleteDocument, useDocTypes, useDocument, useDocuments, useReclassify, useUploadDocument } from "@/lib/hooks";
import { STATUS } from "@/lib/theme";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.tif,.tiff,.csv,.txt";

type UploadResult = { name: string; ok: boolean; text: string };

function Uploader({ auditId, types }: { auditId: number; types: Record<string, string> }) {
  const upload = useUploadDocument(auditId);
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [docType, setDocType] = useState("");
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<UploadResult[]>([]);

  const process = async () => {
    setBusy(true);
    const out: UploadResult[] = [];
    for (const file of files) {
      try {
        const d = await upload.mutateAsync({ file, docType: docType || undefined });
        out.push({ name: file.name, ok: true,
          text: `${types[d.doc_type] ?? d.doc_type} (classified by ${d.classification_method}, parsed ${d.parse_method})` });
      } catch (e) {
        out.push({ name: file.name, ok: false, text: e instanceof Error ? e.message : String(e) });
      }
      setResults([...out]);
    }
    setFiles([]);
    setBusy(false);
  };

  return (
    <Card className="mb-5">
      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); setFiles([...files, ...Array.from(e.dataTransfer.files)]); }}
        onClick={() => input.current?.click()}
        className={cx("flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition-colors",
          drag ? "border-accent bg-[#13253f]" : "border-line-strong hover:border-[#55555b]")}
      >
        <Upload className="h-6 w-6 text-muted" aria-hidden />
        <div className="text-sm">Drop bank statements, financial statements, investment statements, valuations, minutes or invoices here, or click to choose</div>
        <div className="text-xs text-muted">PDF, scanned images, CSV or text</div>
        <input ref={input} type="file" multiple accept={ACCEPT} className="hidden"
          onChange={(e) => { setFiles([...files, ...Array.from(e.target.files ?? [])]); e.target.value = ""; }} />
      </div>
      {files.length > 0 && (
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1 text-sm">
            <div className="mb-1 text-soft">{files.length} file(s) ready</div>
            <div className="truncate text-muted">{files.map((f) => f.name).join(", ")}</div>
          </div>
          <label className="w-64"><Label>Document type</Label>
            <select className="field" value={docType} onChange={(e) => setDocType(e.target.value)}>
              <option value="">Auto-detect</option>
              {Object.entries(types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></label>
          <Button onClick={() => setFiles([])} disabled={busy}>Clear</Button>
          <Button variant="primary" loading={busy} onClick={process}>Process documents</Button>
        </div>
      )}
      {results.length > 0 && (
        <ul className="mt-4 space-y-1 text-sm">
          {results.map((r, i) => (
            <li key={i} className={r.ok ? "text-[#9fe3ac]" : "text-[#ffb4b4]"}>{r.ok ? "✓" : "✕"} {r.name}: {r.text}</li>
          ))}
          {!busy && results.some((r) => r.ok) && <li className="text-muted">Re-run the tests to include the new evidence.</li>}
        </ul>
      )}
    </Card>
  );
}

function DocumentDetailPanel({ auditId, docId, types, onDeleted }: {
  auditId: number; docId: number; types: Record<string, string>; onDeleted: () => void;
}) {
  const { data: d, isLoading, error } = useDocument(docId);
  const reclassify = useReclassify(auditId);
  const del = useDeleteDocument(auditId);
  const [tab, setTab] = useState<"original" | "text" | "data">("original");
  const [page, setPage] = useState(1);
  const [newType, setNewType] = useState<string | null>(null);
  if (isLoading) return <Spinner />;
  if (error || !d) return <ErrorBox error={error} />;
  const pages = d.pages as string[];
  const isPdf = d.filename.toLowerCase().endsWith(".pdf") || /\.(png|jpe?g)$/i.test(d.filename);
  const chosen = newType ?? d.doc_type;

  return (
    <Card>
      <PanelTitle title={d.filename}
        sub={`${types[d.doc_type] ?? d.doc_type} · ${d.page_count} page(s) · sha256 ${d.sha256.slice(0, 16)}…`}
        right={<a href={`${API_BASE}/documents/${d.id}/file`} target="_blank" rel="noreferrer">
          <Button size="sm"><ExternalLink className="h-3.5 w-3.5" /> Open original</Button></a>} />
      {(d.parse_messages as string[]).length > 0 && (
        <ul className="mb-4 list-disc pl-5 text-sm text-muted">
          {(d.parse_messages as string[]).map((m, i) => <li key={i}>{m}</li>)}
        </ul>
      )}
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <label className="w-72"><Label>Correct the classification</Label>
          <select className="field" value={chosen} onChange={(e) => setNewType(e.target.value)}>
            {Object.entries(types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></label>
        <Button disabled={chosen === d.doc_type} loading={reclassify.isPending}
          onClick={() => reclassify.mutate({ docId: d.id, docType: chosen }, { onSuccess: () => setNewType(null) })}>
          Re-process</Button>
        <div className="flex-1" />
        <Button variant="danger" loading={del.isPending}
          onClick={() => { if (confirm(`Delete ${d.filename} and the data extracted from it?`)) del.mutate(d.id, { onSuccess: onDeleted }); }}>
          <Trash2 className="h-4 w-4" /> Delete</Button>
      </div>
      <ErrorBox error={reclassify.error ?? del.error} />
      <Tabs value={tab} onChange={setTab} tabs={[
        { id: "original", label: "Original" }, { id: "text", label: "Extracted text" }, { id: "data", label: "Extracted data" },
      ]} />
      {tab === "original" && (isPdf
        ? <iframe title={d.filename} src={`${API_BASE}/documents/${d.id}/file`} className="h-[640px] w-full rounded-xl border border-line bg-white" />
        : <Empty>No preview for this file type. Use Open original.</Empty>)}
      {tab === "text" && (
        <>
          {pages.length > 1 && (
            <div className="mb-2 flex items-center gap-2 text-sm">
              <span className="text-muted">Page</span>
              {pages.map((_, i) => (
                <button key={i} onClick={() => setPage(i + 1)}
                  className={cx("rounded-lg px-2.5 py-0.5", page === i + 1 ? "bg-accent text-white" : "bg-card-2 text-soft hover:bg-hover")}>
                  {i + 1}</button>
              ))}
            </div>
          )}
          <pre className="h-[600px] overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-black/40 p-4 font-mono text-xs text-soft">
            {pages[Math.min(page, pages.length) - 1] ?? ""}
          </pre>
        </>
      )}
      {tab === "data" && (
        <pre className="h-[600px] overflow-auto rounded-xl border border-line bg-black/40 p-4 font-mono text-xs text-soft">
          {JSON.stringify(d.extracted, null, 2)}
        </pre>
      )}
    </Card>
  );
}

export default function DocumentsPage() {
  const id = useAuditId();
  const { data: types } = useDocTypes();
  const { data: docs, isLoading, error } = useDocuments(id);
  const [selected, setSelected] = useState<number | null>(null);
  if (isLoading || !types) return <Spinner />;
  if (error) return <ErrorBox error={error} />;
  const current = selected ?? docs?.[0]?.id ?? null;
  const llmCount = docs?.filter((d) => d.parse_method === "llm").length ?? 0;

  return (
    <>
      <PageHeader title="Document intelligence" sub="Upload, extract, classify and parse audit evidence" />
      <Uploader auditId={id} types={types} />
      {!docs?.length ? <Empty>No documents yet.</Empty> : (
        <>
          {llmCount > 0 && <Notice>{llmCount} document(s) were read by the AI model. Check their figures against the original.</Notice>}
          <div className="grid gap-5 2xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
            <Table className="max-h-[820px] self-start">
              <thead><tr><Th>File</Th><Th>Type</Th><Th>Pages</Th><Th>Read by</Th><Th>Uploaded</Th></tr></thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id} onClick={() => setSelected(d.id)} aria-selected={current === d.id}
                    className={cx("cursor-pointer", current === d.id ? "bg-hover" : "hover:bg-card-2")}>
                    <Td className="font-medium">{d.filename}</Td>
                    <Td>{types[d.doc_type] ?? d.doc_type}<div className="text-xs text-muted">{d.classification_method}</div></Td>
                    <Td>{d.page_count}</Td>
                    <Td>{d.parse_method === "llm" ? <Chip label="AI: check" color={STATUS.warning} /> : <span className="text-muted">{d.parse_method}</span>}</Td>
                    <Td className="text-muted">{dateTime(d.uploaded_at)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            {current != null && (
              <DocumentDetailPanel key={current} auditId={id} docId={current} types={types} onDeleted={() => setSelected(null)} />
            )}
          </div>
        </>
      )}
    </>
  );
}

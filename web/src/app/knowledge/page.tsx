"use client";

import { Search } from "lucide-react";
import { useRef, useState } from "react";
import { Button, Card, Empty, ErrorBox, Notice, PageHeader, PanelTitle, Spinner, Success } from "@/components/ui";
import { useAddKnowledge, useKnowledgeSearch } from "@/lib/hooks";

export default function KnowledgePage() {
  const [draft, setDraft] = useState("related party acquisition business real property");
  const [q, setQ] = useState(draft);
  const { data: results, isFetching, error } = useKnowledgeSearch(q);
  const add = useAddKnowledge();
  const file = useRef<HTMLInputElement>(null);

  return (
    <>
      <PageHeader title="Knowledge base" sub="Legislation, ATO guidance and auditing standards used to support findings" />
      <Notice>The seeded passages are plain-English retrieval summaries, not the law. Upload authoritative text (legislation compilations, ATO guidance, GS 009) to cite it directly.</Notice>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div>
          <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); setQ(draft); }}>
            <input className="field" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Search, e.g. s66 acquisition from related party" />
            <Button variant="primary" type="submit"><Search className="h-4 w-4" /> Search</Button>
          </form>
          <ErrorBox error={error} />
          {isFetching ? <Spinner label="Searching…" /> : !results?.length ? <Empty>No passages match.</Empty> : (
            <div className="space-y-3">
              {results.map((r) => (
                <div key={r.id} className="rounded-xl border-l-[3px] border-accent bg-card px-4 py-3 text-sm">
                  <div><b>[{r.reference}]</b> {r.title}
                    <span className="ml-2 text-xs text-muted">score {r.score} · {r.origin}</span></div>
                  <p className="my-1.5 text-soft">{r.text}</p>
                  <div className="text-xs text-muted">{r.source}</div>
                </div>
              ))}
            </div>
          )}
        </div>
        <Card className="self-start">
          <PanelTitle title="Add a source document" sub="PDF, Markdown or text. Each section becomes a searchable passage." />
          <input ref={file} type="file" accept=".pdf,.md,.txt" className="mb-3 block w-full text-sm text-soft file:mr-3 file:rounded-full file:border-0 file:bg-card-2 file:px-3 file:py-1.5 file:text-text" />
          <Button loading={add.isPending} onClick={() => {
            const f = file.current?.files?.[0];
            if (f) add.mutate(f, { onSuccess: () => { if (file.current) file.current.value = ""; } });
          }}>Index document</Button>
          <ErrorBox error={add.error} />
          {add.data && <Success>Indexed {add.data.passages_added} passage(s) from {add.data.filename}.</Success>}
        </Card>
      </div>
    </>
  );
}

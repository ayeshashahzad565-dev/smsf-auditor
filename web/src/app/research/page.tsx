"use client";

import { Eye, Send } from "lucide-react";
import { useState } from "react";
import {
  Button, Card, Chip, Empty, ErrorBox, Label, Notice, PageHeader, PanelTitle, Spinner, Table, Td, Th,
} from "@/components/ui";
import { dateTime } from "@/lib/format";
import {
  type ResearchPreview, type ResearchPurpose, useDisclosures, useResearchAsk, useResearchPreview, useResearchStatus,
} from "@/lib/hooks";
import { STATUS } from "@/lib/theme";

function Usage() {
  const { data: s } = useResearchStatus();
  if (!s) return <Spinner />;
  const u = s.usage;
  return (
    <Card className="self-start">
      <PanelTitle title="Claude" sub="Regulatory research only. Never fund data." />
      <div className="mb-3"><Chip label={s.enabled ? "Enabled" : "Off"} color={s.enabled ? STATUS.good : STATUS.neutral} /></div>
      {s.problems.length > 0 && (
        <ul className="mb-3 list-disc pl-5 text-sm text-muted">{s.problems.map((p) => <li key={p}>{p}</li>)}</ul>
      )}
      <dl className="space-y-1 text-sm">
        {Object.entries(s.models).map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3"><dt className="text-muted">Model ({k})</dt><dd className="truncate">{v ?? "not set"}</dd></div>
        ))}
        <div className="flex justify-between"><dt className="text-muted">Per request</dt>
          <dd>{s.max_input_tokens.toLocaleString()} in · {s.max_output_tokens.toLocaleString()} out</dd></div>
        <div className="flex justify-between"><dt className="text-muted">This month</dt>
          <dd>{u.tokens.toLocaleString()} of {u.token_limit.toLocaleString()} tokens · {u.requests} sent</dd></div>
        {u.budget != null && <div className="flex justify-between"><dt className="text-muted">Spend</dt>
          <dd>{(u.cost ?? 0).toFixed(2)} of {u.budget.toFixed(2)}</dd></div>}
        {!s.prices_set && <div className="text-xs text-muted">No prices set: usage is limited in tokens.</div>}
      </dl>
    </Card>
  );
}

function PreviewView({ p }: { p: ResearchPreview }) {
  return (
    <div className="mt-4 rounded-xl border border-line bg-card-2 p-4 text-sm">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Chip label={p.allowed ? "May be sent" : "Will not be sent"} color={p.allowed ? STATUS.good : STATUS.critical} />
        <span className="text-muted">model {p.model ?? "not set"} · about {p.estimated_input_tokens.toLocaleString()} input tokens
          · up to {p.max_output_tokens.toLocaleString()} output · sha256 {p.payload_sha256.slice(0, 16)}…</span>
      </div>
      {p.problems.length > 0 && (
        <ul className="mb-3 list-disc pl-5 text-[#ffb4b4]">{p.problems.map((x) => <li key={x}>{x}</li>)}</ul>
      )}
      <div className="mb-1 text-xs uppercase tracking-wider text-muted">Exactly what would be sent</div>
      <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-black/40 p-3 font-mono text-xs text-soft">
        {`SYSTEM:\n${p.payload.system}\n\nUSER:\n${p.payload.messages[0]?.content ?? ""}`}
      </pre>
      {p.sources.length > 0 && <div className="mt-2 text-xs text-muted">Corpus passages: {p.sources.join(", ")}</div>}
    </div>
  );
}

function Disclosures() {
  const { data, isLoading } = useDisclosures();
  if (isLoading) return <Spinner />;
  if (!data?.length) return <Empty>Nothing has been sent or refused yet.</Empty>;
  return (
    <Table>
      <thead><tr><Th>When</Th><Th>Who</Th><Th>Purpose</Th><Th>Outcome</Th><Th>Tokens</Th><Th>Payload</Th></tr></thead>
      <tbody>
        {data.map((d) => (
          <tr key={d.id}>
            <Td className="text-muted">{dateTime(d.created_at)}</Td><Td>{d.actor}</Td><Td>{d.purpose}</Td>
            <Td><Chip label={d.outcome} color={d.outcome === "sent" ? STATUS.good : d.outcome === "refused" ? STATUS.warning : STATUS.critical} />
              {d.problems.length > 0 && <div className="mt-1 max-w-md text-xs text-muted">{d.problems.join(" ")}</div>}</Td>
            <Td>{d.input_tokens + d.output_tokens}</Td>
            <Td className="font-mono text-xs text-muted" title={d.request_id ?? ""}>{d.payload_sha256.slice(0, 12)}…</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

export default function ResearchPage() {
  const [purpose, setPurpose] = useState<ResearchPurpose>("research");
  const [text, setText] = useState("");
  const [released, setReleased] = useState(false);
  const preview = useResearchPreview();
  const ask = useResearchAsk();
  const shown = preview.data;
  const stale = !shown || shown.payload.messages[0]?.content.indexOf(text.trim()) === -1;

  const doPreview = () => { ask.reset(); preview.mutate({ purpose, text, released }); };

  return (
    <>
      <PageHeader title="Regulatory research" sub="Ask Claude about the law and published guidance, with the bundled corpus" />
      <Notice>Only general questions and published regulatory text. Never client, member or fund information, and not
        an &quot;anonymised&quot; version of it. Use only with your employer&apos;s authorisation. Each request is previewed,
        screened on this Mac and recorded in the disclosure log; anything that looks like client information is refused, not redacted.</Notice>
      <div className="mb-5 grid gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <div className="mb-3 flex gap-3">
            <label className="w-60"><Label>Task</Label>
              <select className="field" value={purpose} onChange={(e) => { setPurpose(e.target.value as ResearchPurpose); preview.reset(); }}>
                <option value="research">Research question</option><option value="summary">Summarise regulatory text</option>
              </select></label>
          </div>
          <label className="block"><Label>{purpose === "research" ? "Question" : "Regulatory text (published material only)"}</Label>
            <textarea className="field h-40" value={text} onChange={(e) => { setText(e.target.value); preview.reset(); }}
              placeholder={purpose === "research" ? "e.g. When may an SMSF acquire an asset from a related party under SISA s66?" : "Paste published ATO or ASIC guidance"} /></label>
          <label className="mt-3 flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={released} onChange={(e) => { setReleased(e.target.checked); preview.reset(); }} />
            <span>I release this text to Claude. It is non-confidential regulatory or general research material and
              contains no client, member or fund information.</span>
          </label>
          <div className="mt-4 flex gap-2">
            <Button loading={preview.isPending} onClick={doPreview} disabled={!text.trim()}><Eye className="h-4 w-4" /> Preview</Button>
            <Button variant="primary" loading={ask.isPending} disabled={!shown?.allowed || stale}
              onClick={() => shown && ask.mutate({ purpose, text, released, payload_sha256: shown.payload_sha256 })}>
              <Send className="h-4 w-4" /> Send to Claude</Button>
          </div>
          <ErrorBox error={preview.error ?? ask.error} />
          {shown && <PreviewView p={shown} />}
          {ask.data && (
            <div className="mt-4 rounded-xl border-l-[3px] border-accent bg-card px-4 py-3 text-sm">
              <p className="whitespace-pre-wrap text-soft">{ask.data.answer}</p>
              <div className="mt-2 text-xs text-muted">{ask.data.model} · {ask.data.input_tokens + ask.data.output_tokens} tokens
                {ask.data.cost != null ? ` · ${ask.data.cost.toFixed(4)}` : ""}
                {ask.data.removed_sentences ? ` · ${ask.data.removed_sentences} sentence(s) removed by the opinion screen` : ""}</div>
            </div>
          )}
        </Card>
        <Usage />
      </div>
      <Card><PanelTitle title="Disclosure log" sub="Every request, sent or refused. Kept on this Mac; cannot be edited." /><Disclosures /></Card>
    </>
  );
}

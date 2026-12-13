"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, request, unwrap, upload, type Schemas } from "./api/client";
import type {
  Citation, DocumentRow, Health, MemberBalanceRow, Rule, RunResult, SeedResult, Summary, WorkingPapers,
} from "./types";

const path = (audit_id: number) => ({ params: { path: { audit_id } } });

// --------------------------------------------------------------------------- queries

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: () => request<Health>("/health"), refetchInterval: 30_000, retry: 0 });

export const useDocTypes = () =>
  useQuery({ queryKey: ["doc-types"], queryFn: () => request<Record<string, string>>("/reference/doc-types"),
    staleTime: Infinity });

export const useRules = () =>
  useQuery({ queryKey: ["rules"], queryFn: () => request<Rule[]>("/reference/rules"), staleTime: Infinity });

export const useFunds = () => useQuery({ queryKey: ["funds"], queryFn: () => unwrap(api.GET("/funds")) });

export const useAudits = () => useQuery({ queryKey: ["audits"], queryFn: () => unwrap(api.GET("/audits")) });

export const useAudit = (id: number) =>
  useQuery({ queryKey: ["audit", id], queryFn: () => unwrap(api.GET("/audits/{audit_id}", path(id))) });

export const useSummary = (id: number) =>
  useQuery({ queryKey: ["audit", id, "summary"], queryFn: () => request<Summary>(`/audits/${id}/summary`) });

export const useChecks = (id: number, module?: "financial" | "compliance" | "anomaly") =>
  useQuery({
    queryKey: ["audit", id, "checks", module ?? "all"],
    queryFn: () => unwrap(api.GET("/audits/{audit_id}/checks", { params: { path: { audit_id: id }, query: { module } } })),
  });

export const useFindings = (id: number) =>
  useQuery({ queryKey: ["audit", id, "findings"], queryFn: () => unwrap(api.GET("/audits/{audit_id}/findings", path(id))) });

export const useDocuments = (id: number) =>
  useQuery({ queryKey: ["audit", id, "documents"], queryFn: () => unwrap(api.GET("/audits/{audit_id}/documents", path(id))) });

export const useDocument = (docId: number | null) =>
  useQuery({
    queryKey: ["document", docId],
    queryFn: () => unwrap(api.GET("/documents/{doc_id}", { params: { path: { doc_id: docId! } } })),
    enabled: docId != null,
  });

export const useExtractionReview = (docId: number, enabled: boolean) =>
  useQuery({
    queryKey: ["document", docId, "extraction-review"],
    queryFn: () => unwrap(api.GET("/documents/{doc_id}/extraction-review", { params: { path: { doc_id: docId } } })),
    enabled,
  });

export const useTransactions = (id: number) =>
  useQuery({ queryKey: ["audit", id, "transactions"],
    queryFn: () => unwrap(api.GET("/audits/{audit_id}/transactions", path(id))) });

export const useAssets = (id: number) =>
  useQuery({ queryKey: ["audit", id, "assets"], queryFn: () => unwrap(api.GET("/audits/{audit_id}/assets", path(id))) });

export const useMembers = (id: number) =>
  useQuery({ queryKey: ["audit", id, "members"], queryFn: () => request<MemberBalanceRow[]>(`/audits/${id}/members`) });

export const useLog = (id: number) =>
  useQuery({ queryKey: ["audit", id, "log"], queryFn: () => unwrap(api.GET("/audits/{audit_id}/log", path(id))) });

export const useWorkingPapers = (id: number) =>
  useQuery({ queryKey: ["audit", id, "working-papers"],
    queryFn: () => request<WorkingPapers>(`/audits/${id}/working-papers`) });

export const useKnowledgeSearch = (q: string) =>
  useQuery({
    queryKey: ["kb", q],
    queryFn: () => request<Citation[]>(`/knowledge/search?${new URLSearchParams({ q, k: "8" })}`),
    enabled: q.trim().length >= 2,
  });

// --------------------------------------------------------------------------- mutations

/** Everything about one engagement changes together after most writes: refresh it all. */
function useRefresh() {
  const qc = useQueryClient();
  return (auditId?: number) => {
    if (auditId != null) qc.invalidateQueries({ queryKey: ["audit", auditId] });
    qc.invalidateQueries({ queryKey: ["audits"] });
    qc.invalidateQueries({ queryKey: ["funds"] });
  };
}

export function useRunTests(id: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: () => request<RunResult>(`/audits/${id}/run`, { method: "POST" }),
    onSuccess: () => refresh(id),
  });
}

export function useSeedDemo() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: () => request<SeedResult>("/demo/seed", { method: "POST" }),
    onSuccess: (r) => refresh(r.audit_id),
  });
}

export function useCreateFund() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: Schemas["FundIn"]) => unwrap(api.POST("/funds", { body })),
    onSuccess: () => refresh(),
  });
}

export function useCreateAudit() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: Schemas["AuditIn"]) => unwrap(api.POST("/audits", { body })),
    onSuccess: () => refresh(),
  });
}

export function useUpdateAudit(id: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: Schemas["AuditPatch"]) => unwrap(api.PATCH("/audits/{audit_id}", { ...path(id), body })),
    onSuccess: () => refresh(id),
  });
}

export function useSaveFinancials(id: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: Schemas["FinancialsPatch"]) =>
      unwrap(api.PUT("/audits/{audit_id}/financials", { ...path(id), body })),
    onSuccess: () => refresh(id),
  });
}

export function useReviewFinding(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ findingId, body }: { findingId: number; body: Schemas["FindingReview"] }) =>
      unwrap(api.PATCH("/findings/{finding_id}", { params: { path: { finding_id: findingId } }, body })),
    onSuccess: () => refresh(auditId),
  });
}

export function useExplainFinding(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (findingId: number) =>
      unwrap(api.POST("/findings/{finding_id}/explain", { params: { path: { finding_id: findingId } } })),
    onSuccess: () => refresh(auditId),
  });
}

export function useUpdateTransaction(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: async (changes: { id: number; category: string }[]) => {
      for (const c of changes) {
        await unwrap(api.PATCH("/transactions/{txn_id}", { params: { path: { txn_id: c.id } },
          body: { category: c.category } }));
      }
    },
    onSuccess: () => refresh(auditId),
  });
}

export function useUpdateAssets(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: async (changes: { id: number; patch: Schemas["AssetPatch"] }[]) => {
      for (const c of changes) {
        await unwrap(api.PATCH("/assets/{asset_id}", { params: { path: { asset_id: c.id } }, body: c.patch }));
      }
    },
    onSuccess: () => refresh(auditId),
  });
}

export function useUploadDocument(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ file, docType }: { file: File; docType?: string }) =>
      upload<DocumentRow>(`/audits/${auditId}/documents`, file, docType ? { doc_type: docType } : {}),
    onSuccess: () => refresh(auditId),
  });
}

export function useReclassify(auditId: number) {
  const refresh = useRefresh();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ docId, docType }: { docId: number; docType: string }) =>
      unwrap(api.POST("/documents/{doc_id}/reclassify", { params: { path: { doc_id: docId } },
        body: { doc_type: docType } })),
    onSuccess: (_d, v) => {
      refresh(auditId);
      qc.invalidateQueries({ queryKey: ["document", v.docId] });
    },
  });
}

export function useReviewExtraction(auditId: number) {
  const refresh = useRefresh();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ docId, decision, figures, note }: {
      docId: number; decision: "accept" | "correct" | "reject"; figures?: Record<string, unknown>; note?: string;
    }) =>
      unwrap(api.POST("/documents/{doc_id}/extraction-review", { params: { path: { doc_id: docId } },
        body: { decision, figures: figures ?? null, note: note || null } })),
    onSuccess: (_d, v) => {
      refresh(auditId);
      qc.invalidateQueries({ queryKey: ["document", v.docId] });
    },
  });
}

export function useDeleteDocument(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (docId: number) => request<void>(`/documents/${docId}`, { method: "DELETE" }),
    onSuccess: () => refresh(auditId),
  });
}

export function useSignOff(auditId: number) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: Schemas["SignOffIn"]) =>
      unwrap(api.POST("/audits/{audit_id}/sign-off", { ...path(auditId), body })),
    onSuccess: () => refresh(auditId),
  });
}

export function useAddKnowledge() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => upload<{ filename: string; passages_added: number }>("/knowledge/documents", file),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["kb"] });
      qc.invalidateQueries({ queryKey: ["health"] });
    },
  });
}

// ---------------------------------------------------------------- Claude (released research only)

export type ResearchPurpose = "research" | "summary";
export type ResearchPreview = {
  allowed: boolean; problems: string[]; purpose: ResearchPurpose; model: string | null;
  payload: { model: string | null; max_tokens: number; system: string; messages: { role: string; content: string }[] };
  payload_sha256: string; sources: string[]; estimated_input_tokens: number; max_output_tokens: number;
};
export type ResearchAnswer = {
  answer: string; removed_sentences: number; model: string; sources: string[]; stop_reason: string | null;
  input_tokens: number; output_tokens: number; cost: number | null; payload_sha256: string;
};
export type ResearchStatus = {
  enabled: boolean; problems: string[]; models: Record<string, string | null>;
  max_input_tokens: number; max_output_tokens: number; prices_set: boolean;
  usage: { month_start: string; requests: number; tokens: number; token_limit: number; cost: number | null; budget: number | null };
};
export type Disclosure = {
  id: number; created_at: string; actor: string; purpose: string; outcome: string; model: string | null;
  payload_sha256: string; sources: string[]; problems: string[]; input_tokens: number; output_tokens: number;
  cost: number | null; request_id: string | null;
};

export const useResearchStatus = () =>
  useQuery({ queryKey: ["research", "status"], queryFn: () => request<ResearchStatus>("/research/status") });

export const useDisclosures = () =>
  useQuery({ queryKey: ["research", "disclosures"], queryFn: () => request<Disclosure[]>("/research/disclosures") });

const jsonPost = (body: unknown): RequestInit => ({
  method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
});

export function useResearchPreview() {
  return useMutation({
    mutationFn: (b: { purpose: ResearchPurpose; text: string; released: boolean }) =>
      request<ResearchPreview>("/research/preview", jsonPost(b)),
  });
}

export function useResearchAsk() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { purpose: ResearchPurpose; text: string; released: boolean; payload_sha256: string }) =>
      request<ResearchAnswer>("/research/ask", jsonPost(b)),
    onSettled: () => qc.invalidateQueries({ queryKey: ["research"] }),
  });
}

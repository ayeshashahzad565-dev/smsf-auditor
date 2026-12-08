/** Types for API responses that have no declared response model in FastAPI. */
import type { Schemas } from "./api/client";

export type Outcome = "exception" | "insufficient_evidence" | "no_exception" | "not_applicable" | "not_tested";
export type Severity = "high" | "medium" | "low";
export type FindingStatus = "open" | "confirmed" | "dismissed" | "rectified";

export type Audit = Schemas["AuditOut"];
export type Fund = Schemas["FundOut"];
export type Finding = Schemas["FindingOut"];
export type Check = Schemas["CheckOut"];
export type DocumentRow = Schemas["DocumentOut"];
export type DocumentDetail = Schemas["DocumentDetail"];
export type Transaction = Schemas["TransactionOut"];
export type Asset = Schemas["AssetOut"];
export type LogEntry = Schemas["LogOut"];

export interface Evidence {
  document_id?: number | null;
  filename?: string | null;
  page?: number | null;
  description?: string;
  value?: unknown;
}

export interface Citation {
  id: string;
  reference: string;
  title: string;
  source: string;
  text: string;
  origin?: string;
  score?: number;
}

export interface AcrScreening {
  candidate_count: number;
  total_value: number;
  pct_of_total_assets: number;
  fund_level_criteria: string[];
  suggest_auditor_consider_acr: boolean;
  thresholds: Record<string, number>;
}

export interface Summary {
  audit_id: number;
  fund: string;
  financial_year: number;
  period: string;
  status: string;
  last_run_at: string | null;
  risk: { score: number; label: "Low" | "Moderate" | "Elevated" | "High"; open_findings: number; basis: string };
  findings: {
    active: number;
    by_severity: Partial<Record<Severity, number>>;
    by_status: Partial<Record<FindingStatus, number>>;
    by_part: Record<string, number>;
    by_module: Record<string, number>;
    insufficient_evidence: number;
    awaiting_review: number;
  };
  checks: {
    total: number;
    by_outcome: Partial<Record<Outcome, number>>;
    by_module: Record<"financial" | "compliance" | "anomaly", Partial<Record<Outcome, number>>>;
  };
  documents: {
    total: number;
    by_type: Record<string, number>;
    missing_types: string[];
    evidence_coverage: number;
    needs_confirmation: number;
  };
  financials: {
    total_assets: number | null;
    net_assets: number | null;
    performance_materiality: number;
    confirmed: boolean;
  };
  asset_mix: Record<string, number>;
  transactions: number;
  provision_matrix: { provision: string; title: string; automated_result: Outcome; tests: string[]; exceptions: number }[];
  acr_screening: AcrScreening;
  sign_off: {
    signed_off_by: string | null;
    signed_off_at: string | null;
    part_a_opinion: string | null;
    part_b_opinion: string | null;
  };
}

export interface RunResult {
  checks: number;
  outcomes: Record<Outcome, number>;
  new_findings: number;
  active_findings: number;
  acr_screening: AcrScreening;
}

export interface SeedResult extends RunResult {
  fund_id: number;
  audit_id: number;
}

export interface Health {
  status: string;
  llm_provider: string;
  llm_available: boolean;
  llm_for_client_data: string;
  llm_concurrency: number;
  explain_on_run: boolean;
  approved_rules: {
    status: string;
    version: string | null;
    reviewed_by: string | null;
    reviewed_on: string | null;
    in_prompts: boolean;
  };
  ocr_available: boolean;
  rag_backend: string;
  knowledge_passages: number;
}

export interface MemberBalanceRow {
  member: Schemas["MemberOut"];
  balance: Record<string, string | number | null> | null;
}

export interface WorkingPaper {
  ref: string;
  title: string;
  objective: string;
  procedures: string[];
  results: Record<string, unknown>[];
}

export interface WorkingPapers {
  fund: string;
  financial_year: number;
  prepared_by: string;
  prepared_at: string;
  reviewed_by: string | null;
  papers: WorkingPaper[];
}

export interface Rule {
  id: string;
  title: string;
  provisions: string;
  description: string;
}

export interface FinancialFigure {
  current: number | null;
  prior: number | null;
  page: number | null;
  label?: string;
  document_id?: number | null;
}

import type { FindingStatus, Outcome, Severity } from "./types";

/** Fixed status palette. Always shown with an icon and a label, never colour alone. */
export const STATUS = {
  good: "#0aac23",
  warning: "#fbb315",
  serious: "#f18a59",
  critical: "#dc3c3d",
  neutral: "#6b6b70",
} as const;
export const SERIES_BLUE = "#338ced";

export const OUTCOME: Record<Outcome, { label: string; color: string; icon: string }> = {
  exception: { label: "Exception", color: STATUS.critical, icon: "✕" },
  insufficient_evidence: { label: "Insufficient evidence", color: STATUS.warning, icon: "!" },
  no_exception: { label: "No exception identified", color: STATUS.good, icon: "✓" },
  not_applicable: { label: "Not applicable", color: STATUS.neutral, icon: "–" },
  not_tested: { label: "Not tested by automation", color: STATUS.neutral, icon: "?" },
};
export const OUTCOME_ORDER: Outcome[] = ["exception", "insufficient_evidence", "no_exception", "not_applicable"];

export const SEVERITY: Record<Severity, { label: string; color: string; icon: string }> = {
  high: { label: "High", color: STATUS.critical, icon: "▲" },
  medium: { label: "Medium", color: STATUS.serious, icon: "◆" },
  low: { label: "Low", color: STATUS.warning, icon: "●" },
};

export const FINDING_STATUS: Record<FindingStatus, { label: string; color: string }> = {
  open: { label: "Open", color: SERIES_BLUE },
  confirmed: { label: "Confirmed", color: STATUS.serious },
  dismissed: { label: "Dismissed", color: STATUS.neutral },
  rectified: { label: "Rectified", color: STATUS.good },
};

export const RISK_BG = { High: "#f2665e", Elevated: "#f18a59", Moderate: "#fbb315", Low: "#2fbf4a" } as const;

export const NOT_AN_OPINION =
  "Automated results support the approved SMSF auditor's work. They are not an audit opinion and do not conclude whether the fund complied.";

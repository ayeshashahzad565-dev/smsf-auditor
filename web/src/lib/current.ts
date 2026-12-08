"use client";

import { useParams } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

const KEY = "smsf-audit";
const listeners = new Set<() => void>();

function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function rememberAudit(id: number) {
  window.localStorage.setItem(KEY, String(id));
  listeners.forEach((fn) => fn());
}

export function forgetAudit() {
  window.localStorage.removeItem(KEY);
  listeners.forEach((fn) => fn());
}

/** The engagement in the URL, or else the last one opened (remembered in this browser). */
export function useCurrentAuditId(): number | null {
  const params = useParams<{ auditId?: string }>();
  const fromUrl = params?.auditId ? Number(params.auditId) : null;
  const stored = useSyncExternalStore(
    subscribe,
    () => window.localStorage.getItem(KEY),
    () => null,
  );
  useEffect(() => {
    if (fromUrl != null && String(fromUrl) !== stored) rememberAudit(fromUrl);
  }, [fromUrl, stored]);
  return fromUrl ?? (stored ? Number(stored) : null);
}

/** For pages under /audits/[auditId]. */
export function useAuditId(): number {
  const params = useParams<{ auditId: string }>();
  return Number(params.auditId);
}

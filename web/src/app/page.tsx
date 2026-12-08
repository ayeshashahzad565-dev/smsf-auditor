"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Spinner } from "@/components/ui";
import { useCurrentAuditId } from "@/lib/current";
import { useAudits } from "@/lib/hooks";

/** Open the last engagement used, else the most recent one, else the engagements list. */
export default function Home() {
  const router = useRouter();
  const current = useCurrentAuditId();
  const { data: audits, isError } = useAudits();
  useEffect(() => {
    if (isError) return;
    if (!audits) return;
    const latest = [...audits].sort((a, b) => b.id - a.id)[0];
    const target = audits.find((a) => a.id === current) ?? latest;
    router.replace(target ? `/audits/${target.id}` : "/engagements");
  }, [audits, current, isError, router]);
  return isError ? null : <Spinner label="Opening…" />;
}

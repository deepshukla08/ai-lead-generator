import { ShieldAlert, ShieldCheck } from "lucide-react";

import type { CriticVerdict as Verdict } from "@/lib/types";

/** The Critic's stored verdict. A blocked draft cannot be approved until an edit passes. */
export function CriticVerdict({ verdict }: { verdict: Verdict }) {
  if (verdict.passed === undefined) return null;
  const Icon = verdict.passed ? ShieldCheck : ShieldAlert;
  const revised = (verdict.auto_revisions ?? 0) > 0;
  return (
    <div
      className={
        verdict.passed
          ? "rounded-md border border-emerald-500/30 bg-emerald-50/60 p-3 dark:bg-emerald-950/20"
          : "rounded-md border border-amber-500/40 bg-amber-50/60 p-3 dark:bg-amber-950/20"
      }
    >
      <p className="flex items-center gap-2 text-sm font-medium">
        <Icon className="size-4" />
        {verdict.passed ? "Critic passed" : "Critic blocked this draft"}
        {verdict.rechecked_after_edit && (
          <span className="text-muted-foreground font-normal">· re-checked after your edit</span>
        )}
        {revised && verdict.passed && (
          <span className="text-muted-foreground font-normal">
            · after {verdict.auto_revisions} automatic rewrite
          </span>
        )}
      </p>
      <ul className="text-muted-foreground mt-1.5 space-y-1 text-sm">
        {(verdict.notes ?? []).map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
      {verdict.passed && verdict.claims && verdict.claims.length > 0 && (
        <p className="text-muted-foreground mt-1.5 text-xs">
          {verdict.claims.length} claim{verdict.claims.length === 1 ? "" : "s"} traced to evidence:{" "}
          {verdict.claims.map((c) => c.evidence_ids.join("+")).join(", ")}
        </p>
      )}
    </div>
  );
}

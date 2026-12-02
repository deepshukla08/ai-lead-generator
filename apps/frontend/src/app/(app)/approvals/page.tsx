"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, Pencil, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { DraftStatusBadge, ScoreBadge } from "@/components/badges";
import { CriticVerdict } from "@/components/critic-verdict";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import type { QueueDraft } from "@/lib/types";
import { useActiveCompany } from "@/lib/use-company";
import { useApprovalQueue } from "@/lib/use-leads";

function DraftCard({ draft }: { draft: QueueDraft }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [subject, setSubject] = useState(draft.subject ?? "");
  const [body, setBody] = useState(draft.body ?? "");
  const passed = draft.critic_verdict.passed === true;

  const refresh = async () => {
    await Promise.all(
      ["drafts", "leads", "overview", "lead"].map((key) =>
        queryClient.invalidateQueries({ queryKey: [key] }),
      ),
    );
  };

  const act = useMutation({
    mutationFn: (action: "approve" | "reject" | "save") =>
      action === "save"
        ? api(`/drafts/${draft.id}`, { method: "PATCH", body: JSON.stringify({ subject, body }) })
        : api(`/drafts/${draft.id}/${action}`, {
            method: "POST",
            body: action === "reject" ? JSON.stringify({}) : undefined,
          }),
    onSuccess: async (_, action) => {
      await refresh();
      if (action === "save") {
        setEditing(false);
        toast.success("Saved. The Critic re-checked your edit.");
      } else {
        toast.success(action === "approve" ? `Approved: ${draft.company_name}` : "Draft rejected");
      }
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <article className="rounded-lg border">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b px-5 py-4">
        <div className="flex min-w-0 items-center gap-3">
          <ScoreBadge score={draft.fit_score} />
          <div className="min-w-0">
            <Link href={`/leads/${draft.lead_id}`} className="font-medium hover:underline">
              {draft.company_name}
            </Link>
            <p className="text-muted-foreground text-xs">
              {draft.domain} · revision {draft.revision}
              {draft.edited_by_human && " · edited by you"}
            </p>
          </div>
        </div>
        <DraftStatusBadge status={draft.status} />
      </header>

      <div className="space-y-4 p-5">
        {editing ? (
          <>
            <Input value={subject} onChange={(e) => setSubject(e.target.value)} />
            <Textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              className="min-h-56 font-sans text-sm leading-relaxed"
            />
          </>
        ) : (
          <>
            <div>
              <p className="text-muted-foreground text-xs">Subject</p>
              <p className="mt-0.5 text-sm font-medium">{draft.subject}</p>
            </div>
            <pre className="font-sans text-sm leading-relaxed whitespace-pre-wrap">
              {draft.body}
            </pre>
          </>
        )}
        <CriticVerdict verdict={draft.critic_verdict} />
      </div>

      <footer className="bg-muted/30 flex flex-wrap items-center gap-2 border-t p-4">
        {editing ? (
          <>
            <Button size="sm" onClick={() => act.mutate("save")} disabled={act.isPending}>
              {act.isPending ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Check className="size-4" />
              )}
              Save and re-check
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setEditing(false)}
              disabled={act.isPending}
            >
              Cancel
            </Button>
          </>
        ) : (
          <>
            <Button
              size="sm"
              onClick={() => act.mutate("approve")}
              disabled={!passed || act.isPending}
              title={passed ? undefined : "Blocked by the Critic: edit until the check passes"}
            >
              <Check className="size-4" /> Approve
            </Button>
            <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
              <Pencil className="size-4" /> Edit
            </Button>
            <Button
              size="sm"
              variant="ghost"
              className="text-muted-foreground"
              onClick={() => act.mutate("reject")}
              disabled={act.isPending}
            >
              <X className="size-4" /> Reject
            </Button>
          </>
        )}
        <span className="text-muted-foreground ml-auto text-xs">
          Approving does not send. Sending is not built yet.
        </span>
      </footer>
    </article>
  );
}

export default function ApprovalsPage() {
  const { company } = useActiveCompany();
  const { data: drafts = [], isPending } = useApprovalQueue(company?.id);

  return (
    <>
      <PageHeader
        title="Approvals"
        description="Every draft waits here for a human. The Critic blocks any claim the evidence does not support."
      />
      <div className="mx-auto max-w-4xl space-y-4 p-8">
        {drafts.map((draft) => (
          <DraftCard key={`${draft.id}-${draft.updated_at}`} draft={draft} />
        ))}
        {!isPending && drafts.length === 0 && (
          <p className="text-muted-foreground rounded-lg border border-dashed p-10 text-center text-sm">
            Nothing waiting. Qualified prospects appear here once their draft is written.
          </p>
        )}
      </div>
    </>
  );
}

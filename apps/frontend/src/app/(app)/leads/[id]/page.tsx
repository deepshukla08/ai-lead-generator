"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  CircleHelp,
  ExternalLink,
  Loader2,
  RotateCw,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { toast } from "sonner";

import {
  ConfidenceMeter,
  DraftStatusBadge,
  LeadStatusBadge,
  ScoreBadge,
} from "@/components/badges";
import { CriticVerdict } from "@/components/critic-verdict";
import { Button, buttonVariants } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import type { Criterion, Evidence } from "@/lib/types";
import { useLead } from "@/lib/use-leads";
import { cn } from "@/lib/utils";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="text-muted-foreground mb-3 text-xs font-medium tracking-wide uppercase">
        {title}
      </h3>
      {children}
    </section>
  );
}

function SourceLink({ source }: { source: string }) {
  if (!/^https?:\/\//.test(source)) {
    return <span className="text-muted-foreground text-xs">{source}</span>;
  }
  return (
    <a
      href={source}
      target="_blank"
      rel="noreferrer"
      className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1 text-xs underline underline-offset-2"
    >
      {source.replace(/^https?:\/\//, "")}
      <ExternalLink className="size-3" />
    </a>
  );
}

function EvidenceList({ items }: { items: Evidence[] }) {
  if (items.length === 0) {
    return <p className="text-muted-foreground text-sm italic">No verified evidence.</p>;
  }
  return (
    <ul className="space-y-2">
      {items.map((item) => (
        <li key={item.id} className="text-sm">
          <span className="text-muted-foreground mr-1.5 font-mono text-xs">{item.id}</span>
          {item.claim}
          <p className="text-muted-foreground mt-0.5 ml-7 text-xs">
            <span className="italic">&ldquo;{item.quote}&rdquo;</span>{" "}
            <SourceLink source={item.source} />
          </p>
        </li>
      ))}
    </ul>
  );
}

const VERDICT = {
  met: { icon: CheckCircle2, tone: "text-emerald-600", label: "Met" },
  not_met: { icon: XCircle, tone: "text-red-600", label: "Not met" },
  unknown: { icon: CircleHelp, tone: "text-muted-foreground", label: "Unknown" },
} as const;

function CriterionRow({ criterion }: { criterion: Criterion }) {
  const v = VERDICT[criterion.verdict];
  return (
    <li className="p-4">
      <div className="flex items-start gap-3">
        <v.icon className={cn("mt-0.5 size-4 shrink-0", v.tone)} />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium">
            {criterion.criterion}
            <span className="text-muted-foreground ml-2 text-xs font-normal">
              {v.label} · weight {criterion.importance}
            </span>
          </p>
          {criterion.reason && (
            <p className="text-muted-foreground mt-0.5 text-sm">{criterion.reason}</p>
          )}
          {criterion.evidence.map((e) => (
            <p key={e.id} className="text-muted-foreground mt-1 text-xs">
              <span className="italic">&ldquo;{e.quote}&rdquo;</span>{" "}
              <SourceLink source={e.source} />
            </p>
          ))}
        </div>
      </div>
    </li>
  );
}

export default function ProspectDetailPage() {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();
  const { data: lead, isPending, error } = useLead(id);

  const rerun = useMutation({
    mutationFn: () => api(`/leads/${id}/rerun`, { method: "POST" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["lead", id] });
      toast.success("Re-running research");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  if (isPending) {
    return (
      <div className="text-muted-foreground flex h-64 items-center justify-center gap-2 text-sm">
        <Loader2 className="size-4 animate-spin" /> Loading…
      </div>
    );
  }
  if (error || !lead) {
    return <p className="text-muted-foreground p-8 text-sm">Lead not found.</p>;
  }

  const company = lead.prospect_company;
  const research = lead.research;
  const facts = research?.signals.facts ?? [];
  const working = lead.status === "discovered" || lead.status === "researching";

  return (
    <div className="mx-auto max-w-5xl p-8">
      <Link
        href="/leads"
        className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "mb-4 -ml-2")}
      >
        <ArrowLeft className="size-4" /> All leads
      </Link>

      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight">
              {company.name ?? company.domain}
            </h1>
            <LeadStatusBadge status={lead.status} />
          </div>
          <p className="text-muted-foreground mt-1 text-sm">
            {[company.industry, company.domain].filter(Boolean).join(" · ")}
          </p>
        </div>
        <div className="flex items-center gap-6">
          <div>
            <p className="text-muted-foreground text-xs">Fit</p>
            <div className="mt-1">
              <ScoreBadge score={lead.fit_score} />
            </div>
          </div>
          <div>
            <p className="text-muted-foreground text-xs">Confidence</p>
            <div className="mt-1">
              <ConfidenceMeter value={lead.confidence} />
            </div>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => rerun.mutate()}
            disabled={working || rerun.isPending}
          >
            <RotateCw className={cn("size-4", working && "animate-spin")} />
            {working ? "Working…" : "Re-run"}
          </Button>
        </div>
      </header>

      {lead.qualification_reason && (
        <p className="mt-4 text-sm leading-relaxed">{lead.qualification_reason}</p>
      )}
      {lead.status === "discovered" && lead.rejected_reason && (
        <p className="mt-4 text-sm text-red-700 dark:text-red-300">{lead.rejected_reason}</p>
      )}

      <Tabs defaultValue="qualification" className="mt-8">
        <TabsList>
          <TabsTrigger value="qualification">Qualification</TabsTrigger>
          <TabsTrigger value="research">Research ({facts.length})</TabsTrigger>
          <TabsTrigger value="outreach">Outreach ({lead.drafts.length})</TabsTrigger>
          <TabsTrigger value="timeline">Timeline</TabsTrigger>
        </TabsList>

        <TabsContent value="qualification" className="mt-6 space-y-6">
          <Section title="Criteria from your ideal customer">
            {lead.qualification_evidence.length > 0 ? (
              <ul className="divide-y rounded-lg border">
                {lead.qualification_evidence.map((c) => (
                  <CriterionRow key={c.criterion} criterion={c} />
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground text-sm italic">Not scored yet.</p>
            )}
            <p className="text-muted-foreground mt-2 text-xs">
              The score is computed from these verdicts. A criterion only counts as met or not met
              when a quote from their website backs it.
            </p>
          </Section>
          {lead.opportunity_summary && (
            <>
              <Separator />
              <Section title="How we could help">
                <p className="mb-3 text-sm leading-relaxed">{lead.opportunity_summary}</p>
                <EvidenceList items={lead.opportunity_evidence} />
              </Section>
            </>
          )}
        </TabsContent>

        <TabsContent value="research" className="mt-6 space-y-6">
          <Section title="Summary">
            <p className="text-sm leading-relaxed">{research?.summary ?? "Not researched yet."}</p>
          </Section>
          <Separator />
          <Section
            title={`Verified facts (${facts.length} of ${research?.signals.facts_proposed ?? 0} proposed)`}
          >
            <ul className="space-y-2.5">
              {facts.map((f) => (
                <li key={f.id} className="text-sm">
                  <span className="text-muted-foreground mr-1.5 font-mono text-xs">{f.id}</span>
                  {f.text}
                  <p className="text-muted-foreground mt-0.5 ml-7 text-xs">
                    <span className="italic">&ldquo;{f.quote}&rdquo;</span>{" "}
                    <SourceLink source={f.url} />
                  </p>
                </li>
              ))}
            </ul>
            {(research?.signals.injection_lines_removed ?? 0) > 0 && (
              <p className="mt-3 text-xs text-amber-700 dark:text-amber-300">
                {research?.signals.injection_lines_removed} line(s) on their site looked like
                instructions to an AI and were ignored.
              </p>
            )}
          </Section>
          <Separator />
          <Section title={`Pages read (${research?.sources.length ?? 0})`}>
            <ul className="space-y-1">
              {research?.sources.map((url) => (
                <li key={url}>
                  <SourceLink source={url} />
                </li>
              ))}
            </ul>
          </Section>
        </TabsContent>

        <TabsContent value="outreach" className="mt-6 space-y-4">
          {lead.drafts.length === 0 && (
            <p className="text-muted-foreground text-sm italic">
              {lead.status === "rejected" ? "Not a fit, so no email was drafted." : "No draft yet."}
            </p>
          )}
          {lead.drafts.map((draft) => (
            <div key={draft.id} className="rounded-lg border">
              <div className="flex items-center justify-between gap-4 border-b px-5 py-3">
                <div>
                  <p className="text-sm font-medium">{draft.subject}</p>
                  <p className="text-muted-foreground text-xs">
                    revision {draft.revision}
                    {draft.edited_by_human && " · edited by a human"}
                  </p>
                </div>
                <DraftStatusBadge status={draft.status} />
              </div>
              <pre className="px-5 py-4 font-sans text-sm leading-relaxed whitespace-pre-wrap">
                {draft.body}
              </pre>
              <div className="px-5 pb-4">
                <CriticVerdict verdict={draft.critic_verdict} />
              </div>
            </div>
          ))}
          {lead.drafts.some((d) => d.status === "pending" || d.status === "edited") && (
            <Link href="/approvals" className={buttonVariants({ size: "sm" })}>
              Review in Approvals
            </Link>
          )}
        </TabsContent>

        <TabsContent value="timeline" className="mt-6">
          <ol className="border-l">
            {lead.timeline.map((event) => (
              <li key={event.id} className="relative py-3 pl-6">
                <span className="bg-border absolute top-5 -left-[4.5px] size-2 rounded-full" />
                <p className="text-sm">{event.message}</p>
                <p className="text-muted-foreground text-xs">
                  {new Date(event.created_at).toLocaleString()}
                </p>
              </li>
            ))}
          </ol>
        </TabsContent>
      </Tabs>
    </div>
  );
}

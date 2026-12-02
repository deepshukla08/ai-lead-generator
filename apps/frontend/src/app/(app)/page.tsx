"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { LeadStatusBadge, ScoreBadge } from "@/components/badges";
import { PageHeader } from "@/components/page-header";
import { StatTile } from "@/components/stat-tile";
import { buttonVariants } from "@/components/ui/button";
import { useActiveCompany } from "@/lib/use-company";
import { useLeads, useOverview } from "@/lib/use-leads";

export default function DashboardPage() {
  const { company: profile, isPending } = useActiveCompany();
  const { data: overview } = useOverview(profile?.id);
  const { data: leads } = useLeads(profile?.id);

  if (!isPending && !profile) {
    return (
      <div className="flex h-96 flex-col items-center justify-center gap-4">
        <p className="text-muted-foreground text-sm">No company profile yet.</p>
        <Link href="/onboarding" className={buttonVariants()}>
          Teach the AI about your business <ArrowRight className="size-4" />
        </Link>
      </div>
    );
  }

  const top = (leads ?? []).slice(0, 6);

  return (
    <>
      <PageHeader
        title="Dashboard"
        description={profile ? `${profile.name}: pipeline at a glance` : "Loading…"}
        action={
          <Link href="/leads" className={buttonVariants({ size: "sm" })}>
            Add prospects <ArrowRight className="size-4" />
          </Link>
        }
      />

      <div className="space-y-8 p-8">
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <StatTile
            label="Knowledge items"
            value={overview?.knowledge_items ?? "—"}
            context={`cited from ${overview?.sources_ready ?? 0} sources`}
          />
          <StatTile
            label="Prospects"
            value={overview?.prospects ?? "—"}
            context={
              overview?.in_progress ? `${overview.in_progress} being researched` : "researched"
            }
          />
          <StatTile
            label="Qualified"
            value={overview?.qualified ?? "—"}
            context={`${overview?.rejected ?? 0} not a fit`}
          />
          <StatTile
            label="Awaiting approval"
            value={overview?.awaiting_approval ?? "—"}
            context={
              overview?.blocked_by_critic
                ? `${overview.blocked_by_critic} blocked by the Critic`
                : "nothing is sent without you"
            }
            emphasis={(overview?.awaiting_approval ?? 0) > 0}
          />
          <StatTile label="Approved" value={overview?.approved ?? "—"} context="ready to send" />
        </section>

        <section className="grid gap-8 lg:grid-cols-2">
          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-medium">Best-fit leads</h2>
              <Link href="/leads" className={buttonVariants({ variant: "ghost", size: "sm" })}>
                View all
              </Link>
            </div>
            <div className="divide-y rounded-lg border">
              {top.map((lead) => (
                <Link
                  key={lead.id}
                  href={`/leads/${lead.id}`}
                  className="hover:bg-accent/50 flex items-center gap-4 p-4 transition-colors"
                >
                  <ScoreBadge score={lead.fit_score} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">
                      {lead.prospect_company.name ?? lead.prospect_company.domain}
                    </p>
                    <p className="text-muted-foreground truncate text-xs">
                      {lead.prospect_company.industry ?? lead.prospect_company.domain}
                    </p>
                  </div>
                  <LeadStatusBadge status={lead.status} />
                </Link>
              ))}
              {top.length === 0 && (
                <p className="text-muted-foreground p-6 text-center text-sm">
                  No prospects yet. Paste a few websites on the Leads page.
                </p>
              )}
            </div>
          </div>

          <div>
            <h2 className="mb-3 font-medium">Recent activity</h2>
            <ol className="divide-y rounded-lg border">
              {overview?.activity.map((event) => (
                <li key={event.id} className="p-4">
                  <p className="text-sm">
                    <span className="font-medium">{event.company}</span>
                    <span className="text-muted-foreground">: </span>
                    {event.message}
                  </p>
                  <p className="text-muted-foreground mt-0.5 text-xs">
                    {new Date(event.created_at).toLocaleString()}
                  </p>
                </li>
              ))}
              {overview && overview.activity.length === 0 && (
                <li className="text-muted-foreground p-6 text-center text-sm">Nothing yet.</li>
              )}
            </ol>
          </div>
        </section>
      </div>
    </>
  );
}

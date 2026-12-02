"use client";

import { ArrowRight, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { AddProspects } from "@/components/add-prospects";
import { ConfidenceMeter, LeadStatusBadge, ScoreBadge } from "@/components/badges";
import { PageHeader } from "@/components/page-header";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useActiveCompany } from "@/lib/use-company";
import { useLeads } from "@/lib/use-leads";

export default function LeadExplorerPage() {
  const { company } = useActiveCompany();
  const { data: all = [], isPending } = useLeads(company?.id);
  const [query, setQuery] = useState("");

  const leads = useMemo(() => {
    const q = query.toLowerCase();
    return all.filter((lead) => {
      const c = lead.prospect_company;
      return !q || `${c.name ?? ""} ${c.domain} ${c.industry ?? ""}`.toLowerCase().includes(q);
    });
  }, [all, query]);

  return (
    <>
      <PageHeader
        title="Leads"
        description="Every prospect researched from its own website, scored with the evidence behind it."
        action={company && <AddProspects companyId={company.id} />}
      />

      <div className="p-8">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <Input
            placeholder="Search company, domain or industry…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="max-w-xs"
          />
          <span className="text-muted-foreground ml-auto text-sm tabular-nums">
            {leads.length} of {all.length}
          </span>
        </div>

        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-16">Fit</TableHead>
                <TableHead>Company</TableHead>
                <TableHead className="hidden lg:table-cell">Why</TableHead>
                <TableHead className="w-32">Confidence</TableHead>
                <TableHead className="w-36">Status</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {leads.map((lead) => (
                <TableRow key={lead.id}>
                  <TableCell>
                    <ScoreBadge score={lead.fit_score} />
                  </TableCell>
                  <TableCell>
                    <Link href={`/leads/${lead.id}`} className="block">
                      <p className="font-medium">
                        {lead.prospect_company.name ?? lead.prospect_company.domain}
                      </p>
                      <p className="text-muted-foreground text-xs">
                        {lead.prospect_company.industry
                          ? `${lead.prospect_company.industry} · `
                          : ""}
                        {lead.prospect_company.domain}
                      </p>
                    </Link>
                  </TableCell>
                  <TableCell className="text-muted-foreground hidden max-w-md text-sm whitespace-normal lg:table-cell">
                    <p className="line-clamp-2">
                      {lead.status === "rejected" || lead.status === "discovered"
                        ? (lead.rejected_reason ?? lead.qualification_reason ?? "Waiting to start")
                        : (lead.qualification_reason ??
                          (lead.status === "researching" ? "Reading their website…" : "—"))}
                    </p>
                  </TableCell>
                  <TableCell>
                    <ConfidenceMeter value={lead.confidence} />
                  </TableCell>
                  <TableCell>
                    <div className="flex items-center gap-1.5">
                      <LeadStatusBadge status={lead.status} />
                      {lead.critic_passed === false && lead.draft_status !== "rejected" && (
                        <span title="The Critic blocked this draft">
                          <ShieldAlert className="size-4 text-amber-600" />
                        </span>
                      )}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Link
                      href={`/leads/${lead.id}`}
                      className="text-muted-foreground hover:text-foreground"
                    >
                      <ArrowRight className="size-4" />
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
              {!isPending && leads.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-muted-foreground py-12 text-center">
                    {all.length === 0
                      ? "No prospects yet. Use Add prospects to paste a few websites."
                      : "No leads match this search."}
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      </div>
    </>
  );
}

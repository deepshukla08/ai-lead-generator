"use client";

import { FileText, Globe, Loader2, Quote } from "lucide-react";
import Link from "next/link";

import { CompanyEditor } from "@/components/company-editor";
import { KnowledgeDropZone, KnowledgeUploader } from "@/components/knowledge-uploader";
import { PageHeader } from "@/components/page-header";
import { ScrapeButton } from "@/components/scrape-button";
import { SourceRow } from "@/components/source-row";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import type { KnowledgeCategory } from "@/lib/types";
import { useActiveCompany } from "@/lib/use-company";

const SECTIONS: { key: KnowledgeCategory; label: string; hint: string }[] = [
  { key: "what_we_sell", label: "What we sell", hint: "Products and services" },
  { key: "ideal_customer", label: "Ideal customer", hint: "Who it is for" },
  { key: "proof_points", label: "Proof points", hint: "Results the AI may cite" },
  { key: "differentiators", label: "Differentiators", hint: "Why choose us" },
];

export default function KnowledgePage() {
  const { company: profile, isPending, error } = useActiveCompany();

  if (isPending) {
    return (
      <div className="text-muted-foreground flex h-64 items-center justify-center gap-2 text-sm">
        <Loader2 className="size-4 animate-spin" /> Loading…
      </div>
    );
  }

  if (error || !profile) {
    return (
      <div className="flex h-96 flex-col items-center justify-center gap-4">
        <p className="text-muted-foreground text-sm">No company profile yet.</p>
        <Link href="/onboarding" className={buttonVariants()}>
          Teach the AI about your business
        </Link>
      </div>
    );
  }

  const knowledge = profile.product_knowledge;
  const stats = knowledge.stats;
  const analyzing = profile.status === "analyzing";

  return (
    <>
      <PageHeader
        title="Company Knowledge"
        description="What the AI understands about your business. Every outreach claim traces back here."
        action={
          <Badge variant={profile.status === "ready" ? "default" : "secondary"}>
            {profile.status}
          </Badge>
        }
      />

      <div className="space-y-8 p-8">
        <section className="rounded-lg border p-5">
          <div className="mb-1 flex items-start justify-between gap-4">
            <h2 className="font-medium">{profile.name}</h2>
            <CompanyEditor profile={profile} />
          </div>
          {profile.website && (
            <a
              href={profile.website}
              target="_blank"
              rel="noreferrer"
              className="text-muted-foreground hover:text-foreground text-sm underline underline-offset-2"
            >
              {profile.website}
            </a>
          )}
          {profile.description && <p className="mt-3 text-sm">{profile.description}</p>}
          {profile.icp_description && (
            <>
              <p className="text-muted-foreground mt-4 text-xs font-medium tracking-wide uppercase">
                Ideal customer
              </p>
              <p className="mt-1 text-sm">{profile.icp_description}</p>
            </>
          )}
        </section>

        <section>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-medium">
              Sources{" "}
              <span className="text-muted-foreground font-normal">
                ({profile.sources?.length ?? 0})
              </span>
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              <ScrapeButton profile={profile} />
              <KnowledgeUploader companyId={profile.id} />
            </div>
          </div>
          <KnowledgeDropZone companyId={profile.id}>
            {profile.sources && profile.sources.length > 0 ? (
              <ul className="divide-y">
                {profile.sources.map((source) => (
                  <SourceRow key={source.id} source={source} companyId={profile.id} />
                ))}
              </ul>
            ) : (
              <div className="p-10 text-center">
                <p className="text-sm font-medium">No documents yet</p>
                <p className="text-muted-foreground mt-1 text-sm">
                  Drop files here, or use Add document. Without them the AI has nothing to base its
                  claims on.
                </p>
              </div>
            )}
          </KnowledgeDropZone>
        </section>

        <section>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <h2 className="font-medium">Extracted knowledge</h2>
            {analyzing && (
              <span className="text-muted-foreground flex items-center gap-1.5 text-sm">
                <Loader2 className="size-3.5 animate-spin" /> Reading your sources…
              </span>
            )}
            {stats && !analyzing && (
              <span className="text-muted-foreground text-sm">
                {stats.kept} facts, each checked word-for-word against its source
                {stats.dropped_unverified > 0 &&
                  ` · ${stats.dropped_unverified} unverifiable dropped`}
                {stats.injection_lines_removed > 0 &&
                  ` · ${stats.injection_lines_removed} suspicious lines ignored`}
              </span>
            )}
          </div>
          {knowledge.error && !analyzing && (
            <p className="mb-3 text-sm text-red-700 dark:text-red-300">
              Last run failed: {knowledge.error}
            </p>
          )}
          {!stats && !analyzing && (
            <p className="text-muted-foreground rounded-lg border border-dashed p-6 text-sm">
              Nothing extracted yet. Add a document or read your website above.
            </p>
          )}
          <div className="grid gap-4 md:grid-cols-2">
            {SECTIONS.map(({ key, label, hint }) => {
              const items = knowledge[key] ?? [];
              if (!stats) return null;
              return (
                <div key={key} className="rounded-lg border p-4">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="text-sm font-medium">{label}</p>
                    <p className="text-muted-foreground text-xs">{hint}</p>
                  </div>
                  {items.length === 0 ? (
                    <p className="text-muted-foreground mt-3 text-sm italic">
                      Nothing in your sources supports this yet.
                    </p>
                  ) : (
                    <ul className="mt-3 space-y-3">
                      {items.map((item) => (
                        <li key={item.text} className="text-sm">
                          <p>{item.text}</p>
                          <p className="text-muted-foreground mt-1 flex items-start gap-1.5 text-xs">
                            <Quote className="mt-0.5 size-3 shrink-0" />
                            <span>
                              <span className="italic">&ldquo;{item.quote}&rdquo;</span>
                              <span className="ml-1.5 inline-flex items-center gap-1 whitespace-nowrap">
                                {item.source_url ? (
                                  <Globe className="size-3" />
                                ) : (
                                  <FileText className="size-3" />
                                )}
                                {item.source_url
                                  ? item.source_url.replace(/^https?:\/\//, "")
                                  : item.source_title}
                              </span>
                            </span>
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </>
  );
}

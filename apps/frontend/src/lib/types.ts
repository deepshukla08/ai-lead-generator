/** Mirrors the API's Pydantic schemas. */

export type CompanyProfileStatus = "onboarding" | "analyzing" | "ready";
export type KnowledgeSourceKind =
  "brochure" | "pitch_deck" | "case_study" | "documentation" | "website" | "other";
export type KnowledgeSourceStatus = "pending" | "parsing" | "ready" | "failed";
export type LeadStatus =
  "discovered" | "researching" | "qualified" | "rejected" | "outreach_ready" | "approved" | "sent";
export type DraftStatus = "pending" | "approved" | "rejected" | "edited" | "skipped";

export interface KnowledgeSource {
  id: string;
  kind: KnowledgeSourceKind;
  original_filename: string | null;
  source_url: string | null;
  mime_type: string | null;
  size_bytes: number | null;
  status: KnowledgeSourceStatus;
  error: string | null;
  parsed_at: string | null;
  created_at: string;
}

/** One extracted fact, with the verbatim quote that was checked against its source. */
export interface KnowledgeItem {
  text: string;
  quote: string;
  source_id: string;
  source_title: string;
  source_url: string | null;
}

export type KnowledgeCategory =
  "what_we_sell" | "ideal_customer" | "proof_points" | "differentiators";

export interface ProductKnowledge extends Partial<Record<KnowledgeCategory, KnowledgeItem[]>> {
  stats?: {
    proposed: number;
    kept: number;
    dropped_unverified: number;
    injection_lines_removed: number;
    documents_read: number;
  };
  model?: string;
  generated_at?: string;
  error?: string;
}

export interface CompanyProfile {
  id: string;
  name: string;
  website: string | null;
  description: string | null;
  icp_description: string | null;
  status: CompanyProfileStatus;
  product_knowledge: ProductKnowledge;
  knowledge_ready_at: string | null;
  created_at: string;
  updated_at: string;
  sources?: KnowledgeSource[];
}

export interface Evidence {
  id: string;
  claim: string;
  quote: string;
  source: string;
}

export interface Criterion {
  criterion: string;
  importance: number;
  verdict: "met" | "not_met" | "unknown";
  reason: string;
  evidence: Evidence[];
}

export interface ProspectCompany {
  id: string;
  domain: string;
  name: string | null;
  website: string | null;
  description: string | null;
  industry: string | null;
  last_researched_at: string | null;
}

export interface Fact {
  id: string;
  text: string;
  quote: string;
  url: string;
}

export interface Research {
  id: string;
  summary: string | null;
  signals: {
    facts?: Fact[];
    industry?: string | null;
    facts_proposed?: number;
    facts_verified?: number;
    injection_lines_removed?: number;
  };
  sources: string[];
  model: string | null;
  created_at: string;
}

export interface Lead {
  id: string;
  status: LeadStatus;
  fit_score: number | null;
  confidence: number | null;
  qualification_reason: string | null;
  qualification_evidence: Criterion[];
  opportunity_summary: string | null;
  opportunity_evidence: Evidence[];
  rejected_reason: string | null;
  created_at: string;
  updated_at: string;
  prospect_company: ProspectCompany;
  draft_status?: DraftStatus | null;
  critic_passed?: boolean | null;
}

export interface CriticVerdict {
  passed?: boolean;
  notes?: string[];
  unsupported?: { sentence: string; why: string }[];
  claims?: { text: string; evidence_ids: string[] }[];
  auto_revisions?: number;
  rechecked_after_edit?: boolean;
  checked_at?: string;
}

export interface EmailDraft {
  id: string;
  lead_id: string;
  subject: string | null;
  body: string | null;
  status: DraftStatus;
  revision: number;
  edited_by_human: boolean;
  critic_verdict: CriticVerdict;
  created_at: string;
  updated_at: string;
}

export interface QueueDraft extends EmailDraft {
  company_name: string;
  domain: string;
  fit_score: number | null;
}

export interface TimelineEvent {
  id: string;
  kind: string;
  message: string | null;
  created_at: string;
}

export interface LeadDetail extends Lead {
  research: Research | null;
  drafts: EmailDraft[];
  timeline: TimelineEvent[];
}

export interface Overview {
  knowledge_items: number;
  sources_ready: number;
  prospects: number;
  in_progress: number;
  qualified: number;
  rejected: number;
  awaiting_approval: number;
  blocked_by_critic: number;
  approved: number;
  activity: {
    id: string;
    lead_id: string | null;
    kind: string;
    message: string | null;
    company: string;
    created_at: string;
  }[];
}

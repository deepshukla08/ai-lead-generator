"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { Lead, LeadDetail, Overview, QueueDraft } from "@/lib/types";

const busy = (lead: Lead) => lead.status === "discovered" || lead.status === "researching";

export function useLeads(companyId: string | undefined) {
  return useQuery({
    queryKey: ["leads", companyId],
    queryFn: () => api<Lead[]>(`/companies/${companyId}/leads`),
    enabled: !!companyId,
    refetchInterval: (query) => (query.state.data?.some(busy) ? 2_000 : 15_000),
  });
}

export function useLead(leadId: string) {
  return useQuery({
    queryKey: ["lead", leadId],
    queryFn: () => api<LeadDetail>(`/leads/${leadId}`),
    refetchInterval: (query) => (query.state.data && busy(query.state.data) ? 2_000 : false),
  });
}

export function useOverview(companyId: string | undefined) {
  return useQuery({
    queryKey: ["overview", companyId],
    queryFn: () => api<Overview>(`/companies/${companyId}/overview`),
    enabled: !!companyId,
    refetchInterval: (query) => ((query.state.data?.in_progress ?? 0) > 0 ? 2_000 : 15_000),
  });
}

export function useApprovalQueue(companyId: string | undefined) {
  return useQuery({
    queryKey: ["drafts", companyId],
    queryFn: () => api<QueueDraft[]>(`/companies/${companyId}/drafts`),
    enabled: !!companyId,
    refetchInterval: 10_000,
  });
}

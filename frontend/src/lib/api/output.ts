import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import type {
  BillingSummaryOut,
  DashboardOut,
  ExportCreate,
  ExportOut,
  LLMProvidersOut,
  PackageOptions,
  PackagePreview,
  PreviewOut,
  PricingPlanOut,
  PricingPlanUpsert,
  RazorpayOrderIn,
  RazorpayOrderOut,
  RazorpayVerifyIn,
  ReviewOut,
  SubmissionChecklist,
  TemplateInfo,
  TransparencyOut,
  UsageOut,
} from "@/lib/types";

export const outputApi = {
  handoff: (id: string) => api.get<{ packages: ExportOut[]; revision: string | null }>(`/projects/${id}/handoff`),
  previewPackage: (id: string, options: PackageOptions) =>
    api.post<PackagePreview>(`/projects/${id}/handoff/preview`, options),
  freezePackage: (id: string, options: PackageOptions, token: string) =>
    api.post<ExportOut>(`/projects/${id}/handoff`, { options, preview_token: token, confirmed: true }),
  checklist: (id: string) => api.get<SubmissionChecklist>(`/projects/${id}/submission-checklist`),
  judgment: (id: string, body: { revision: string; outcome: "reviewed" | "revise"; note: string }) =>
    api.post<void>(`/projects/${id}/submission-checklist/judgment`, body),
  reviews: (projectId: string, params?: { kind?: string; section_id?: string; limit?: number }) =>
    api.get<ReviewOut[]>(`/projects/${projectId}/reviews`, { query: params }),
  review: (reviewId: string) => api.get<ReviewOut>(`/reviews/${reviewId}`),
  templates: () => api.get<TemplateInfo[]>("/templates"),
  createExport: (projectId: string, body: ExportCreate) => api.post<ExportOut>(`/projects/${projectId}/exports`, body),
  exports: (projectId: string) => api.get<ExportOut[]>(`/projects/${projectId}/exports`),
  exportJob: (exportId: string) => api.get<ExportOut>(`/exports/${exportId}`),
  download: (exportId: string) => api.blob(`/exports/${exportId}/download`),
  preview: (projectId: string, format: "markdown" | "latex") =>
    api.get<PreviewOut>(`/projects/${projectId}/preview`, { query: { format } }),
  transparency: (projectId: string) => api.get<TransparencyOut>(`/projects/${projectId}/transparency`),
  usage: () => api.get<UsageOut>("/usage"),
  dashboard: () => api.get<DashboardOut>("/dashboard"),
  llmProviders: () => api.get<LLMProvidersOut>("/llm/providers"),
  pricing: () => api.get<PricingPlanOut[]>("/pricing", { anonymous: true }),
  adminPricing: () => api.get<PricingPlanOut[]>("/admin/pricing"),
  upsertPricing: (body: PricingPlanUpsert) => api.post<PricingPlanOut>("/admin/pricing", body),
  billingSummary: () => api.get<BillingSummaryOut>("/billing/summary"),
  razorpayCreateOrder: (body: RazorpayOrderIn) => api.post<RazorpayOrderOut>("/billing/razorpay/order", body),
  razorpayVerify: (body: RazorpayVerifyIn) => api.post<{ ok: boolean; plan: string; status: string }>("/billing/razorpay/verify", body),
  grantSubscription: (body: { email: string; plan_key: string; status?: string; trial_days?: number | null }) =>
    api.post<{ ok: boolean; email: string; plan: string; status: string }>("/admin/subscriptions/grant", body),
  adminStats: () => api.get<{
    users: number;
    projects: number;
    runs: Record<string, number>;
    llm: { provider: string; status: string; calls: number; cost_usd: number; avg_latency_ms: number }[];
  }>("/admin/stats"),
  adminUsers: () => api.get<{
    id: string;
    email: string;
    full_name: string;
    role: string;
    is_active: boolean;
    created_at: string;
    plan: string;
    subscription_status: string;
    trial_ends_at: string | null;
    paid_tokens_used: number;
    monthly_token_quota: number;
  }[]>("/admin/users"),
  adminUpdateUser: (userId: string, body: { is_active?: boolean; role?: "user" | "admin" }) =>
    api.patch<{ ok: boolean }>(`/admin/users/${userId}`, body),
};

export function useReviews(projectId: string, kind?: string) {
  return useQuery({
    queryKey: qk.projects.reviews(projectId, kind),
    queryFn: () => outputApi.reviews(projectId, { kind, limit: 30 }),
  });
}

export function useTemplates() {
  return useQuery({ queryKey: qk.templates, queryFn: outputApi.templates, staleTime: 3_600_000 });
}

export function useExports(projectId: string) {
  return useQuery({
    queryKey: qk.projects.exports(projectId),
    queryFn: () => outputApi.exports(projectId),
    refetchInterval: (q) =>
      (q.state.data ?? []).some((e) => e.status !== "ready" && e.status !== "failed") ? 2000 : false,
  });
}

export function useCreateExport(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ExportCreate) => outputApi.createExport(projectId, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.projects.exports(projectId) }),
  });
}

export function usePreview(projectId: string, format: "markdown" | "latex") {
  return useQuery({ queryKey: qk.projects.preview(projectId, format), queryFn: () => outputApi.preview(projectId, format) });
}

export function useTransparency(projectId: string) {
  return useQuery({ queryKey: qk.projects.transparency(projectId), queryFn: () => outputApi.transparency(projectId) });
}

export function useUsage() {
  return useQuery({ queryKey: qk.usage, queryFn: outputApi.usage });
}

export function useDashboard() {
  return useQuery({ queryKey: qk.dashboard, queryFn: outputApi.dashboard });
}

export function useLLMProviders() {
  return useQuery({ queryKey: qk.llmProviders, queryFn: outputApi.llmProviders, staleTime: 30_000 });
}

export function usePricing() {
  return useQuery({ queryKey: qk.pricing, queryFn: outputApi.pricing, staleTime: 60_000 });
}

export function useAdminPricing(enabled = true) {
  return useQuery({ queryKey: qk.adminPricing, queryFn: outputApi.adminPricing, enabled, staleTime: 5_000 });
}

export function useUpsertPricing() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: outputApi.upsertPricing,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.adminPricing });
      qc.invalidateQueries({ queryKey: qk.pricing });
    },
  });
}

export function useBillingSummary(enabled = true) {
  return useQuery({ queryKey: qk.billingSummary, queryFn: outputApi.billingSummary, enabled });
}

export function useRazorpayCreateOrder() {
  // Both call sites wrap this in their own try/catch and show a toast, so
  // the generic global mutation-error toast would otherwise duplicate it.
  return useMutation({ mutationFn: outputApi.razorpayCreateOrder, meta: { silent: true } });
}

export function useRazorpayVerify() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: outputApi.razorpayVerify,
    // Both call sites (landing page, settings) show their own richer error
    // toast (including the payment ID for support) when verification fails
    // after a successful charge, so the generic global mutation-error toast
    // would otherwise duplicate the message.
    meta: { silent: true },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.usage });
      qc.invalidateQueries({ queryKey: qk.billingSummary });
      qc.invalidateQueries({ queryKey: qk.dashboard });
    },
  });
}

export function useGrantSubscription() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: outputApi.grantSubscription,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: qk.usage });
      qc.invalidateQueries({ queryKey: qk.billingSummary });
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
    },
  });
}

export function useAdminStats(enabled = true) {
  return useQuery({ queryKey: ["admin", "stats"], queryFn: outputApi.adminStats, enabled });
}

export function useAdminUsers(enabled = true) {
  return useQuery({ queryKey: ["admin", "users"], queryFn: outputApi.adminUsers, enabled });
}

export function useAdminUpdateUser() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, body }: { userId: string; body: { is_active?: boolean; role?: "user" | "admin" } }) =>
      outputApi.adminUpdateUser(userId, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
    },
  });
}

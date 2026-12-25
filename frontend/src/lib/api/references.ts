import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { qk } from "./keys";
import type { CitationStyle, DedupeOut, EvidenceOut, EvidenceUpdate, ReferenceIn, ReferenceOut, ReferenceUpdate } from "@/lib/types";

export const referencesApi = {
  formats: (id: string) => api.get<Record<CitationStyle | "bibtex", string>>(`/references/${id}/formats`),
  list: (projectId: string, style?: string) =>
    api.get<ReferenceOut[]>(`/projects/${projectId}/references`, { query: { style } }),
  create: (projectId: string, body: ReferenceIn) => api.post<ReferenceOut>(`/projects/${projectId}/references`, body),
  fromDoi: (projectId: string, doi: string) => api.post<ReferenceOut>(`/projects/${projectId}/references/from-doi`, { doi }),
  update: (refId: string, body: ReferenceUpdate) => api.patch<ReferenceOut>(`/references/${refId}`, body),
  remove: (refId: string, force = false) => api.del(`/references/${refId}`, { query: { force: force || undefined } }),
  verify: (refId: string) => api.post<ReferenceOut>(`/references/${refId}/verify`),
  dedupe: (projectId: string) => api.post<DedupeOut>(`/projects/${projectId}/references/dedupe`),
  bibtex: (projectId: string) => api.blob(`/projects/${projectId}/references.bib`),
  evidence: (projectId: string, params?: { section_id?: string; status?: string; claim_id?: string }) =>
    api.get<EvidenceOut[]>(`/projects/${projectId}/evidence`, { query: params }),
  updateEvidence: (claimId: string, body: EvidenceUpdate) => api.patch<EvidenceOut>(`/evidence/${claimId}`, body),
};

export function useReferences(projectId: string | undefined) {
  return useQuery({
    queryKey: qk.projects.references(projectId ?? ""),
    queryFn: () => referencesApi.list(projectId!),
    enabled: !!projectId,
  });
}

export function useReferenceMutations(projectId: string) {
  const qc = useQueryClient();
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: qk.projects.references(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.transparency(projectId) });
    qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "markdown") });
    qc.invalidateQueries({ queryKey: qk.projects.preview(projectId, "latex") });
  };
  return {
    create: useMutation({ mutationFn: (b: ReferenceIn) => referencesApi.create(projectId, b), onSuccess: invalidate }),
    fromDoi: useMutation({
      mutationFn: (doi: string) => referencesApi.fromDoi(projectId, doi),
      onSuccess: () => {
        invalidate();
        qc.invalidateQueries({ queryKey: qk.projects.sources(projectId) });
      },
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: ReferenceUpdate }) => referencesApi.update(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: ({ id, force }: { id: string; force?: boolean }) => referencesApi.remove(id, force),
      onSuccess: invalidate,
      // 409 (reference is cited) is handled by the caller with a force-delete confirmation
      meta: { silent: true },
    }),
    verify: useMutation({ mutationFn: (id: string) => referencesApi.verify(id), onSuccess: invalidate }),
    dedupe: useMutation({
      mutationFn: () => referencesApi.dedupe(projectId),
      onSuccess: () => {
        invalidate();
        qc.invalidateQueries({ queryKey: qk.projects.sections(projectId) });
      },
    }),
  };
}

export function useEvidence(projectId: string, claimId?: string) {
  return useQuery({ queryKey: [...qk.projects.evidence(projectId), claimId],
    queryFn: () => referencesApi.evidence(projectId, { claim_id: claimId }) });
}

export function useUpdateEvidence(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: EvidenceUpdate }) => referencesApi.updateEvidence(id, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.projects.evidence(projectId) }),
  });
}

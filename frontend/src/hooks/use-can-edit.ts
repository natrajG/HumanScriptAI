"use client";
import { useProjectRole } from "@/lib/api/projects";

export function useProjectPermissions(projectId: string) {
  const { data } = useProjectRole(projectId);
  const role = data?.role ?? null;
  return {
    role,
    isOwner: role === "owner",
    canEdit: role === "owner" || role === "editor",
    canComment: role === "owner" || role === "editor" || role === "reviewer",
  };
}

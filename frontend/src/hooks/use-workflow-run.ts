"use client";
import { useCallback, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { useCreateRun, useRuns, RUN_TERMINAL } from "@/lib/api/research";
import type { JsonObject, RunOut, Workflow } from "@/lib/types";
import { humanize, newIdempotencyKey } from "@/lib/utils";

/**
 * Start a workflow run and track it. Picks up an already-active run of the same workflow (e.g. after reload),
 * and invalidates the given query keys when the run finishes.
 */
export function useWorkflowRun(projectId: string, workflow: Workflow, invalidate: readonly (readonly unknown[])[] = []) {
  const qc = useQueryClient();
  const runs = useRuns(projectId, workflow);
  const create = useCreateRun(projectId);
  const [runId, setRunId] = useState<string | null>(null);

  useEffect(() => {
    if (runId) return;
    const active = runs.data?.find((r) => !RUN_TERMINAL.has(r.status));
    if (active) setRunId(active.id);
  }, [runs.data, runId]);

  const start = useCallback(
    (params: JsonObject = {}) =>
      create.mutate(
        { workflow, params, idempotency_key: newIdempotencyKey(workflow), priority: "normal" },
        {
          onSuccess: (run) => {
            setRunId(run.id);
            toast.success(`${humanize(workflow)} started`);
          },
        },
      ),
    [create, workflow],
  );

  const onDone = useCallback(
    (run: RunOut) => {
      if (run.status === "succeeded") toast.success(`${humanize(run.workflow)} finished`);
      else toast.error(`${humanize(run.workflow)} failed: ${run.error ?? "unknown error"}`);
      for (const key of invalidate) qc.invalidateQueries({ queryKey: key as unknown[] });
      qc.invalidateQueries({ queryKey: ["projects", projectId, "runs"] });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [qc, projectId, JSON.stringify(invalidate)],
  );

  const latest = runs.data?.[0];
  return { runId, start, onDone, starting: create.isPending, latest, runs };
}

import type { ProjectSummary } from "@/lib/types";
import { Progress } from "@/components/ui/progress";
import { formatNumber } from "@/lib/utils";

export function ProjectProgress({ project, target }: { project: ProjectSummary; target?: number }) {
  const sectionsPct = project.sections_total ? (project.sections_drafted / project.sections_total) * 100 : 0;
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs text-muted-foreground">
        <span>{project.sections_drafted}/{project.sections_total} sections drafted</span>
        <span className="tabular-nums">{formatNumber(project.word_count)}{target ? ` / ${formatNumber(target)}` : ""} words</span>
      </div>
      <Progress value={sectionsPct} aria-label={`${Math.round(sectionsPct)}% of sections drafted`} />
    </div>
  );
}

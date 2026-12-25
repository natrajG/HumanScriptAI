"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { qk } from "@/lib/api/keys";
import { researchApi, useSources } from "@/lib/api/research";
import { authorLine, ExternalLinks } from "./external-links";

export function ResearchGraph({ projectId, canEdit, onChoose }: {
  projectId: string; canEdit: boolean; onChoose: (ids: string[]) => void;
}) {
  const sources = useSources(projectId);
  const [focusId, setFocusId] = useState("");
  const [inspectId, setInspectId] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const papers = sources.data?.filter((s) => s.included) ?? [];
  const byId = new Map(papers.map((s) => [s.id, s]));
  const focus = byId.get(focusId) ?? papers[0];
  const links = useQuery({
    queryKey: qk.projects.similar(projectId, focus?.id ?? ""),
    queryFn: () => researchApi.similar(projectId, focus.id),
    enabled: !!focus, retry: false,
  });
  if (sources.isError) return <p role="alert">{sources.error.message}</p>;
  if (sources.isLoading) return <p>Loading papers…</p>;
  if (!focus) return <p>Include papers in the Library to explore them here.</p>;

  const inspected = byId.get(inspectId) ?? focus;
  const selected = chosen.filter((id) => byId.has(id));
  const neighbours = (links.isError ? [] : links.data ?? []).filter((edge) => byId.has(edge.source_id));
  const nodes = [focus, ...neighbours.map((edge) => byId.get(edge.source_id)!)];
  const positions = nodes.map((paper, i) => {
    const angle = (i - 1) * 2 * Math.PI / Math.max(1, neighbours.length) - Math.PI / 2;
    return { paper, x: i ? 50 + 39 * Math.cos(angle) : 50, y: i ? 50 + 39 * Math.sin(angle) : 50 };
  });
  const ordered = [...nodes, ...papers.filter((p) => !nodes.some((n) => n.id === p.id))];
  return (
    <div className="space-y-4">
      <label className="block text-sm font-medium">Focus paper
        <select className="mt-1 block w-full rounded-md border bg-background p-2"
          value={focus.id} onChange={(e) => { setFocusId(e.target.value); setInspectId(""); }}>
          {papers.map((paper) => <option key={paper.id} value={paper.id}>{paper.title}</option>)}
        </select>
      </label>
      <p className="text-sm text-muted-foreground">
        Lines show title and available abstract embedding similarity, not citations or agreement.
        Up to nine papers with positive cosine similarity are shown. Higher scores mean closer matches.
        Node positions are for layout only.
      </p>
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="min-w-0 space-y-3">
          {links.isError ? <div role="alert">Similarity unavailable. You can still use the list.{" "}
            <Button variant="outline" size="sm" onClick={() => links.refetch()}>Retry</Button>
          </div> : links.isLoading ? <p>Finding similar papers…</p> : !neighbours.length ?
            <p>No positive matches or missing embeddings. Use the paper list below.</p> :
            <div className="relative mx-auto aspect-square w-full max-w-sm" role="group" aria-label="Paper similarity graph">
              <svg viewBox="0 0 100 100" className="absolute inset-0 w-full text-muted-foreground" aria-hidden>
                {positions.slice(1).map(({ paper, x, y }) => (
                  <line key={paper.id} x1="50" y1="50" x2={x} y2={y} stroke="currentColor" strokeWidth="0.5" />
                ))}
              </svg>
              {positions.map(({ paper, x, y }, i) => (
                <Button key={paper.id} variant={inspected.id === paper.id ? "default" : "outline"}
                  className="absolute h-10 w-10 -translate-x-1/2 -translate-y-1/2 rounded-full"
                  style={{ left: `${x}%`, top: `${y}%` }} title={paper.title}
                  aria-label={`Inspect ${i + 1}: ${paper.title}`} aria-pressed={inspected.id === paper.id}
                  onClick={() => setInspectId(paper.id)}>{i + 1}</Button>
              ))}
            </div>}
          <article aria-live="polite" className="space-y-2 rounded-md border p-3 text-sm">
            <h3 className="font-semibold">{inspected.title}</h3>
            <p>{authorLine(inspected.authors)} · {inspected.year ?? "n.d."} · {inspected.provider}</p>
            <p>{inspected.abstract || "No abstract available."}</p>
            <ExternalLinks doi={inspected.doi} url={inspected.url} pdfUrl={inspected.pdf_url} />
            {inspected.id !== focus.id && <Button size="sm" variant="outline"
              onClick={() => setFocusId(inspected.id)}>Focus on this paper</Button>}
          </article>
        </div>
        <div className="min-w-0 space-y-3">
          <h3 className="font-medium">Included papers</h3>
          {canEdit && <div className="flex flex-wrap gap-2">
            {!!neighbours.length && <Button variant="outline" size="sm"
              onClick={() => setChosen(nodes.map((p) => p.id))}>Select this cluster</Button>}
            <Button size="sm" variant="ghost" onClick={() => setChosen([])}>Clear</Button>
            <Button size="sm" disabled={!selected.length} onClick={() => onChoose(selected)}>
              Use in source chat ({selected.length}/10)
            </Button>
          </div>}
          <ul className="max-h-[32rem] divide-y overflow-auto text-sm">
            {ordered.map((paper, i) => (
              <li key={paper.id} className="flex items-start gap-2 py-2">
                {canEdit && <input type="checkbox" className="mt-1" aria-label={`Select ${paper.title}`}
                  checked={selected.includes(paper.id)} disabled={selected.length >= 10 && !selected.includes(paper.id)}
                  onChange={(e) => setChosen(e.target.checked ? [...selected, paper.id] : selected.filter((id) => id !== paper.id))} />}
                <button className="text-left hover:underline" aria-pressed={inspected.id === paper.id}
                  onClick={() => setInspectId(paper.id)}>
                  {i < nodes.length && `${i + 1}. `}{paper.title}
                  <span className="block text-xs text-muted-foreground">
                    {paper.year ?? "n.d."}{i === 0 ? " · Focus" : i < nodes.length && ` · Similarity ${neighbours[i - 1].similarity.toFixed(3)}`}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

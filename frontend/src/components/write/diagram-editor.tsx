import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useFigureImage, type Diagram, type DiagramStep } from "@/lib/api/assets";
import { downloadBlob } from "@/lib/utils";
import { diagramPng, diagramSvg, diagramUrl, parseSteps } from "./diagram";

export const emptyDiagram: Diagram = { steps: [], layout: "horizontal", theme: "blue", ratio: "16:9" };

function Choice<T extends string>({ label, values, value, change }: {
  label: string; values: T[]; value: T; change: (value: T) => void;
}) {
  return <label className="flex flex-col gap-1 text-xs">{label}
    <select className="rounded border bg-background p-2" value={value}
      onChange={e => change(values[e.target.selectedIndex])}>
      {values.map(v => <option key={v} value={v}>{v}</option>)}
    </select>
  </label>;
}

export function SavedDiagramDownloads({ diagram, project, id }: { diagram: Diagram; project: string; id: string }) {
  const image = useFigureImage(project, id);
  return <DiagramDownloads diagram={diagram} stored={image.data ?? null} />;
}

export function DiagramDownloads({ diagram, stored }: { diagram: Diagram; stored?: Blob | null }) {
  const [busy, setBusy] = useState(false);
  async function png() {
    setBusy(true);
    try {
      downloadBlob(stored ?? await diagramPng(diagram), "diagram.png");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not export PNG.");
    } finally {
      setBusy(false);
    }
  }
  return <>
    <Button type="button" size="sm" variant="outline" disabled={stored === null} loading={busy} onClick={png}>
      Download PNG</Button>
    <Button type="button" size="sm" variant="outline" onClick={() =>
      downloadBlob(new Blob([diagramSvg(diagram)], { type: "image/svg+xml" }), "diagram.svg")}>Download SVG</Button>
  </>;
}

export function DiagramEditor({ diagram, change }: { diagram: Diagram; change: (diagram: Diagram) => void }) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const { steps } = diagram;
  function update(i: number, patch: Partial<DiagramStep>) {
    change({ ...diagram, steps: steps.map((s, index) => index === i ? { ...s, ...patch } : s) });
  }
  function build() {
    try {
      change({ ...diagram, steps: parseSteps(text) });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Check your steps.");
    }
  }
  if (!steps.length) return <div className="space-y-2">
    <label>Describe a flow with 2–6 short steps. Separate them with -&gt; or new lines.
      <textarea className="block w-full rounded border bg-background p-2" rows={3} value={text}
        placeholder="Collect samples -> Screen samples -> Analyze" onChange={e => setText(e.target.value)} />
    </label>
    {error && <p role="alert">{error}</p>}
    <Button type="button" onClick={build}>Build diagram</Button>
  </div>;
  return <div className="space-y-3">
    <p>Draft preview · Conceptual illustration, not measured results. Arrows connect adjacent steps.</p>
    {/* Local SVG built from fixed shapes and escaped label text. */}
    {/* eslint-disable-next-line @next/next/no-img-element */}
    <img className="mx-auto max-h-72 max-w-full border" src={diagramUrl(diagram)} alt="Draft diagram preview" />
    <div className="flex flex-wrap gap-3">
      <Choice label="Layout" values={["horizontal", "vertical"]} value={diagram.layout}
        change={layout => change({ ...diagram, layout })} />
      <Choice label="Aspect ratio" values={["16:9", "4:3", "1:1"]} value={diagram.ratio}
        change={ratio => change({ ...diagram, ratio })} />
      <Choice label="Style" values={["blue", "green", "mono"]} value={diagram.theme}
        change={theme => change({ ...diagram, theme })} />
    </div>
    {steps.map((step, i) => <div className="flex flex-wrap items-end gap-2" key={i}>
      <label className="min-w-32 flex-1 text-xs">Step {i + 1}
        <Input required maxLength={36} value={step.label} onChange={e => update(i, { label: e.target.value })} />
      </label>
      <Choice label={`Shape ${i + 1}`} values={["box", "rounded", "oval"]} value={step.shape}
        change={shape => update(i, { shape })} />
      {i < steps.length - 1 && <Choice label={`Arrow ${i + 1}`} values={["forward", "reverse", "both", "none"]}
        value={step.arrow} change={arrow => update(i, { arrow })} />}
      <Button type="button" size="sm" variant="outline" disabled={steps.length >= 6}
        onClick={() => change({ ...diagram, steps: [...steps.slice(0, i), { ...step, arrow: "forward" }, ...steps.slice(i)] })}>
        Duplicate</Button>
      <Button type="button" size="sm" variant="ghost" disabled={steps.length <= 2} onClick={() => {
        const next = steps.filter((_, j) => j !== i);
        next[next.length - 1] = { ...next[next.length - 1], arrow: "none" };
        change({ ...diagram, steps: next });
      }}>Remove</Button>
    </div>)}
  </div>;
}

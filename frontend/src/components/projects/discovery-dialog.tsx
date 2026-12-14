"use client";
import { useState } from "react";
import { Telescope } from "lucide-react";
import type { JsonObject, SearchProvider } from "@/lib/types";
import { SEARCH_PROVIDERS } from "@/lib/providers-list";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { ListInput } from "@/components/common/list-input";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";

/** Configure and start the discovery workflow (search → screen → analyse abstracts → gap hypotheses). */
export function DiscoveryDialog({ onStart, disabled, loading }: { onStart: (params: JsonObject) => void; disabled?: boolean; loading?: boolean }) {
  const [open, setOpen] = useState(false);
  const [queries, setQueries] = useState<string[]>([]);
  const [providers, setProviders] = useState<SearchProvider[]>(["openalex", "crossref", "arxiv"]);
  const [perProvider, setPerProvider] = useState(6);
  const [maxAnalyze, setMaxAnalyze] = useState(12);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button disabled={disabled} loading={loading}><Telescope /> Run discovery</Button>
      </DialogTrigger>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Literature discovery</DialogTitle>
          <DialogDescription>
            Agents search scholarly indexes, screen results for relevance, analyse abstracts and propose research-gap
            hypotheses for you to validate. Leave queries empty to derive them from your topic and keywords.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label>Search queries (optional)</Label>
            <ListInput label="query" value={queries} onChange={setQueries} placeholder="e.g. federated learning clinical text" max={8} maxLength={300} />
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Providers</legend>
            <div className="grid grid-cols-2 gap-2">
              {SEARCH_PROVIDERS.map((p) => (
                <label key={p.value} className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={providers.includes(p.value)}
                    onCheckedChange={(c) => setProviders((prev) => (c ? [...prev, p.value] : prev.filter((x) => x !== p.value)))}
                  />
                  {p.label}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="per_provider">Results per provider</Label>
              <Input id="per_provider" type="number" min={1} max={25} value={perProvider} onChange={(e) => setPerProvider(Math.max(1, Math.min(25, +e.target.value || 1)))} />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="max_analyze">Papers to analyse</Label>
              <Input id="max_analyze" type="number" min={1} max={40} value={maxAnalyze} onChange={(e) => setMaxAnalyze(Math.max(1, Math.min(40, +e.target.value || 1)))} />
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button
            disabled={providers.length === 0}
            onClick={() => {
              onStart({ queries, providers, per_provider: perProvider, max_analyze: maxAnalyze });
              setOpen(false);
            }}
          >
            Start discovery
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

"use client";
import { useState } from "react";
import { Telescope } from "lucide-react";
import type { JsonObject } from "@/lib/types";
import { SearchScope, useSearchScope } from "@/components/literature/search-scope";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";

/** Configure and start the discovery workflow (search → screen → analyse abstracts → gap hypotheses). */
export function DiscoveryDialog({ onStart, disabled, loading }: { onStart: (params: JsonObject) => void; disabled?: boolean; loading?: boolean }) {
  const [open, setOpen] = useState(false);
  const [terms, setTerms] = useState("");
  const queries = terms.split("\n").map((v) => v.trim()).filter(Boolean);
  const invalidQueries = queries.length > 8 || queries.some((q) => q.length < 3 || q.length > 300);
  const scope = useSearchScope();
  const [perProvider, setPerProvider] = useState(6);
  const [maxAnalyze, setMaxAnalyze] = useState(12);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button disabled={disabled} loading={loading}><Telescope /> Run discovery</Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] max-w-lg overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Literature discovery</DialogTitle>
          <DialogDescription>
            Screen sources, analyse abstracts and propose gap hypotheses for you to validate.
            {scope.library ? " Leave blank to consider all included sources in range." : " Leave blank to generate queries from your topic."}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="discovery-queries">Search queries (optional, one per line)</Label>
            <Textarea id="discovery-queries" rows={2} value={terms} onChange={(e) => setTerms(e.target.value)} />
            {invalidQueries && <p role="alert">Use up to 8 queries of 3–300 characters each.</p>}
          </div>
          <SearchScope scope={scope} />
          <div className="grid grid-cols-2 gap-3">
            {!scope.library && <div className="grid gap-1.5">
              <Label htmlFor="per_provider">Results per provider</Label>
              <Input id="per_provider" type="number" min={1} max={25} value={perProvider} onChange={(e) => setPerProvider(Math.max(1, Math.min(25, +e.target.value || 1)))} />
            </div>}
            <div className="grid gap-1.5">
              <Label htmlFor="max_analyze">Papers to analyse</Label>
              <Input id="max_analyze" type="number" min={1} max={40} value={maxAnalyze} onChange={(e) => setMaxAnalyze(Math.max(1, Math.min(40, +e.target.value || 1)))} />
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button
            disabled={!!scope.error || invalidQueries || !Number.isInteger(maxAnalyze) || (!scope.library && !Number.isInteger(perProvider))}
            onClick={() => {
              onStart({ queries, ...scope.params, ...(!scope.library && { per_provider: perProvider }), max_analyze: maxAnalyze });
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

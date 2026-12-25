"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";
import { assessmentsApi, type AssessmentEngine, type AssessmentSnapshot, type ComparisonInput, type SnapshotInput } from "@/lib/api/assessments";
import { useProjects, useSections, useVersions } from "@/lib/api/projects";
import { researchApi } from "@/lib/api/research";
import { errorMessage } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { AssessmentReport, type DocumentLocation, type ReportTab } from "./assessment-report";

const selectClass = "h-10 w-full rounded-md border bg-background px-3 text-sm";
const defaultComparison: ComparisonInput = {
  document_ids: [], include_quotations: false, include_references: false, permission_confirmed: false,
};
const engineNames = { indicators: "AI Writing Indicators", quality: "Academic Quality", similarity: "Local similarity" };
const TAB_LABELS: { key: ReportTab; label: string }[] = [
  { key: "indicators", label: "AI Writing Indicators" }, { key: "quality", label: "Academic Quality" },
  { key: "similarity", label: "Local similarity" },
  { key: "citations", label: "Citation & Evidence" }, { key: "submission", label: "Submission Readiness" },
];

export function snapshotSlice(text: string, start: number, end: number) {
  // Backend locations count Unicode code points, not JavaScript UTF-16 code units.
  return Array.from(text).slice(start, end).join("");
}

export function AssessmentWorkspace({ projectId: scopedProject }: { projectId?: string }) {
  const search = useSearchParams();
  const qc = useQueryClient();
  const [projectId, setProjectId] = useState(scopedProject ?? "");
  const [mode, setMode] = useState(search.get("rewrite") ? "rewrite" : search.get("section") ? "section" : "paste");
  const [sectionId, setSectionId] = useState(search.get("section") ?? "");
  const [versionId, setVersionId] = useState("");
  const [documentId, setDocumentId] = useState("");
  const [text, setText] = useState("");
  const [title, setTitle] = useState("Document assessment");
  const [file, setFile] = useState<File | null>(null);
  const [snapshotId, setSnapshotId] = useState(search.get("snapshot") ?? "");
  const [excluded, setExcluded] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [engines, setEngines] = useState<AssessmentEngine[]>(["indicators", "quality"]);
  const [comparison, setComparison] = useState(defaultComparison);
  const [language, setLanguage] = useState("en");
  const [domain, setDomain] = useState("");
  const [requiredSections, setRequiredSections] = useState("");
  const [maxWords, setMaxWords] = useState("");
  const [rubric, setRubric] = useState("");
  const [tab, setTab] = useState<ReportTab>("indicators");
  const [busy, setBusy] = useState(false);
  const [location, setLocation] = useState<DocumentLocation | null>(null);
  const linkedJob = search.get("snapshot") === snapshotId ? search.get("job") ?? "" : "";
  const [selectedJob, setSelectedJob] = useState(linkedJob);
  const [historyOffset, setHistoryOffset] = useState(0);
  const [deleting, setDeleting] = useState(false);
  const requestKey = useRef<string | null>(null);
  const metadata = useQuery({ queryKey: ["assessment-metadata"], queryFn: assessmentsApi.metadata });
  const projects = useProjects();
  const sections = useSections(projectId || undefined);
  const versions = useVersions(sectionId || undefined);
  const history = useQuery({ queryKey: ["assessment-history", projectId, historyOffset],
    queryFn: () => assessmentsApi.history(projectId || undefined, historyOffset) });
  const snapshotQuery = useQuery({ queryKey: ["assessment-snapshot", snapshotId],
    queryFn: () => assessmentsApi.snapshot(snapshotId), enabled: !!snapshotId });
  const jobs = useQuery({ queryKey: ["assessment-jobs", snapshotId],
    queryFn: () => assessmentsApi.jobs(snapshotId), enabled: !!snapshotId,
    refetchInterval: q => q.state.data?.some(j => ["queued", "running"].includes(j.status)) ? 2000 : false });
  const snapshot = snapshotQuery.data;
  const corpusProject = snapshot?.project_id ?? projectId;
  const documents = useQuery({ queryKey: ["assessment-documents", corpusProject],
    queryFn: () => researchApi.documents(corpusProject), enabled: !!corpusProject,
    refetchInterval: q => q.state.data?.some(d => ["pending", "processing"].includes(d.status)) ? 3000 : false });
  const projectSnapshot = !!snapshot?.project_id;
  const availableEngines: AssessmentEngine[] = projectSnapshot ? ["indicators", "quality", "similarity"] : ["indicators", "quality"];
  const comparing = projectSnapshot && engines.includes("similarity");
  const sources = useQuery({ queryKey: ["comparison-sources", corpusProject],
    queryFn: () => researchApi.sources(corpusProject, true), enabled: comparing });
  const files = documents.data?.filter(d => d.purpose === "evidence" && d.status === "ready" &&
    !d.is_style_reference && d.id !== snapshot?.source.document_id && sources.data?.some(s => s.id === d.source_id)) ?? [];
  const staleSelection = comparison.document_ids.some(id => !files.some(f => f.id === id));
  const engine = tab === "citations" || tab === "submission" ? "quality" : tab;
  const engineJobs = jobs.data?.filter(j => j.engine === engine) ?? [];
  const job = selectedJob ? engineJobs.find(j => j.id === selectedJob) : engineJobs[0];

  useEffect(() => {
    setExcluded([]);
    setComparison(defaultComparison);
    setEngines(["indicators", "quality"]);
    setTab("indicators");
    setConfirmed(false);
    setLocation(null);
    setSelectedJob(linkedJob);
    setDeleting(false);
    requestKey.current = null;
  }, [snapshotId, linkedJob]);

  const selectCapturedSnapshot = (snap: AssessmentSnapshot) => {
    qc.setQueryData(["assessment-snapshot", snap.id], snap);
    setSnapshotId(snap.id);
    qc.invalidateQueries({ queryKey: ["assessment-history"] });
  };
  const preview = async () => {
    setBusy(true);
    try {
      if (mode === "upload") {
        if (!file) throw new Error("Choose a PDF, DOCX or TXT file.");
        selectCapturedSnapshot(await assessmentsApi.upload(file, projectId || undefined));
      } else {
        const input: SnapshotInput = { project_id: projectId || undefined, title };
        if (mode === "paste") input.text = text;
        else if (mode === "section") {
          if (!sectionId) throw new Error("Select a section.");
          input.section_id = sectionId;
          input.version_id = versionId || undefined;
        } else if (mode === "document") {
          if (!documentId) throw new Error("Select an uploaded source.");
          input.document_id = documentId;
        } else if (mode === "rewrite") {
          input.rewrite_id = search.get("rewrite") ?? undefined;
          if (!input.rewrite_id) throw new Error("Open Assess output from Rewrite My Paper.");
        } else if (!projectId) throw new Error("Select a project.");
        selectCapturedSnapshot(await assessmentsApi.capture(input));
      }
    } catch (e) { toast.error(errorMessage(e)); }
    finally { setBusy(false); }
  };
  const submit = async () => {
    if (!snapshot || !confirmed) return;
    setBusy(true);
    try {
      requestKey.current ??= crypto.randomUUID();
      await assessmentsApi.submit(snapshot.id, {
        run_key: requestKey.current,
        engines, extraction_confirmed: true, excluded_segments: excluded, language,
        comparison: comparing ? comparison : undefined,
        domain: domain || "unspecified", document_type: snapshot.source.kind === "section" ? "section" : "academic paper",
        required_sections: requiredSections.split(",").map(s => s.trim()).filter(Boolean),
        max_words: maxWords ? Number(maxWords) : undefined, rubric_version: rubric || undefined,
      });
      await jobs.refetch();
      requestKey.current = null;
      setSelectedJob("");
      if (comparing) setTab("similarity");
      else if (engines.length === 1) setTab(engines[0]);
      toast.success("Assessment requests saved. Each engine reports its own status.");
    } catch (e) { toast.error(errorMessage(e)); }
    finally { setBusy(false); }
  };
  const locate = (loc: DocumentLocation) => {
    setLocation(loc);
    const seg = snapshot?.segments.find(s => s.start <= loc.start && s.end >= loc.start);
    if (seg) document.getElementById(`assessment-${seg.id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
  };
  const remove = async () => {
    if (!snapshot) return;
    setBusy(true);
    try {
      await assessmentsApi.remove(snapshot.id);
      qc.removeQueries({ queryKey: ["assessment-snapshot", snapshot.id] });
      setSnapshotId("");
      qc.invalidateQueries({ queryKey: ["assessment-history"] });
    } catch (e) { toast.error(errorMessage(e)); }
    finally { setBusy(false); }
  };
  const selectSnapshot = (id: string) => setSnapshotId(id);
  const error = metadata.error ?? history.error ?? snapshotQuery.error ?? jobs.error ?? documents.error ?? sections.error;

  return <PageContainer className="max-w-none">
    <PageHeader title="Assess Document" description="Independent reports. No automatic rewriting, authorship or plagiarism verdicts." />
    {error && <p role="alert" className="mb-4 text-sm text-destructive">{errorMessage(error)}</p>}
    <div className="grid items-start gap-5 xl:grid-cols-[250px_minmax(0,1fr)]">
      <aside className="space-y-4" aria-label="Assessment input and history">
        {!scopedProject && <label className="block text-sm">Project scope
          <select className={selectClass} value={projectId} onChange={e => {
            setProjectId(e.target.value); setSectionId(""); setDocumentId(""); setHistoryOffset(0); setSnapshotId("");
          }}>
            <option value="">Standalone (private)</option>
            {projects.data?.map(p => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select>
        </label>}
        <Card><CardHeader><CardTitle className="text-base">Assessment History</CardTitle></CardHeader>
          <CardContent className="space-y-2">
            <Button variant="outline" className="w-full" onClick={() => setSnapshotId("")}>New assessment input</Button>
            {history.isLoading && <p role="status" className="text-sm">Loading history...</p>}
            {history.data?.length === 0 && <p className="text-sm text-muted-foreground">No assessment inputs yet.</p>}
            {history.data?.map(s => <button key={s.id} onClick={() => selectSnapshot(s.id)}
              className={cn("w-full rounded border p-2 text-left text-xs hover:bg-muted focus-visible:ring-2",
                snapshotId === s.id && "border-primary bg-primary/5")}>
              <strong className="block truncate">{s.title}</strong>
              <span>{s.source.kind}{s.source.version !== undefined ? ` v${s.source.version}` : ""} · {new Date(s.created_at).toLocaleDateString()}</span>
              <span className="block font-mono text-muted-foreground">{s.content_hash.slice(0, 12)}</span>
            </button>)}
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" disabled={historyOffset === 0}
                onClick={() => setHistoryOffset(Math.max(0, historyOffset - 30))}>Previous</Button>
              <Button size="sm" variant="ghost" disabled={(history.data?.length ?? 0) < 30}
                onClick={() => setHistoryOffset(historyOffset + 30)}>Next</Button>
            </div>
          </CardContent>
        </Card>
        <p className="text-xs text-muted-foreground">{metadata.data?.privacy}</p>
        {projectId && <Button asChild variant="outline" className="w-full">
          <Link href={`/projects/${projectId}/references`}>Reference Manager</Link>
        </Button>}
      </aside>
      <main className="min-w-0 space-y-4">
        {!snapshotId && <Card><CardHeader><CardTitle>1. Choose text to assess</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm">Input
                <select className={selectClass} value={mode} onChange={e => setMode(e.target.value)}>
                  <option value="paste">Paste text</option><option value="upload">Upload PDF / DOCX / TXT</option>
                  {projectId && <><option value="manuscript">Saved project manuscript</option>
                    <option value="section">Saved section version</option><option value="document">Uploaded project source</option></>}
                  {search.get("rewrite") && <option value="rewrite">Rewritten paper</option>}
                </select>
              </label>
              <label className="text-sm">Assessment title<Input value={title} onChange={e => setTitle(e.target.value)} maxLength={500} /></label>
            </div>
            {mode === "paste" && <label className="block text-sm">Document text
              <Textarea value={text} onChange={e => setText(e.target.value)} rows={10} maxLength={200000} />
            </label>}
            {mode === "upload" && <label className="block text-sm">Paper file
              <Input type="file" accept=".pdf,.docx,.txt,.md" onChange={e => setFile(e.target.files?.[0] ?? null)} />
              <span className="text-xs text-muted-foreground">Text-based PDFs only; scanned PDFs require OCR. Review extraction before running.</span>
            </label>}
            {mode === "section" && <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm">Section<select className={selectClass} value={sectionId}
                onChange={e => { setSectionId(e.target.value); setVersionId(""); }}>
                <option value="">Choose section</option>{sections.data?.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}
              </select></label>
              <label className="text-sm">Saved version<select className={selectClass} value={versionId} onChange={e => setVersionId(e.target.value)}>
                <option value="">Latest saved content</option>{versions.data?.map(v =>
                  <option key={v.id} value={v.id}>v{v.version} · {new Date(v.created_at).toLocaleString()}</option>)}
              </select></label>
            </div>}
            {mode === "document" && <label className="block text-sm">Uploaded source<select className={selectClass}
              value={documentId} onChange={e => setDocumentId(e.target.value)}>
              <option value="">Choose document</option>{documents.data?.map(d => <option key={d.id} value={d.id}>{d.filename}</option>)}
            </select></label>}
            <p className="text-xs text-muted-foreground">Up to {metadata.data?.max_words ?? 15000} words,
              200,000 characters and 5,000 segments. Only the confirmed snapshot is assessed.
              Analysis is local and does not train models on your text.</p>
            <Button loading={busy} onClick={preview}>Preview assessment input</Button>
          </CardContent>
        </Card>}
        {snapshotQuery.isLoading && snapshotId && <p role="status">Loading saved input...</p>}
        {snapshot && <>
          <Card><CardHeader><CardTitle className="text-lg">{snapshot.title}</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <p className="break-all font-mono text-xs text-muted-foreground">SHA-256 {snapshot.content_hash}</p>
              <p className="text-xs">Immutable snapshot · {snapshot.source.kind}
                {snapshot.source.version !== undefined && ` · saved version ${snapshot.source.version}`}.
                New edits require a new input snapshot; previous reports remain unchanged.</p>
              {snapshot.warnings.map(w => <p key={w} className="text-xs text-muted-foreground">{w}</p>)}
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <label className="text-xs">Language<select className={selectClass} value={language} onChange={e => setLanguage(e.target.value)}>
                  <option value="en">English (experimental)</option><option value="und">Non-English / unknown (not validated)</option>
                </select></label>
                <label className="text-xs">Academic domain<Input value={domain} maxLength={200} onChange={e => setDomain(e.target.value)} placeholder="Unspecified" /></label>
                <label className="text-xs">Required headings (optional)<Input value={requiredSections} onChange={e => setRequiredSections(e.target.value)} placeholder="Abstract, Methods, Results" /></label>
                <label className="text-xs">Venue word limit (optional)<Input type="number" min={1} max={100000} value={maxWords} onChange={e => setMaxWords(e.target.value)} /></label>
              </div>
              <label className="block max-w-sm text-xs">Quality rubric<select className={selectClass} value={rubric} onChange={e => setRubric(e.target.value)}>
                <option value="">Default documented rubric</option>
                {metadata.data?.rubrics.map(r => <option key={r.version} value={r.version}>{r.version}</option>)}
              </select></label>
              <div className="flex flex-wrap gap-4">
                {availableEngines.map(e => <label key={e} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={engines.includes(e)}
                    onChange={ev => setEngines(ev.target.checked ? [...engines, e] : engines.filter(x => x !== e))} />
                  {engineNames[e]}
                </label>)}
              </div>
              {comparing && <fieldset className="space-y-2 rounded border p-3 text-sm">
                <legend>Local comparison · select up to 10 full texts</legend>
                <p>Only selected, included evidence files are checked. No web search. Matches require eight consecutive words.</p>
                {staleSelection && !sources.isLoading && <p role="alert">A selected file is unavailable.{" "}
                  <Button size="sm" variant="outline" onClick={() => {
                    setComparison(defaultComparison); setConfirmed(false);
                  }}>Reset comparison</Button></p>}
                <Button size="sm" variant="outline" onClick={() => {
                  void documents.refetch(); void sources.refetch();
                }}>Refresh evidence</Button>
                {sources.error ? <p role="alert">{errorMessage(sources.error)}</p> :
                  sources.isLoading || documents.isLoading ? <p>Loading evidence…</p> :
                  !files.length && <p>Add evidence under Literature → Uploads and include it in the library.</p>}
                {files.map(d => {
                  const checked = comparison.document_ids.includes(d.id);
                  return <label key={d.id} className="block break-all">
                    <input type="checkbox" checked={checked} disabled={!checked && comparison.document_ids.length >= 10}
                      onChange={() => {
                        setComparison({ ...comparison, permission_confirmed: false, document_ids: checked
                          ? comparison.document_ids.filter(id => id !== d.id) : [...comparison.document_ids, d.id] });
                        setConfirmed(false);
                      }} /> {d.filename}
                  </label>;
                })}
                {(["include_quotations", "include_references"] as const).map(key => <label key={key} className="block">
                  <input type="checkbox" checked={comparison[key]} onChange={e => {
                    setComparison({ ...comparison, [key]: e.target.checked }); setConfirmed(false);
                  }} /> Include {key === "include_quotations" ? "quotation" : "bibliography"} segments in similarity only
                </label>)}
                {comparison.document_ids.length ? <label className="block">
                  <input type="checkbox" checked={comparison.permission_confirmed}
                    onChange={e => setComparison({ ...comparison, permission_confirmed: e.target.checked })} />
                  {" "}I have permission to compare these files and retain matching excerpts in project reports.
                </label> : <p>No files selected. Local similarity will be reported as not assessed.</p>}
              </fieldset>}
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={confirmed}
                onChange={e => setConfirmed(e.target.checked)} />
                I reviewed the extracted text and exclusions. These reports do not prove authorship or scientific correctness.
              </label>
              <div className="flex flex-wrap gap-2">
                <Button onClick={submit} loading={busy} disabled={!confirmed || !engines.length ||
                  (comparing && (staleSelection || (comparison.document_ids.length > 0 && !comparison.permission_confirmed)))}>
                  {jobs.data?.length ? "Re-run selected assessments" : "Run selected assessments"}
                </Button>
                {snapshot.source.section_id && <Button asChild variant="outline">
                  <Link href={`/projects/${snapshot.project_id}/write?section=${snapshot.source.section_id}`}>Open current editor</Link>
                </Button>}
                <Button variant="ghost" onClick={() => setDeleting(!deleting)}>Delete assessment input</Button>
              </div>
              {deleting && <div role="alert" className="rounded border p-3 text-sm">
                Delete this input, all its reports and feedback? Your original document will not be deleted.
                <Button variant="destructive" size="sm" loading={busy} className="ml-2" onClick={remove}>Confirm deletion</Button>
              </div>}
            </CardContent>
          </Card>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <Card><CardHeader><CardTitle className="text-base">2. Source preview & exclusions</CardTitle></CardHeader>
              <CardContent>
                <p className="mb-3 text-xs text-muted-foreground">Locations are in the saved extraction. Selection highlights are navigation only, never authorship claims.</p>
                <div className="max-h-[75vh] space-y-2 overflow-y-auto" aria-label="Assessment source preview">
                  {snapshot.segments.map(s => {
                    const marked = location && location.start >= s.start && location.start < s.end;
                    const includedForComparison = comparing && ((s.kind === "quotation" && comparison.include_quotations) ||
                      (s.kind === "reference" && comparison.include_references));
                    const omitted = (s.kind !== "prose" && !includedForComparison) || excluded.includes(s.id);
                    return <article key={s.id} id={`assessment-${s.id}`}
                      className={cn("rounded border p-3", marked && "border-primary", omitted && "bg-muted/50 text-muted-foreground")}>
                      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                        <span>{s.id} · page/block {s.page} · {s.kind} · {s.word_count} words</span>
                        {includedForComparison && <span>Similarity only</span>}
                        {s.kind === "prose" || includedForComparison ? <label className="ml-auto flex items-center gap-1">
                          <input type="checkbox" checked={excluded.includes(s.id)} onChange={e => {
                            setExcluded(e.target.checked ? [...excluded, s.id] : excluded.filter(id => id !== s.id));
                            setConfirmed(false);
                          }} />Exclude</label> : <span className="ml-auto">Automatically excluded</span>}
                      </div>
                      <p className="whitespace-pre-wrap text-sm">
                        {marked ? <>{snapshotSlice(snapshot.text, s.start, location.start)}
                          <mark className="bg-primary/20 text-foreground">{snapshotSlice(snapshot.text, location.start, Math.min(location.end, s.end))}</mark>
                          {snapshotSlice(snapshot.text, Math.min(location.end, s.end), s.end)}</> :
                          snapshotSlice(snapshot.text, s.start, s.end)}
                      </p>
                    </article>;
                  })}
                </div>
              </CardContent>
            </Card>
            <Card><CardHeader><CardTitle className="text-base">3. Independent reports</CardTitle></CardHeader>
              <CardContent>
                <div className="mb-3 flex flex-wrap gap-3 text-xs" aria-live="polite">
                  {availableEngines.map(e => <span key={e}>
                    {e === "indicators" ? "Indicators" : e === "quality" ? "Quality" : "Similarity"}: {jobs.data?.find(j => j.engine === e)?.status ?? "not run"}
                  </span>)}
                </div>
                <Tabs value={tab} onValueChange={v => { setTab(v as ReportTab); setSelectedJob(""); }}>
                  <TabsList className="mb-4 flex h-auto flex-wrap justify-start">
                    {TAB_LABELS.filter(t => t.key !== "similarity" || snapshot.project_id).map(t =>
                      <TabsTrigger key={t.key} value={t.key}>{t.label}</TabsTrigger>)}
                  </TabsList>
                  {selectedJob && jobs.isSuccess && !job && <p role="alert">
                    The selected report is unavailable.{" "}
                    <Button variant="link" onClick={() => setSelectedJob("")}>Show latest report</Button>
                  </p>}
                  {engineJobs.length > 1 && <label className="mb-4 block text-xs">Report run
                    <select className={selectClass} value={job?.id ?? ""} onChange={e => setSelectedJob(e.target.value)}>
                      {engineJobs.map(j => <option key={j.id} value={j.id}>{new Date(j.created_at).toLocaleString()} · {j.status} · {j.engine_version}</option>)}
                    </select>
                  </label>}
                  {job && <details className="mb-3 text-xs"><summary className="cursor-pointer">Configuration for this report</summary>
                    <p>Language: {job.configuration.language} · Domain: {job.configuration.domain}</p>
                    <p>Excluded: {job.configuration.excluded_segments.join(", ") || "automatic exclusions only"}</p>
                    <p>Required sections: {job.configuration.required_sections.join(", ") || "not specified"}</p>
                    <p>Word limit: {job.configuration.max_words ?? "not specified"}</p>
                  </details>}
                  {TAB_LABELS.map(t => <TabsContent key={t.key} value={t.key}>
                    <AssessmentReport job={job} tab={t.key} onLocate={locate} onRefresh={() => { jobs.refetch(); }} />
                  </TabsContent>)}
                </Tabs>
              </CardContent>
            </Card>
          </div>
        </>}
      </main>
    </div>
  </PageContainer>;
}

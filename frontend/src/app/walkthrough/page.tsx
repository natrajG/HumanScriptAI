import Link from "next/link";
import type { Metadata } from "next";
import { ArrowRight, CheckCircle2, PlayCircle } from "lucide-react";
import { PageContainer, PageHeader } from "@/components/common/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Logo } from "@/components/common/logo";

export const metadata: Metadata = { title: "How it works" };

const PROJECT = [
  { title: "1. Start a paper or thesis", detail: "Choose New paper or thesis. For a dissertation, choose Full thesis / dissertation. Start blank or preview an existing draft under Overview > Import draft. An institution is optional." },
  { title: "2. Choose your evidence", detail: "Search Literature or upload sources you can use. Keep guidelines separate from evidence. For a thesis, review the outline proposal and apply only the changes you want." },
  { title: "3. Write and illustrate chapters", detail: "In Write, check proposed text before applying it. Insert citations and use Figures & tables for versioned visuals or a flow diagram. Save before review." },
  { title: "4. Check the saved text", detail: "Inspect citations and review coverage in Quality Review. For local similarity, open project Assessments, choose permitted evidence files and inspect matching passages. This is not a web search." },
  { title: "5. Share a revision", detail: "In Export, preview the saved manuscript. Choose Prepare a new package, inspect the checklist, confirm and freeze. Download the ZIP from Frozen packages and check the layout before sharing." },
];

const STEPS = [
  {
    title: "1. Open “Rewrite My Paper”",
    detail: "After signing in, click Rewrite My Paper in the sidebar (or on the dashboard).",
  },
  {
    title: "2. Upload your paper",
    detail: "Drop your PDF, TXT or MD file. Choose Full rewrite (recommended) or Light polish, then click Rewrite my paper.",
  },
  {
    title: "3. Watch every section being rewritten",
    detail: "Follow section progress, then check citations, numbers and the reference list against the original.",
  },
  {
    title: "4. Review side by side",
    detail: "Each section shows Original on the left and Rewritten on the right. Click Edit on any section to adjust the wording yourself.",
  },
  {
    title: "5. Download the rewritten paper",
    detail: "Click DOCX, PDF or TXT to download the complete rewritten paper, including title, authors and references.",
  },
];

export default function WalkthroughPage() {
  return (
    <PageContainer className="max-w-4xl">
      <Link href="/" aria-label="HumanScriptAI home" className="inline-flex"><Logo /></Link>
      <PageHeader
        title="How HumanScriptAI works"
        description="Choose a project for chapter-by-chapter writing or a separate rewrite for an existing paper."
        actions={<Button asChild variant="outline"><Link href="/demo"><PlayCircle className="mr-1.5 h-4 w-4" /> Watch the demo video</Link></Button>}
      />
      <div className="grid gap-6 md:grid-cols-2">
        {[PROJECT, STEPS].map(steps => <section key={steps[0].title} className="space-y-3">
          <h2 className="text-xl font-semibold">{steps === PROJECT ? "Develop a paper or thesis" : "Rewrite an existing paper"}</h2>
        {steps.map((s) => (
          <Card key={s.title}>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <CheckCircle2 className="h-4 w-4 text-primary" />
                {s.title}
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-0">
              <p className="text-sm text-muted-foreground">{s.detail}</p>
            </CardContent>
          </Card>
        ))}
        </section>)}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button asChild size="lg"><Link href="/projects/new">Start a paper or thesis</Link></Button>
        <Button asChild size="lg" variant="outline"><Link href="/rewrite">Rewrite my paper <ArrowRight className="ml-1 h-4 w-4" /></Link></Button>
        <Button asChild size="lg" variant="ghost"><Link href="/">Back to home</Link></Button>
      </div>
    </PageContainer>
  );
}

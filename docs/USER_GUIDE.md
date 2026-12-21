# HumanScriptAI: Services, Features and End-to-End User Guide

**Document date:** 13 December 2026  
**Audience:** Researchers, students, authors and project reviewers  
**Scope:** Currently implemented user-facing services, including the experimental assessment release

## 1. What does HumanScriptAI do?

HumanScriptAI helps you develop a new research manuscript, rewrite an existing paper, improve individual passages, and review writing and academic-quality issues before downloading your work.

It is an author-assistance tool, not a replacement for research, experiments, subject expertise or editorial judgment. You remain responsible for the paper's meaning, evidence, citations and final submission.

### How many features does it provide?

This guide groups the tool into **20 user-facing feature areas: 5 primary services and 15 supporting features**. This is a practical service inventory, not a count of individual buttons, API endpoints or models. Supporting features are shared across workflows; they are not 15 additional standalone applications.

| # | Feature area | What it provides | Where to use it |
|---|---|---|---|
| 1 | **Full-paper rewriting** | Rewrites an uploaded paper section by section, with full-rewrite or light-polish mode, side-by-side comparison and complete-paper downloads. | **Rewrite My Paper** |
| 2 | **Paragraph Humanizer / Academic Refiner** | Improves pasted text, uploaded text or editor passages for clarity, flow, concision, sentence variety, voice and terminology. | Project **Write > Humanizer** |
| 3 | **New research-paper development** | Guided project setup followed by research, planning, drafting, review and export. | **New Research Paper** |
| 4 | **AI Writing Indicators** | Experimental measurements of sentence variation, vocabulary diversity and repetition. Not an authorship verdict. | **Assess Document** |
| 5 | **Academic Quality Assessment** | Independent, versioned academic checklist reports across seven dimensions, with unsupported judgments marked **Not assessed**. | **Assess Document** |
| 6 | Project organization and progress | Keeps research projects organized and shows workflow progress, sections, sources, reviews and exports. | **Dashboard**, **My Research Projects**, project **Overview** |
| 7 | Scholarly search and discovery | Searches supported scholarly indexes and helps discover relevant literature. Results depend on provider availability and coverage. | Project **Literature > Search** and **Literature discovery** |
| 8 | Source uploads and literature library | Attaches source documents, extracts usable text and organizes included research material. An upload here is a source, not a request to rewrite the whole paper. | Project **Literature > Uploads / Library** |
| 9 | Literature matrix and gap hypotheses | Organizes analyzed literature and proposes possible research gaps for the author to accept, reject or investigate. | Project **Literature > Literature matrix / Gap hypotheses** |
| 10 | Research plan and outline | Helps organize the problem statement, objectives, questions and editable section outline. | Project **Overview**, **Outline & plan**, **Write** |
| 11 | Section writing assistant and editor | Generates draft proposals, regenerates, expands, summarizes, improves clarity and refines sections or selections. Includes rich-text editing and autosave. | Project **Write > Assistant** |
| 12 | Author voice and terminology preferences | Sets formality, technical depth and preferred terminology; supports consented style-reference documents for the project. | Project creation **Voice & AI**, project **Literature > Uploads** |
| 13 | Reference management | Adds references manually, imports by DOI, verifies metadata, handles duplicates and exports BibTeX. | Project **References** |
| 14 | Citation insertion and evidence mapping | Inserts project citations and displays mapped claims with available supporting passages for review. | **Write > Citations**, **References > Evidence map** |
| 15 | Project and section quality review | Provides section feedback and multi-agent manuscript review with criteria, issues and review history. | **Write > Quality / Technical**, project **Quality Review** |
| 16 | Rewrite quality checks | Reviews natural wording, fit with the author's voice and audience, clarity, flow, meaning and citations. | Completed sections in **Rewrite My Paper** |
| 17 | Author roles and comments | Maintains author information and role-based editing/comment permissions; supports section comments. | Project **Overview > Authors**, **Write > Comments** |
| 18 | Version history and restore | Lets authors inspect available saved section versions and restore an earlier version as a new version. Assessment snapshots separately preserve the exact text analyzed. | **Write > History**, **Assessments > Assessment History** |
| 19 | Exports and AI-use transparency | Produces manuscript files, shows export history and provides project AI-use information and suggested disclosure text. Assessment reports and rewrite files have their own download controls. | Project **Export**, **Rewrite My Paper**, **Assess Document** |
| 20 | Account, usage and service settings | Shows profile, privacy preferences, appearance, usage, pricing and configured model-provider information. Some controls are administrator-only or configuration-dependent. | **Settings** |

The public demo video and walkthrough are onboarding aids, not extra research services in this count.

## 2. Choose the correct starting point

| Your goal | Start here | What you receive |
|---|---|---|
| Rewrite my existing paper without treating it as a new research project | **Rewrite My Paper** | A rewritten manuscript |
| Improve one paragraph or a short passage | Open a project, then **Write > Humanizer** | A proposed revision beside the input |
| Develop a new paper from a topic and research material | **New Research Paper** | A project manuscript built through the research/writing workflow |
| Review a document without changing it | **Assess Document** | Independent assessment reports, not a rewritten paper |
| Check references or claim-to-source records | Project **References** | Metadata verification and available evidence mappings |
| Download a manuscript written in the project editor | Project **Export** | A file built from saved project sections |

**Important distinction:** uploading a paper to the Literature Library does not automatically rewrite it or place its entire contents into the final manuscript. Use **Rewrite My Paper** for that purpose.

## 3. Before starting

1. Open the application. The current local address is `http://localhost:8580`; use your deployment's address if hosted elsewhere. A localhost link works only on the machine hosting the application.
2. Register or sign in. Google sign-in is available only when the deployment has configured it.
3. Check **Settings** for your usage allowance and model-provider availability if generation is unavailable.
4. Keep an original copy of your document. Use readable, text-based PDFs rather than scanned image PDFs.
5. Use material you own or are authorized to process. Review your institution's AI-use and disclosure requirements.

You can watch the rewrite demonstration without signing in at `/demo`. The public written walkthrough is at `/walkthrough`.

## 4. Flow A: Rewrite an existing paper from upload to download

**Flow:** Upload -> choose rewrite mode -> process sections -> compare -> edit and review -> download.

Rewrite My Paper uses OpenAI for initial drafts and corrective rewrites, with Groq as the fallback. Groq reviews drafts and revisions, with OpenAI as the fallback if Groq is unavailable or returns an invalid review. A low rating triggers revision, not a switch of reviewers. This workflow requires paid-model access and remaining quota. It never uses Ollama.

1. Choose **Rewrite My Paper** from the sidebar.
2. Upload a **PDF, TXT or MD** file using the file picker or drop area. The current screen accepts text-based papers up to **15,000 words**.
3. Choose **Full rewrite** to re-express the prose, or **Light polish** for smaller wording and flow changes. Full rewrite checks for copied or nearly identical wording and retries once. If neither attempt produces a sufficiently different draft that passes preservation checks, the original passage stays in the download and the section is flagged for review. Wording overlap is not a measure of authorship.
4. Click **Rewrite my paper**. The tool extracts text, identifies sections and processes the paper in chunks. Full rewrite asks for direct questions, separate examples and concise table instructions. If a long list still obscures the question, the tool can use the retry to improve readability without discarding a usable first draft.
5. Follow the progress until rewriting completes. This is a whole-paper workflow, not merely an abstract generator.
6. Compare the original and rewritten content side by side, section by section. Check that the extracted title, author information, section boundaries and references are correct.
7. Inspect citations, numerical values, terminology and meaning. Preservation checks help, but they do not remove the need for author review. The reference list is intended to remain unchanged.
8. Review the section **Quality check** details when available. Sections flagged **Original retained** or **Partly rewritten** are excluded from the editorial average. Choose **Retry rewrite** for a new attempt before downloading. Natural wording, voice, meaning and citation integrity must each meet the pass mark, even if the average is high. Eligible sections that fail get one automatic revision attempt, which can use additional model tokens. The app keeps the revision only if it passes a new review without lowering those four scores. If reviewers are unavailable, check the wording yourself.
9. Make any necessary edits and save them. Editing a reviewed section makes its previous quality result stale; use **Re-check** when available to review the edited version.
10. When **Your rewritten paper is ready** appears, download **DOCX**, **PDF** or **TXT** directly from the rewrite page. **Original text** downloads the extracted original, not the rewritten output.
11. Choose **Check Humanization** beside the download buttons to see the natural wording score out of 100, weighted by draft word count. The panel shows which sections have current ratings and links to sentence highlights. This is an editorial rating, not a percentage of human authorship.
12. Optionally click **Assess output** to create an independent assessment of the completed rewrite. This does not rewrite the text again.

**PDF layout:** For detected grid tables, descriptive cells appear as separate sections for rewriting and editing. Headers, short labels and numeric cells stay in place. PDF and DOCX downloads rebuild the tables and include detected diagrams and complex merged tables as images. TXT uses tabs between cells and a placeholder for images. Check the download for borderless tables, equations and complex graphics; spacing and page breaks can change.

**Save your files promptly:** rewrite jobs currently use temporary storage with a seven-day expiry refreshed when the job is saved. They are not a permanent manuscript archive.

## 5. Flow B: Humanize a paragraph with side-by-side output

**Flow:** Open a section -> paste/upload/select text -> choose goals -> refine -> compare -> copy or accept.

1. Open an existing project, or create one if you do not yet have a writing workspace.
2. Open **Write** and select the section you want to work in.
3. Select the **Humanizer** tab in the writing-assistant panel.
4. Choose **Paste text** for a separate input box, or **Use editor text** for the selected passage or current section.
5. In paste mode, enter your paragraph or click **Upload file** for PDF/TXT/MD text extraction. Long uploads may load only the first **20,000 characters**, with a truncation notice. Use the full-paper rewrite workflow for longer documents.
6. Select one or more goals: **Clarity**, **Concision**, **Flow**, **Sentence variety**, **Author voice**, or **Terminology**. Add optional instructions.
7. Click **Humanize pasted text**, **Refine selection**, or **Refine section**, depending on the input mode.
8. Compare the input and **Human output**, review the proposed diff, warnings and before/after writing metrics.
9. Choose **Copy** to use the output elsewhere, **Accept** to apply it to the editor, or **Reject** to discard the proposal.
10. If you accept, check the editor content and wait for it to save. Accepted text can then be included in a project manuscript export.

**Before accepting:** confirm the current section and selection. Applying a revision may replace the selected passage or the whole current section; it is not necessarily an append operation. Copy the output instead if you do not want to change the manuscript.

**Final deliverable:** revised passage text. The label **Human output** describes the editing feature; it is not proof that a human authored the text or that a detector will classify it as human-written.

## 6. Flow C: Develop a new research paper end to end

**Flow:** Create -> discover literature -> plan and outline -> write -> review writing -> verify citations -> full QA -> export.

### Step 1: Create the project

Choose **New Research Paper** and complete the setup:

1. **Paper basics:** title, domain, topic/scope, target venue and paper type.
2. **Venue format:** target word count, citation style and template.
3. **Research goals:** objectives, research questions and keywords.
4. **Authors:** author information and available role choices.
5. **Voice & AI:** writing preferences and whether the project may use paid models, subject to account and deployment settings.
6. **Review:** check the details and create the project.

Optional source uploads are attached to the project. Optional pasted seed text prefills the introduction or first available section; it does **not** automatically populate every manuscript section.

### Step 2: Discover and organize literature

1. Run **Literature discovery** from the project overview, or use **Literature > Search**.
2. Search supported indexes such as Crossref, OpenAlex, Semantic Scholar, arXiv and PubMed.
3. Add relevant papers and upload authorized source documents under **Uploads**.
4. Review the **Library**, **Literature matrix** and **Gap hypotheses**.
5. Validate proposed gaps against the actual literature. Accepting a suggestion records your decision; it does not establish that the gap is novel.

**Result:** an organized evidence base for drafting.

### Step 3: Prepare the research plan and outline

1. Run **Outline & plan** from the overview.
2. Review the problem statement, objectives and research questions.
3. Open **Write** and adjust the section outline, order, guidance and word targets as needed.
4. Supply your actual methods, data, results and limitations. The tool cannot perform your experiments or invent missing evidence on your behalf.

**Result:** a section-by-section writing plan.

### Step 4: Write and improve the manuscript

1. Select a section and provide its brief, notes and relevant evidence.
2. Write directly in the editor, or use **Assistant > Generate** for a draft proposal.
3. Inspect the proposal and **Accept** or **Reject** it. Unaccepted proposals are not the saved manuscript.
4. Use **Regenerate**, **Expand**, **Summarize**, **Improve clarity**, or **Refine** as appropriate.
5. Use **Humanizer** for passage-level editing and **Citations** for project references.
6. Resolve placeholders for author input and check claims against your research.
7. Wait for the save indicator before navigating away. Mark sections **Drafted** or **Approved** as appropriate.
8. Repeat for every required section.

**Result:** saved manuscript sections, not just a project outline.

### Step 5: Review writing and technical issues

Use the section **Quality** and **Technical** tabs for feedback. Correct issues in the manuscript and review again where necessary.

When writing is ready, use **Continue to Quality Review** in the workspace or the project's **Quality Review** tab. The project navigation also lets you move to **References**, **Assessments** and **Export**; the workflow is not dependent on a single next button.

### Step 6: Verify references and inspect evidence

1. Open **References**.
2. Add missing entries manually, from DOI, or from library sources.
3. Run reference verification and resolve incorrect or duplicate metadata.
4. Open **Evidence map** and inspect available claim-to-passage mappings.
5. Check citation placement in the manuscript.

**Important:** a verified DOI or matching title proves neither that the full source was read nor that it supports a particular claim.

### Step 7: Run full project quality review

1. Open **Quality Review** and click **Run full review**.
2. Inspect writing quality, technical correctness, research completeness, citation accuracy, methodology quality, logical consistency and formatting compliance. Statistical details may also be present.
3. Review the listed criteria and issues, not just the overall score.
4. Return to **Write** to make corrections, then rerun review as needed. Prior reviews remain available in history.
5. Optionally open **Assessments** for the separate snapshot-based reports described in Flow D.

These reviews are assistance, not peer review, scientific certification or publication acceptance.

### Step 8: Export the actual manuscript

1. Ensure your revised sections are saved.
2. Open the project's **Export** tab.
3. Inspect **Live preview**, which is built from the saved manuscript.
4. Select a template, such as IEEE, ACM, Springer, Elsevier or APA.
5. Choose **Word (DOCX)**, **PDF**, **LaTeX**, **BibTeX**, or **Markdown**.
6. Wait for the export to become **Ready** in **Export history**.
7. Click **Download** on that export.
8. Review the **AI transparency report** and suggested disclosure, adjusting it to match your actual use and venue policy.
9. Open the downloaded file and verify its content, references, formatting and any warnings before submission.

**Final deliverable:** a manuscript file generated from saved project sections. **BibTeX contains references only.** An assessment report is not a manuscript, and uploading source files alone does not fill an otherwise empty manuscript.

## 7. Flow D: Assess a document without rewriting it

**Flow:** Choose input -> capture preview -> review exclusions -> select engine(s) -> run -> inspect reports -> download.

1. Open **Assess Document** in the sidebar or **Assessments** inside a project.
2. Choose an input: pasted text, an uploaded PDF/DOCX/TXT/MD, the project manuscript, a current section, an available saved section version, or an existing uploaded project source. A completed rewrite can be opened through **Assess output**.
3. Click **Preview assessment input**. The tool captures a fixed snapshot of the text and its source information.
4. Review the extracted text. Check automatic exclusions such as headings, references, quotations and non-prose blocks; manually exclude unsuitable remaining passages.
5. If extraction is wrong, correct the source or create a new pasted-text input. Reports operate on the captured text, not the appearance of the original PDF.
6. Select language and academic domain. Optionally provide required headings, a venue word limit and an available quality rubric.
7. Select **AI Writing Indicators**, **Academic Quality**, or both.
8. Confirm that you reviewed the extracted text and exclusions, then click **Run selected assessments**.
9. Follow each engine's separate status. Running both creates two independent jobs, not one combined score.
10. Inspect the reports, citation/evidence information and submission-readiness information. Select locatable findings to navigate to the relevant snapshot passage.
11. Download a completed engine's report as **PDF**, **DOCX** or **JSON**.
12. Use **Assessment History** and the **Report run** selector to revisit previous results. Rerunning preserves older reports.

### What the AI Writing Indicators report means

It measures sentence-length variation, lexical diversity, repeated phrases and repeated sentence openings. Document measurements require at least **200 eligible English words**; paragraph measurements require at least **80 words**.

The current result is **Indeterminate (experimental)**, not a calibrated AI-authorship probability. Short or unsupported-language inputs receive an explanation of non-assessability. Passage highlighting is navigation, not proof of AI authorship.

**Quick browser check:** Open **AI Writing Detector** (`/ai-detector`) and paste English prose (up to 10,000 words and 200,000 characters), or choose **Check writing patterns** on a completed rewrite to load its editable sections. The check runs in your browser without creating an assessment snapshot. Select a sentence for evidence, use **Edit** to revise and check again, or **Copy report** to share the flagged passages. The percentage counts sentences matching at least one rule, not the likelihood that AI wrote the text. Repeated openings or endings, shared four-word phrases, stock expressions, similar sentence lengths and long lists can occur naturally, particularly in technical documents.

### What the Academic Quality report checks

| Dimension | Current automated scope | Still requires author/expert review |
|---|---|---|
| Language/readability | Long sentences and listed redundant phrases | Comprehensive grammar, spelling and semantic clarity |
| Structure/coherence | Presence of user-specified headings | Argument quality and logical coherence |
| Research/evidence | Strong-claim warnings and available saved evidence context | Whether sources truly support claims and whether the research gap is valid |
| Methodology/reproducibility | Human-review checklist; no automated score | Suitability and correctness of methods |
| Citation integrity | Available structured citation/DOI consistency and prior verification status | Complete bibliography parsing, fresh verification and full-text claim support |
| Technical consistency | Known terminology spelling variants | Equations, algorithms, units and technical correctness |
| Submission readiness | A user-specified word limit | Complete venue formatting and acceptance requirements |

An overall academic checklist score appears only when at least **four dimensions** are assessable. **Not assessed** means insufficient supported checks, not a score of zero. The AI Writing Indicators result is never included in the academic score.

### Versions, changes and deletion

An assessment is a snapshot, not a live view of the editor. Editing the manuscript later does not change an old report. Create a **new assessment input** to evaluate the revised text; rerunning the old input evaluates the old text again.

Assessment deletion removes that input and its associated reports/feedback, not the original document. The workspace also supports finding feedback and eligible job retry/cancellation.

**Current defaults:** 15,000 words per assessment input and 40 assessment jobs per user per rolling 24 hours, configurable by the operator. Running both engines consumes two jobs. These local engines do not call a paid language model.

## 8. Understand the different review services

| Service | Changes text? | Purpose | Not a guarantee of |
|---|---|---|---|
| Humanizer / full-paper rewrite | Produces revised text; project revisions require acceptance | Improve wording and readability | Human authorship or detector results |
| Rewrite quality check | No | Compare original/revised sections and review writing quality | Approval by GPTZero, Turnitin or every configured model |
| Project Quality Review | No; authors apply corrections | Review a manuscript using project context and explicit criteria | Scientific validity or journal acceptance |
| AI Writing Indicators | No | Describe measurable writing patterns | A validated AI/human classification |
| Academic Quality Assessment | No | Run a separate documented checklist on a fixed input | Comprehensive academic or scientific evaluation |

## 9. Where are my downloadable files?

| Output you need | Download location | Formats |
|---|---|---|
| Rewritten full paper | **Rewrite My Paper > Your rewritten paper is ready** | DOCX, PDF, TXT |
| Extracted original rewrite input | **Rewrite My Paper > Original text** | TXT |
| Paragraph revision | **Humanizer > Copy**, or accept into the manuscript and export it | Clipboard text; project formats after acceptance |
| Project manuscript | **Export > Export history > Ready > Download** | DOCX, PDF, LaTeX bundle, Markdown |
| Reference list | **References > .bib** or **Export > BibTeX** | BibTeX |
| Independent assessment report | Completed report in **Assess Document / Assessments** | PDF, DOCX, JSON |

Keep the manuscript and assessment report as separate files. The report describes the paper; it does not contain a newly rewritten replacement paper.

## 10. Collaboration, history and account controls

Project owners and editors can edit; reviewers can comment but cannot edit through the writing workspace. Controls depend on your current role. Author information and roles are managed in the project, while **Comments** and **History** are available per section.

To restore text, open **History**, select an available saved version, inspect it and choose **Restore**. Restoring creates a new version. Not every autosave is necessarily a separately selectable history snapshot; inspect the versions actually listed.

If a concurrent-edit conflict pauses autosave, preserve your local text before reloading the latest version.

In **Settings**, review usage, model availability, profile, appearance and privacy preferences. Pricing, trial allowances, paid-provider use and checkout depend on the deployment's configuration; consult the current UI rather than assuming a fixed price or unlimited access. Local models avoid per-call provider fees but still require computing resources.

The assessment engines do not train models on submitted documents. Their offline research tooling is not a customer-facing trained detector.

## 11. Common questions and limitations

| Question or situation | Explanation or next action |
|---|---|
| "I uploaded a paper but the export is empty or incomplete." | Check whether it was added as a literature source. Project export uses saved editor sections; full-paper rewriting is a separate workflow. |
| "I finished writing. What comes next?" | Save, use **Continue to Quality Review**, check references, resolve issues, and open **Export**. |
| "I edited the paper but the report is unchanged." | Assessment snapshots are immutable. Capture a new input for the revised text. |
| "The quality check says stale or a reviewer is unavailable." | Re-check after saving, or inspect provider availability. Do not treat a failed reviewer as an approval. |
| "Why are headings or references excluded?" | Writing-pattern analysis is intended for prose. Inspect the exclusions before confirming the input. |
| "Can I upload a scanned PDF?" | OCR is not provided by these workflows. Supply text-based input or perform OCR separately and check the resulting text. |
| "Will every figure, formula and page layout survive?" | Text extraction and rewriting do not guarantee full document-layout reconstruction. Inspect and restore complex material manually as needed. |
| "Can I watch the demo without logging in?" | Yes, use `/demo`. It demonstrates the full-paper rewrite workflow, not every feature in this guide. |
| "Will the output pass GPTZero or Turnitin?" | No such guarantee is provided. The tool does not implement detector-evasion or a verified third-party detector integration. |
| "Does this prove my paper is plagiarism-free or ready for publication?" | No. It does not provide a comprehensive plagiarism/similarity database check, scientific certification or acceptance guarantee. Follow institutional and venue review requirements. |

Research gaps are hypotheses, model feedback can be wrong, and citation metadata is not the same as evidence support. Review all substantive claims and never substitute generated prose for actual data or experiments.

## 12. Recommended complete user journey

For an **existing paper**, use:

**Rewrite My Paper -> compare and edit -> inspect quality feedback -> Assess output if needed -> download the rewritten manuscript and separate reports -> final author review.**

For a **new paper**, use:

**New Research Paper -> Literature -> Outline & plan -> Write/Assistant/Humanizer -> References -> Quality Review -> optional Assessments -> Export -> final author review.**

For **review only**, use:

**Assess Document -> preview and confirm -> run one or both engines -> inspect limitations and findings -> download reports.**

## Related documentation

- [Project README](../README.md)
- [Assessment rubric, operations and limitations](ASSESSMENTS.md)
- [Assessment implementation report and remaining work](ai_assessment_implementation_report.md)

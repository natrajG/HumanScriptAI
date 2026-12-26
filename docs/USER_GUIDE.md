# HumanScriptAI: Services, Features and End-to-End User Guide

**Document date:** 25 December 2026

**Audience:** Researchers, students, authors and project reviewers  
**Scope:** Currently implemented user-facing services, including the experimental assessment release

## 1. What does HumanScriptAI do?

HumanScriptAI helps you develop a new research manuscript, rewrite an existing paper, improve individual passages, and review writing and academic-quality issues before downloading your work.

It is an author-assistance tool, not a replacement for research, experiments, subject expertise or editorial judgment. You remain responsible for the paper's meaning, evidence, citations and final submission.

### How many features does it provide?

This guide groups the tool into **23 feature areas** across four workflows. Several features share the same project, sources and saved manuscript.

| # | Feature area | What it provides | Where to use it |
|---|---|---|---|
| 1 | **Full-paper rewriting** | Rewrites an uploaded paper section by section, with full-rewrite or light-polish mode, side-by-side comparison and complete-paper downloads. | **Rewrite My Paper** |
| 2 | **Paragraph Humanizer / Academic Refiner** | Improves pasted text, uploaded text or editor passages for clarity, flow, concision, sentence variety, voice and terminology. | Project **Write > Humanizer** |
| 3 | **Paper and thesis development** | Guided project setup followed by research, planning, drafting, review and export. | **New paper or thesis** |
| 4 | **AI Writing Indicators** | Experimental measurements of sentence variation, vocabulary diversity and repetition. Not an authorship verdict. | **Assess Document** |
| 5 | **Academic Quality Assessment** | Independent, versioned academic checklist reports across seven dimensions, with unsupported judgments marked **Not assessed**. | **Assess Document** |
| 6 | Project organization and progress | Keeps research projects organized and shows workflow progress, sections, sources, reviews and exports. | **Dashboard**, **My Research Projects**, project **Overview** |
| 7 | Scholarly search and discovery | Searches supported scholarly indexes and helps discover relevant literature. Results depend on provider availability and coverage. | Project **Literature > Search** and **Literature discovery** |
| 8 | Project uploads and literature library | Separates research evidence from notes, guidelines, drafts and consented style samples. Uploads do not start a rewrite. | Project **Literature > Uploads / Library** |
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
| 21 | Figures, tables and flow diagrams | Save approved versions, place them in chapters and insert cross-references. | **Write > Figures & tables** |
| 22 | Local similarity | Inspect exact wording shared with up to ten selected evidence files, not the web. | Project **Assessments** |
| 23 | Submission handoff | Preview a saved revision and freeze a ZIP with a manuscript, bibliography, checklist and selected supplements. | **Export > Revision and submission handoff** |

The public demo video and walkthrough are onboarding aids, not extra research services in this count.

## 2. Choose the correct starting point

| Your goal | Start here | What you receive |
|---|---|---|
| Rewrite my existing paper without treating it as a new research project | **Rewrite My Paper** | A rewritten manuscript |
| Improve one paragraph or a short passage | Open a project, then **Write > Humanizer** | A proposed revision beside the input |
| Develop a paper or thesis from a topic and research material | **New paper or thesis** | A project manuscript built through the research/writing workflow |
| Review a document without changing it | **Assess Document** | Independent assessment reports, not a rewritten paper |
| Check references or claim-to-source records | Project **References** | Metadata verification and available evidence mappings |
| Download a manuscript written in the project editor | Project **Export** | A file built from saved project sections |
| Continue an existing thesis without rewriting it | Thesis **Overview > Import draft** | Editable sections after you review and confirm the import |
| Share a specific revision with collaborators | **Export > Prepare a new package** | A frozen ZIP that later edits do not change |

**Important distinction:** uploading a paper to the Literature Library does not automatically rewrite it or place its entire contents into the final manuscript. Use **Rewrite My Paper** for that purpose.

## 3. Before starting

1. Open the application. The current local address is `http://localhost:8580`; use your deployment's address if hosted elsewhere. A localhost link works only on the machine hosting the application.
2. Register or sign in. Google sign-in is available only when the deployment has configured it.
3. Check **Settings** for your usage allowance and model-provider availability if generation is unavailable.
4. Keep an original copy of your document. Use readable, text-based PDFs rather than scanned image PDFs.
5. Use material you own or are authorized to process. Review your institution's AI-use and disclosure requirements.

Watch the narrated thesis and rewrite demo at `/demo` without signing in. It uses fictional material and simulated provider responses. See `/walkthrough` for the written steps.

## 4. Flow A: Rewrite an existing paper from upload to download

**Flow:** Upload -> choose rewrite mode -> process sections -> compare -> edit and review -> download.

Rewrite My Paper uses OpenAI for initial drafts and corrective rewrites, with Groq as the fallback. Groq reviews drafts and revisions, with OpenAI as the fallback if Groq is unavailable or returns an invalid review. A low rating triggers revision, not a switch of reviewers. This workflow requires paid-model access and remaining quota. It never uses Ollama.

1. Choose **Rewrite My Paper** from the sidebar.
2. Paste text or upload one **PDF, DOCX, TXT or MD** document up to **15,000 words**. Clear the text or remove the file to switch. Use only documents authorized for the configured providers. Choose automatic profile inference or one of ten writing profiles. Language controls preserve the source language or specify English spelling (general, US or UK); this is not translation. Language analysis is primarily English.
   Choose a **Writing style**: **Normal** (default) for plain language, **Clear & Structured** for organized explanations, or **Academic** for precise research writing. The style applies to drafts, retries and reviews. It does not change how extensively the tool edits your work.
   In Normal full rewrites, sample answers and first-person yes/no replies that need stylistic revision use the higher-cost writing model for the existing retry. It edits the draft against the original, separating commitments and keeping conditions with the actions they govern. If the retry is unavailable or fails preservation checks, the first usable draft remains.
   A flagged answer can need improvement even if the model approved it. Open **Quality check** to see the separate **Writing style** issue. The same check applies to the automatic correction.
   Academic mode also checks for changed alphanumeric identifiers (such as `316L`) and newly introduced claims such as “a novel method.” In Academic full rewrites, a failed preservation check uses the higher-cost writing model for the retry, with the original qualifiers, numbers or headings highlighted.
3. Choose **Standard editing** (the web default) for clarity and flow, **Light editing** for local corrections, or **Deep editorial revision** (full rewrite) for restructuring. Full rewrite retries copied or nearly identical wording once. If neither attempt passes the checks, the original passage stays in the download and is flagged for review. Wording overlap is not a measure of authorship.
4. Click **Rewrite my paper**. The tool extracts text, identifies sections and processes the paper in chunks. Full rewrite asks for direct questions, separate examples and concise table instructions. If a long list still obscures the question, the tool can use the retry to improve readability without discarding a usable first draft.
5. Follow the progress until rewriting completes. Full rewrite uses surrounding source sections for context. After drafting, the reviewer checks each section against its source and surrounding draft for inconsistent terminology, unnecessary repetition and abrupt transitions. Long documents use nearby excerpts; references are excluded. This context uses additional model tokens.
6. Compare the original and rewritten content side by side. **Highlight new wording** estimates insertions in the draft; moved text can also be marked. Check title, author information, section boundaries and references. **Copy draft** uses the full TXT export, including table cells and image placeholders.
7. Inspect citations, numerical values, terminology and meaning. Preservation checks help, but they do not remove the need for author review. The reference list is intended to remain unchanged.
8. Review the section **Quality check** details when available. Sections flagged **Original retained** or **Partly rewritten** are excluded from the editorial average. Choose **Retry rewrite** for a new attempt before downloading. Natural wording, voice, meaning and citation integrity must each meet the pass mark, even if the average is high. Eligible sections that fail get one automatic revision attempt, which can use additional model tokens. The app keeps the revision only if it passes a new review without lowering those four scores. If reviewers are unavailable, check the wording yourself.
9. Make any necessary edits and save them. Editing a reviewed section makes its previous quality result stale; use **Re-check** when available to review the edited version.
10. When **Your rewritten paper is ready** appears, download **DOCX**, **PDF** or **TXT** directly from the rewrite page. **Original text** downloads the extracted original, not the rewritten output.
11. Choose **Check Humanization** beside the download buttons to see the natural wording score out of 100, weighted by draft word count. The panel shows which sections have current ratings and links to sentence highlights. This is an editorial rating, not a percentage of human authorship.
12. Optionally click **Assess output** to create an independent assessment of the completed rewrite. This does not rewrite the text again.

**PDF layout:** On pages with two clear text columns, the tool reads the title first, then the left column followed by the right. This preserves reading order, not the original page design. Detected numbered display equations and numeric tables with only horizontal rules are preserved as images in two-column papers. A captioned chart may move past the sentence it interrupts. Check inline math, uneven columns and full-width illustrations.

**Word layout:** Standard headings, simple tables, paragraph text, built-in list styles and embedded PNG/JPEG pictures are re-created, not copied as original Word formatting. Use PDF for complex or merged tables, embedded Word equations, unsupported drawings or custom numbering. Resolve tracked changes first. Check the order of inline images, list markers and links.

**Wording changes:** The comparison excludes protected sections such as references. Unchanged ignores spacing. For longer passages (at least 29 adjacent word pairs), limited changes means at least 90% of the pairs match, ignoring case, punctuation, numbers and recognized citations. This measures wording overlap, not authorship, accuracy or an external detector score.

**Editorial assessment:** Open the section details for local evidence, terminology, repetition and readability checks plus independent reviewer ratings when available. A fallback to the writer can still provide legacy feedback but is not an independent rating. Unavailable does not mean passed. Review short, retained and manually changed passages yourself. Very long edited sections without aligned source chunks cannot receive full model review. Progress is measured in drafted parts and reviews; finishing drafting is not the same as completing validation.

For detected grid tables, descriptive cells appear as separate sections for rewriting and editing. Headers, short labels and numeric cells stay in place. Full rewrite retries wordy instructions in plainer language. Sample answers and following warnings such as **Important:** are reviewed separately, so a failed warning rewrite does not discard the answer. PDF and DOCX downloads rebuild the tables and include detected diagrams and complex merged tables as images. TXT uses tabs between cells and a placeholder for images. Check the download for borderless tables, equations and complex graphics; spacing and page breaks can change.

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

## 6. Flow C: Develop a research paper or thesis

**Flow:** Create -> discover literature -> plan and outline -> write -> review writing -> verify citations -> full QA -> export.

### Step 1: Create the project

Choose **New paper or thesis** and complete the setup:

1. **Project basics:** document type, title, domain, topic/scope and optional venue or thesis approach.
2. **Format:** target word count, citation style and layout.
3. **Research goals:** objectives, research questions and keywords.
4. **Authors:** author information and available role choices.
5. **Voice & AI:** writing preferences and whether the project may use paid models, subject to account and deployment settings.
6. **Review:** check the details and create the project.

Optional source uploads are attached to the project. Optional pasted seed text prefills the introduction or first available section; it does **not** automatically populate every manuscript section.

**Continuing an existing manuscript:** Open **Overview > Import draft**. Upload DOCX, TXT or Markdown, save pasted text, or select a manuscript already saved under **Literature > Uploads**. Once processing finishes, choose **Preview draft**. Review the detected headings, citation markers, figure lines and warnings. Edit titles and text, add or merge sections and set thesis heading levels before selecting **Import as new sections**. For pasted text, use `#` and `##` for chapter and subsection headings. Paper sections stay flat.

The import adds sections once per saved draft, leaving starter headings and existing chapters in place. Reorder or remove unused headings in **Write**. Select the saved draft again to **Download original**. This is a text import, not a formatting conversion: verify and link citations, reconcile any imported bibliography, restore figures and check tables, equations, notes and tracked changes against the original. Detection is approximate. PDF import is unavailable; paste its text instead.

Choose **Full thesis / dissertation** for a 500–100,000-word project with an editable starter outline. Papers and **Thesis chapter** projects retain a 30,000-word maximum. Choose carefully: switching between a paper and full thesis requires a new project. No institution or guidelines are required. Use **Overview > Edit plan** to update the approach, language, target, citation style and optional title-page details. Only upload research evidence to the source library.

The target covers the document, not one AI call. Draft in sections and review each chapter. The quick checklist uses excerpts; section-by-section review shows coverage. Independent assessments have separate limits. Export a thesis draft as DOCX, PDF or a LaTeX bundle. Markdown is a text preview/interchange format and BibTeX contains references only.

### Step 2: Discover and organize literature

1. Run **Literature discovery** from the project overview, or use **Literature > Search**.
2. Choose Crossref, OpenAlex, Semantic Scholar, arXiv or PubMed, or select **Included project sources only**. Library searches match a phrase in a title, abstract or DOI. Discovery accepts up to eight queries, one per line, and matches any of them. With no queries, library discovery considers all included sources in range; external discovery generates queries from the project.
3. Under **Literature > Uploads**, choose **Upload as** before selecting files. Only **Research evidence** creates included sources and searchable passages. **Author notes** and **Formatting guidelines** are optional planning inputs. **Manuscript draft** stores a copy without importing or rewriting it. **Style reference** requires explicit consent and is used only for the project voice profile.
4. In **Literature matrix**, compare studies and inspect the background, themes, reported disagreements and limitations. Expand source titles to see the abstract or uploaded excerpt used for analysis. Follow the source links and check full texts before relying on claims. A link identifies the source; it does not verify the interpretation.
5. Under **Gap hypotheses**, inspect each theme and accept or reject individual hypotheses. Acceptance is not proof of novelty and does not change your research questions. Reruns carry decisions forward only for matching hypotheses with the same supporting sources. Other decisions remain under **Earlier decisions**.
6. In **Overview > Edit plan**, review candidate questions from accepted gaps. Edit the wording, select **Add question to plan**, then **Save**. Removing the staged question or cancelling does not adopt it. If supporting sources become unavailable, restore them or rerun discovery. Previously saved questions remain yours to edit or remove.

**Dates and coverage:** Use either or both inclusive year bounds. **Last 10 years** fills in the current calendar year and the nine preceding years. Undated records returned by a search are shown separately when filtering; indexes can omit records before returning results. For arXiv the year is the preprint submission year. Without date filters, undated sources remain eligible.

**Latest discovery** shows the queries, provider failures, counts and sources used in synthesis. Library-only mode skips scholarly indexes, not AI analysis. The library retains earlier sources. Only eligible matches enter the run, and synthesis uses up to 20 analysed sources. If none are usable, any existing matrix and gaps remain from the previous synthesis. Limited coverage or an empty search does not establish novelty.

**Using research found in another assistant:** HumanScriptAI does not connect to Consensus or share your project through MCP. Search for a suggested paper by title or DOI in **Literature > Search**, verify the record against the original paper and add it to your library. An assistant's summary is not the source.

#### Work with selected sources

**Research graph:** Choose a focus paper in **Literature > Research graph**. The numbered nodes show the focus and up to nine similar included papers. Select a node or list entry to inspect its metadata, abstract and available links. Scores compare stored title and abstract embeddings (uploads may use a first-page excerpt). Lines do not mean that one paper cites or agrees with another. Older evidence uploads may need **Uploads > Reprocess** to appear as neighbours.

Choose **Select this cluster** or check individual papers in the list, then **Use in source chat**. Review the selection, name it and start a chat or save a collection. No chat starts automatically. The list remains usable even without similarity results.

1. In **Literature > Library**, expand a source for its abstract, available links and extracted passages. For evidence PDFs, **Read PDF** opens the private upload at the indicated page. For older uploads, use **Uploads > Reprocess** before relying on page numbers. Reprocessing does not rewrite saved answers.
2. In **Source chat & notes**, choose 1–10 included sources and name the selection. **Save collection** stores a reusable selection. **Start chat** fixes those sources for that conversation. Changing the checkboxes does not change an open chat. To use a different set, start another chat.
3. Ask a question or choose a summary, comparison, theory explanation, argument map or gap exploration. Expand each citation to check the quoted passage. A quote match does not verify the interpretation. Only excerpts are analysed, not every page. If evidence is insufficient, narrow the question or select different material.
4. **Save answer to notes** retains the answer and its source details. For **Introduction from selected notes**, select 1–3 notes citing only the open conversation's sources. This produces a draft in chat, not in the manuscript.
5. Select up to 10 notes, choose a section and **Append selected notes to brief**. This adds labelled AI summaries to author notes, not chapter prose or bibliography entries. Verify them against the originals and insert citations in the editor.

The notebook is shared with project members. Editors can create chats and notes; viewers can read them. Saved excerpts remain in the notebook if a source is removed. Removed or excluded evidence cannot be reused for new answers or appended notes.

### Step 3: Prepare the research plan and outline

1. In **Overview > Outline & plan**, run directly or open **Optional notes and requirements** first. Select up to five notes (first 3,000 characters each), check suggested values against their quoted passages, or enter `Name: value` requirements manually. Only selected notes and confirmed or manually entered values go to the planner. Resolve conflicting values before starting.
2. For full theses, choose **Review proposal** when the run finishes. Check the plan fields, guidance and new sections you want, edit proposed titles if needed, then choose **Apply selected changes**. Closing leaves the thesis unchanged. Paper projects still fill empty plan fields and guidance directly.
3. Open **Write** and adjust the section outline, order, guidance and word targets as needed.
4. Supply your actual methods, data, results and limitations. The tool cannot perform your experiments or invent missing evidence on your behalf.

Thesis proposals distinguish AI suggestions from starter sections. Existing text, citations, notes, approved sections and populated guidance are preserved. After adopting a question, rerun the outline and select **Append linked questions to guidance** only for chapters where it belongs. If the plan, included evidence or sections change before approval, generate a fresh proposal. Once applied, generate another proposal to select additional changes. For a thesis by publication, consider the overview and cross-paper synthesis. Thesis exports generate figure and table lists from placed items. Add optional list headings to customize their titles or introductory text. Supplement lists remain manual. The Word contents field is separate.

For a full thesis, use **+** to add a chapter or a chapter's **Actions > Add subsection** to nest headings up to nine levels. Leave numbers out of titles: the outline renumbers automatically. **Move up** and **Move down** reorder siblings. **Move to…** moves the entire branch under another heading or back to the top level. Move any subsections you want to keep before deleting their parent.

Suggestions recognize common English formatting terms, not every rule. Check the original, especially tables and scans. OCR is unavailable. Requirements guide planning; they do not change export settings or certify compliance. Use **Rewrite My Paper** separately for a full-paper rewrite.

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

**Search while writing:** Place the cursor or select a claim, then open **Cite** or **Write > Citations > Search papers and cite**. Type a query or choose **Use selected text** (first 300 characters). Review the query before pressing **Search**: selected external providers receive it unless you choose **Included project sources only**. Set optional year bounds, inspect the abstract and source links, and confirm that the paper supports your claim.

**Add & cite** saves a new paper; **Cite** reuses a library hit. The citation goes at the search-time cursor or after the selected claim, before final punctuation. If the draft changed, insert the saved reference manually. Wait for autosave before previewing the bibliography. Under **Citations**, use **Copy or download reference** for an individual Markdown entry or BibTeX record. This does not insert text or change the project style.

**Guided drafting:** In **Write > Assistant > Guided drafting**, choose Brainstorm, Thesis statement, Key takeaways, Structure notes, Paragraph, Literature review, Introduction or Conclusion. Select a passage to give it context. Structure notes requires a selection or saved section notes; takeaways can also use the current section. For long sections select up to 30,000 characters. Check **My study uses a survey** to request draft survey questions. Review the questions for bias, consent and suitability before use.

**Accept** adds a guided draft to the end of the section, even when you selected a passage. This differs from **Generate** and **Regenerate**, which replace the section. If the source text changes, request a fresh proposal. Review all sources, quantities and claims; a missing-evidence marker is a reminder, not verification. Supply your own findings or supported argument for the conclusion.

**Editing presets:** Under **Write > Humanizer**, choose **Fluency**, **Academic tone**, **Simplify** or **Trim** to set editing goals for a selection or section. Review the word-level diff. If local checks detect a changed quantity, citation, qualifier or protected term, the original is retained. These checks cannot catch every change of meaning.

**Result:** saved manuscript sections, not just a project outline.

#### Add figures, tables and cross-references

1. In **Write > Figures & tables**, choose **Upload figure** (still PNG or JPEG, up to 5 MB and 8 megapixels) or **Create table** (up to 40 rows including headings, 6 columns and 120 characters per cell).
2. Enter a caption, alternative text and origin. Record permission, attribution and disclosure as applicable. Approve only after verifying the content. **Save version** adds it to the project library, not the manuscript.
3. Open the saved item and choose **Insert here** in a manuscript section. Place it once, then use **Insert cross-reference** for other mentions. Numbers follow saved manuscript order. A figure can occupy a section on its own.
4. To correct a caption or table, choose **Edit as new version**. Leave the image field blank to keep the existing figure. Save, then choose **Apply this version** in the original section. Restoring a section brings back its previous placement. Check preview for missing images or references to removed items.

Inspect labels, image quality, credit lines and page breaks in the downloaded file. LaTeX tables do not split across pages. For anonymous review, check images, captions, alternative text and attribution for identifying information yourself.

#### Create an editable flow diagram

In **Write > Figures & tables > Create diagram**, enter 2–6 steps of up to 36 characters each, separated by new lines or `->`. For example, `Collect samples -> Screen samples -> Analyze`. Choose **Build diagram**. The browser connects the steps in the order you supply. It does not infer relationships from prose or generate experimental results.

Edit each label and shape, duplicate or remove steps, and set each connection to forward, reverse, both or none. Choose the layout, aspect ratio and style. Check the preview for readable labels and correct relationships. Verify the illustration to enable **Download PNG**, **Download SVG** and **Save version**. Changing the diagram clears verification. Standalone downloads do not save a library version.

To keep a diagram editable, complete the figure details and save it in the project. Use **Edit as new version** to compare the draft with the previous image, or **Reuse diagram** to start an independent figure. Insert or apply the saved version separately. Manuscript exports use its saved PNG. Uploaded images remain flat images; branching graphs and sketch conversion are not supported.

**Working from a sketch or photo:** For a simple sequence, type the steps yourself and check arrow directions against the original. For a branching diagram, upload an authorized PNG or JPEG instead of forcing it into a sequence. Remove visible names, faces or confidential details before upload; stripping file metadata does not obscure them. Building and downloading a flow happens in your browser. Saving a version sends it to the project library, not to an image-generation service.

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

### Step 7: Review the saved manuscript

1. Wait for autosave. Open **Quality Review > Review saved sections** to check each nonempty section in outline order. The review uses batches of up to 9,000 characters and can make many model calls. Leave the draft and research questions unchanged during review.
2. Check coverage before interpreting findings. Empty sections are skipped. Failed or interrupted batches are not assessed. Use **Retry failed and unfinished batches** to reuse completed work on the same saved version. Each retry creates a separate report.
3. Inspect the quoted passages, section versions and character locations. Cross-section comparisons use selected excerpts, not every possible pairing. A matched quote does not establish that the finding is correct. No overall grade is assigned.
4. Use **Check for changes** before acting on a historical report. If it is stale, start a new review. Generating suggestions does not change your draft.
5. For separate criteria and scores, use **Run checklist review**. AI checklists sample relevant sections up to 5,000 words per checklist (4,500 for logic). **Quick section review** limits AI feedback to the first 9,000 characters. Neither is a full-thesis verdict.
6. **Assessments** are independent snapshot-based reports (Flow D), limited by default to 15,000 words, 200,000 characters and 5,000 segments. Check the input and exclusions.

**Submission checklist:** Save your edits and open **Quality Review → Submission checklist** or follow the link from **Export Center**. Expand chapter coverage to see which saved sections were reviewed, skipped or changed. Follow issue links to inspect text, references and evidence. Verified metadata does not mean a passage supports a claim. Compare planning rules with the original guidelines and final file yourself.

Writing indicators apply only to the linked snapshot and its exclusions. They are not authorship probabilities. Check recorded AI use separately in Export Center. Owners, editors and reviewers can record their own scientific judgment with a note visible to project members. If the review is outdated, refresh the checklist and reassess before recording a new decision. This is not certification or an export requirement.

**Targeted feedback:** Choose a **Review focus** before starting a section-by-section review. Options include scientific soundness, argument critique, technical consistency, missing sections, chapter strengths and weaknesses, readability, peer-style summary, language and consistency, and custom instructions. The structure option includes the outline and flags empty headings for the reviewer. Language feedback can cover grammar, redundancy, rephrasing and word choice. Read the quoted evidence, impact and uncertainty alongside the recommendation. Summaries describe the material in each batch or comparison, not an independent verification of your research.

**Deciding on a correction:** Follow **Inspect in Write → Quality**. On smaller screens open **Assistant > Quality**. For a completed, current review, editors can compare the original quote and proposed text. Choose **Select passage**, check the selection, then **Accept** to save that change or **Reject** to dismiss it without editing the draft. Only one unique, plain-text passage is eligible. Mixed formatting, citations and changes to protected details may require manual editing. Acceptance creates a new section version: use Undo or History to reverse it, and request a fresh review before applying further corrections. Decisions are shared with the project.

These reviews are assistance, not peer review, scientific certification or publication acceptance.

### Step 8: Export the actual manuscript

1. Ensure your revised sections are saved.
2. Open the project's **Export** tab.
3. Inspect **Live preview**, which is built from the saved manuscript.
4. For papers, select a template such as IEEE, ACM, Springer, Elsevier or APA. Full theses use a neutral layout and the citation style saved in **Edit plan**.
5. Choose **Word (DOCX)**, **PDF**, **LaTeX**, **BibTeX**, or **Markdown**. Refresh the preview after edits. The export uses the saved manuscript when the job runs, not a frozen copy of an earlier preview.
6. Wait for the export to become **Ready** in **Export history**.
7. Click **Download** on that export.
8. Review the **AI transparency report** and suggested disclosure, adjusting it to match your actual use and venue policy.
9. Open the downloaded file and verify its content, references, formatting and any warnings before submission.

**Full thesis:** Check title details, preliminary pages, abstract and keywords, contents, lists, numbered chapters, AI disclosure if present, references and appendices. In Word, right-click the field below **Contents** and select **Update Field > Update entire table** after opening and after edits. The Markdown preview shows text order, not pagination. Empty lists are omitted. Check any manual list text for duplicates against generated captions. Manual bibliography text appears before generated entries. Check for duplicates, missing citations and placeholders. Export does not enforce planning rules or certify institutional compliance.

**Thesis PDF and LaTeX:** The PDF includes page numbers and a populated contents table. Check symbols, fonts and page breaks. For LaTeX, unzip the bundle and run `lualatex main.tex` at least twice, repeating until contents page numbers stabilize. Check font coverage and long lines. The source uses the saved heading numbers, citation markers and formatted references. If you edit the source outside the app, update these manually. `references.bib` is for interchange, not required to compile. Review stale coverage or scientific judgment warnings in **Quality Review** before sharing.

**Final deliverable:** a manuscript file generated from saved project sections. **BibTeX contains references only.** An assessment report is not a manuscript, and uploading source files alone does not fill an otherwise empty manuscript.

### Step 9: Review changes and freeze a handoff

1. In **Write → Comments**, discuss revisions and resolve or reopen requests. In **History**, select a saved version and choose **Compare with editor** to see both revisions, including unsaved editor text. Save before packaging.
2. Open **Export → Revision and submission handoff**. Review unresolved comments and follow section links. Owners and editors can select **Prepare a new package**. It uses the project's saved layout, not a temporary export template.
3. Choose DOCX, PDF, Markdown or a LaTeX bundle. Check authorship, permissions, ethics approval, data availability, funding, conflicts and AI-use statements. Leave uncertain items pending. These choices do not create statements, approvals or signatures.
4. Select only supplements you intend to share with all project members and recipients. Up to five UTF-8 `.txt`, `.md` or `.csv` files of 250 KB each are supported. Project uploads, private notes, review notes and comment text are not automatically included. Inspect manuscript text and supplements for anything copied from those sources.
5. Choose **Preview package** to review the text, bibliography, supplements and checklist. Named packages use owners and editors as the byline; verify actual authorship. Anonymous mode omits author fields, thesis profile details, recognized identity sections and original supplement filenames. It checks Word and PDF author metadata but cannot guarantee anonymity. Inspect the final files, including self-citations, acknowledgements, title, metadata and supplement contents.
6. Confirm the selection and choose **Freeze package**. If the project or options change, preview again. Download the ZIP from **Export history → Frozen packages**. The separate `checklist.json` includes the revision, freeze date, coverage, issue counts and manual decisions. Checks describe the saved project before anonymous omissions.
7. After revisions, use **Refresh feedback and package status**. Older files remain unchanged even when their checks become outdated. Freeze a new package for the revised manuscript.

## 7. Flow D: Assess a document without rewriting it

**Flow:** Choose input -> capture preview -> review exclusions -> select engine(s) -> run -> inspect reports -> download.

1. Open **Assess Document** in the sidebar or **Assessments** inside a project.
2. Choose an input: pasted text, an uploaded PDF/DOCX/TXT/MD, the project manuscript, a current section, an available saved section version, or an existing uploaded project source. A completed rewrite can be opened through **Assess output**.
3. Click **Preview assessment input**. The tool captures a fixed snapshot of the text and its source information.
4. Review the extracted text. Check automatic exclusions such as headings, references, quotations and non-prose blocks; manually exclude unsuitable remaining passages.
5. If extraction is wrong, correct the source or create a new pasted-text input. Reports operate on the captured text, not the appearance of the original PDF.
6. Select language and academic domain. Optionally provide required headings, a venue word limit and an available quality rubric.
7. Select **AI Writing Indicators**, **Academic Quality**, or, for a project input, **Local similarity**. You can select more than one.
8. Confirm that you reviewed the extracted text and exclusions, then click **Run selected assessments**.
9. Follow each engine's separate status. Each selection creates an independent job, not a combined score.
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

### Compare a project manuscript with selected full texts

1. Add authorized full texts as **Evidence** in **Literature > Uploads** and keep their sources included. Metadata and abstracts alone are not a comparison library.
2. Preview a project assessment input. Select **Local similarity**, then choose up to ten ready evidence files. The project document being assessed cannot also be selected. Confirm permission to retain matching excerpts in reports visible to project members.
3. Review exclusions. By default, whole segments marked as quotations or bibliography are excluded, even if a quotation is cited. You can include either category for similarity only or exclude individual segments. Automatic classification can miss quotations or exclude surrounding prose.
4. Run the assessment. **Show passage** highlights the saved manuscript. Inspect the source excerpt and open the source passages or PDF. Deselect a file or change exclusions, confirm again and rerun. **Report run** preserves earlier results.

The percentage counts eligible words in matching sequences of at least eight words, ignoring case. If two sources match the same word, it counts only once overall. **Not assessed** means no comparable manuscript segment or source page was available. **0%** means none of the compared sequences matched. Neither is a plagiarism verdict. The report does not search the web or detect paraphrases. Deleting a source does not remove excerpts in earlier reports.

**If your institution requires an external report:** Use its approved submission process. Local similarity does not submit your manuscript to an external similarity service or produce a Turnitin, iThenticate or Copyleaks report.

### Versions, changes and deletion

An assessment is a snapshot, not a live view of the editor. Editing the manuscript later does not change an old report. Create a **new assessment input** to evaluate the revised text; rerunning the old input evaluates the old text again.

Assessment deletion removes that input and its associated reports/feedback, not the original document. The workspace also supports finding feedback and eligible job retry/cancellation.

**Current defaults:** 15,000 words per assessment input and 40 assessment jobs per user per rolling 24 hours, configurable by the operator. Each selected engine consumes one job. These local engines do not call a paid language model.

## 8. Understand the different review services

| Service | Changes text? | Purpose | Not a guarantee of |
|---|---|---|---|
| Humanizer / full-paper rewrite | Produces revised text; project revisions require acceptance | Improve wording and readability | Human authorship or detector results |
| Rewrite quality check | No | Compare original/revised sections and review writing quality | Approval by GPTZero, Turnitin or every configured model |
| Project Quality Review | No; authors apply corrections | Review a manuscript using project context and explicit criteria | Scientific validity or journal acceptance |
| AI Writing Indicators | No | Describe measurable writing patterns | A validated AI/human classification |
| Academic Quality Assessment | No | Run a separate documented checklist on a fixed input | Comprehensive academic or scientific evaluation |
| Local similarity | No | Show exact word-sequence overlap with selected evidence files | Web coverage, originality or plagiarism |

## 9. Where are my downloadable files?

| Output you need | Download location | Formats |
|---|---|---|
| Rewritten full paper | **Rewrite My Paper > Your rewritten paper is ready** | DOCX, PDF, TXT |
| Extracted original rewrite input | **Rewrite My Paper > Original text** | TXT |
| Paragraph revision | **Humanizer > Copy**, or accept into the manuscript and export it | Clipboard text; project formats after acceptance |
| Project manuscript | **Export > Export history > Ready > Download** | DOCX, PDF, LaTeX bundle, Markdown |
| Frozen submission handoff | **Export > Export history > Frozen packages** | ZIP with manuscript, BibTeX, checklist and selected supplements |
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
| "Why is References skipped even though the bibliography appears in Word?" | Coverage reviews saved section text. An empty References section can be skipped while linked citations still generate a bibliography. Check the exported entries before adding manual text. |
| "Why does a working citation still need review?" | A link can resolve without the source supporting the claim. Compare the passage with your wording and check the metadata separately. |
| "Will the output pass GPTZero or Turnitin?" | No such guarantee is provided. The tool does not implement detector-evasion or a verified third-party detector integration. |
| "Does this prove my paper is plagiarism-free or ready for publication?" | No. It does not provide a comprehensive plagiarism/similarity database check, scientific certification or acceptance guarantee. Follow institutional and venue review requirements. |

Research gaps are hypotheses, model feedback can be wrong, and citation metadata is not the same as evidence support. Review all substantive claims and never substitute generated prose for actual data or experiments.

## 12. Recommended complete user journey

For an **existing paper**, use:

**Rewrite My Paper -> compare and edit -> inspect quality feedback -> Assess output if needed -> download the rewritten manuscript and separate reports -> final author review.**

For a **new paper**, use:

**New paper or thesis -> Literature -> Outline & plan -> Write/Assistant/Humanizer -> References -> Quality Review -> optional Assessments -> Export -> final author review.**

For a **full thesis**, use:

**New paper or thesis → Full thesis / dissertation → start blank or import a draft → include evidence → review and apply selected outline changes → write chapters and place visuals → check citations and review saved sections → preview and freeze a package → inspect the downloaded ZIP.**

You can start without an institution. If requirements arrive later, confirm only the applicable planning rules, update title-page details separately and check the rendered document. For a thesis by publication, review the overview and synthesis alongside the individual papers. After edits, rerun outdated checks and freeze a new revision.

For **review only**, use:

**Assess Document → preview and confirm → run selected checks → inspect limitations and findings → download reports.** For local similarity, start inside the project and select the evidence files you have permission to compare.

## Related documentation

- [Project README](../README.md)
- [Assessment rubric, operations and limitations](ASSESSMENTS.md)
- [Assessment implementation report and remaining work](ai_assessment_implementation_report.md)

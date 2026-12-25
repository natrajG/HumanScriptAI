import type { Option } from "@/components/common/select-field";
import type {
  CitationStyle, Formality, ParagraphLength, PaperType, Person, ProjectRole, SentenceComplexity, TechnicalDepth, TemplateKey,
} from "@/lib/types";

export const PAPER_TYPES: Option<PaperType>[] = [
  { value: "thesis", label: "Full thesis / dissertation" },
  { value: "conference", label: "Conference paper" },
  { value: "journal", label: "Journal article" },
  { value: "workshop", label: "Workshop paper" },
  { value: "review", label: "Literature review / survey" },
  { value: "thesis_chapter", label: "Thesis chapter" },
];
export const CITATION_STYLES: Option<CitationStyle>[] = [
  { value: "ieee", label: "IEEE (numeric)" },
  { value: "acm", label: "ACM" },
  { value: "apa", label: "APA (author–year)" },
  { value: "springer", label: "Springer (LNCS)" },
  { value: "elsevier", label: "Elsevier" },
];
export const TEMPLATE_KEYS: TemplateKey[] = ["general", "thesis", "ieee", "acm", "springer", "elsevier", "apa"];
export const AUTHOR_ROLES: Option<ProjectRole>[] = [
  { value: "editor", label: "Editor — can write" },
  { value: "reviewer", label: "Reviewer — can comment" },
  { value: "viewer", label: "Viewer — read only" },
];
export const FORMALITY: Option<Formality>[] = [
  { value: "formal", label: "Formal" },
  { value: "semi-formal", label: "Semi-formal" },
];
export const TECH_DEPTH: Option<TechnicalDepth>[] = [
  { value: "introductory", label: "Introductory" },
  { value: "intermediate", label: "Intermediate" },
  { value: "expert", label: "Expert" },
];
export const SENTENCE_COMPLEXITY: Option<SentenceComplexity>[] = [
  { value: "simple", label: "Simple" },
  { value: "moderate", label: "Moderate" },
  { value: "complex", label: "Complex" },
];
export const PARAGRAPH_LENGTH: Option<ParagraphLength>[] = [
  { value: "short", label: "Short" },
  { value: "medium", label: "Medium" },
  { value: "long", label: "Long" },
];
export const PERSON: Option<Person>[] = [
  { value: "first_plural", label: "First person plural (we)" },
  { value: "third", label: "Third person (this paper)" },
  { value: "first_singular", label: "First person singular (I)" },
];

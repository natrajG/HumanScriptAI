import { z } from "zod";

export const loginSchema = z.object({
  email: z.string().trim().min(1, "Email is required").email("Enter a valid email address"),
  password: z.string().min(1, "Password is required"),
});
export type LoginValues = z.infer<typeof loginSchema>;

export const registerSchema = z
  .object({
    full_name: z.string().trim().min(1, "Your name is required").max(200),
    email: z.string().trim().min(1, "Email is required").email("Enter a valid email address"),
    password: z
      .string()
      .min(10, "Use at least 10 characters")
      .max(128)
      .refine((v) => /[A-Za-z]/.test(v) && /\d/.test(v), "Password must contain letters and digits"),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { message: "Passwords do not match", path: ["confirm"] });
export type RegisterValues = z.infer<typeof registerSchema>;

const ORCID_RE = /^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$/;

export const authorSchema = z.object({
  name: z.string().trim().min(1, "Name is required").max(200),
  email: z.string().trim().max(320).refine((v) => !v || z.string().email().safeParse(v).success, "Invalid email"),
  affiliation: z.string().trim().max(300),
  orcid: z.string().trim().max(40).refine((v) => !v || ORCID_RE.test(v), "Format 0000-0000-0000-0000"),
  role: z.enum(["owner", "editor", "reviewer", "viewer"]),
  is_corresponding: z.boolean(),
});
export type AuthorValues = z.infer<typeof authorSchema>;

export const referenceSchema = z.object({
  title: z.string().trim().min(3, "Title must be at least 3 characters"),
  authors: z.string(),
  year: z.string().trim().refine((v) => !v || (/^\d{4}$/.test(v) && +v >= 1500 && +v <= 2100), "Enter a 4-digit year"),
  venue: z.string(),
  volume: z.string(),
  issue: z.string(),
  pages: z.string(),
  publisher: z.string(),
  doi: z.string(),
  url: z.string().trim().refine((v) => !v || /^https?:\/\/\S+$/.test(v), "Enter a valid http(s) URL"),
  entry_type: z.enum(["article", "inproceedings", "book", "misc"]),
});
export type ReferenceValues = z.infer<typeof referenceSchema>;

export const doiSchema = z.object({
  doi: z
    .string()
    .trim()
    .min(6, "Enter a DOI")
    .max(255)
    .refine((v) => /10\.\d{4,9}\/\S+/.test(v), "Expected a DOI like 10.1145/1234567"),
});
export type DoiValues = z.infer<typeof doiSchema>;

/** Convert an author form row to the API payload (empty strings -> null). */
export function toAuthorIn(a: AuthorValues) {
  return {
    name: a.name.trim(),
    email: a.email.trim() || null,
    affiliation: a.affiliation.trim() || null,
    orcid: a.orcid.trim() || null,
    role: a.role,
    is_corresponding: a.is_corresponding,
  };
}

export const projectWordLimit = (type: string) => type === "thesis" ? 100_000 : 30_000;

export const thesisProfileSchema = z.object({
  approach: z.string().trim().max(200).optional(),
  language: z.string().trim().max(80).optional(),
  institution: z.string().trim().max(300).optional(),
  department: z.string().trim().max(300).optional(),
  degree: z.string().trim().max(200).optional(),
  supervisors: z.string().trim().max(500).optional(),
  submission_date: z.string().trim().max(80).optional(),
});

export const projectSchema = z.object({
  title: z.string().trim().min(3, "At least 3 characters").max(500),
  domain: z.string().trim().min(2, "At least 2 characters").max(200),
  topic: z.string().trim().min(10, "Describe the topic in at least 10 characters").max(5000),
  venue: z.string().trim().max(300),
  paper_type: z.enum(["conference", "journal", "workshop", "review", "thesis_chapter", "thesis"]),
  thesis_profile: thesisProfileSchema.optional(),
  target_word_count: z.number({ invalid_type_error: "Enter a number" }).int().min(500, "Minimum 500"),
  citation_style: z.enum(["ieee", "apa", "acm", "springer", "elsevier"]),
  template: z.enum(["ieee", "acm", "springer", "elsevier", "apa", "general", "thesis"]),
  objectives: z.array(z.string()).max(30),
  research_questions: z.array(z.string()).max(30),
  keywords: z.array(z.string()).max(30),
  authors: z.array(authorSchema).max(30),
  voice: z.object({
    formality: z.enum(["formal", "semi-formal"]),
    technical_depth: z.enum(["introductory", "intermediate", "expert"]),
    sentence_complexity: z.enum(["simple", "moderate", "complex"]),
    paragraph_length: z.enum(["short", "medium", "long"]),
    person: z.enum(["first_plural", "third", "first_singular"]),
    writing_style: z.string().max(500),
    preferred_terms: z.array(z.string()),
    avoid_terms: z.array(z.string()),
    style_notes: z.string().max(2000),
  }),
  allow_paid_models: z.boolean(),
}).superRefine((v, ctx) => {
  const max = projectWordLimit(v.paper_type);
  if (v.target_word_count > max) {
    ctx.addIssue({ code: "custom", path: ["target_word_count"], message: `Maximum ${max.toLocaleString("en-US")} words` });
  }
  if ((v.template === "thesis") !== (v.paper_type === "thesis")) {
    ctx.addIssue({ code: "custom", path: ["template"], message: "Choose a layout matching the document type" });
  }
});
export type ProjectFormValues = z.infer<typeof projectSchema>;

export const profileSchema = z.object({
  full_name: z.string().trim().min(1, "Name is required").max(200),
  affiliation: z.string().trim().max(300),
  orcid: z
    .string()
    .trim()
    .max(40)
    .refine((v) => !v || /^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$/.test(v), "Use the format 0000-0000-0000-0000"),
});
export type ProfileValues = z.infer<typeof profileSchema>;

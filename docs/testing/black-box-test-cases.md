# HumanScriptAI — Black-Box Test Cases (ISTQB Style)

**System Under Test (SUT):** https://humanscriptai.interviewassistant.in/
**Test Basis:** Live production behavior observed, marketing/landing page, auth flows, research-paper workspace
(Rewrite, Assess, Projects, Literature Library, Reference Manager, Writing Workspace, Quality Review, Export Center),
Settings/Billing (Razorpay), Admin Console.
**Test Design Techniques used:** Equivalence Partitioning (EP), Boundary Value Analysis (BVA), Decision Table Testing,
State Transition Testing, Error Guessing, Exploratory Testing.
**Test Levels:** System Testing / Acceptance Testing (black-box, end-to-end, no access to source code required).

## Legend
- **Type:** Positive (P) — valid input/expected flow, Negative (N) — invalid input/error flow, NFR — non-functional.
- **Priority:** P1 (Critical/blocker), P2 (High), P3 (Medium), P4 (Low).
- **Technique:** EP = Equivalence Partitioning, BVA = Boundary Value Analysis, DT = Decision Table,
  ST = State Transition, EG = Error Guessing.

---

## 1. Functional Testing — Authentication & Session Management

| TC ID | Title | Type | Technique | Priority | Preconditions | Test Steps | Test Data | Expected Result |
|---|---|---|---|---|---|---|---|---|
| AUTH-01 | Register new account with valid data | P | EP | P1 | Not logged in; email not registered | 1. Go to `/register` 2. Enter full name, unused email, strong password 3. Submit | name="Jane Doe", email="jane+test@example.com", password="Str0ngP@ss!" | Account created, user auto-logged-in or redirected to login with success message; confirmation/trial starts |
| AUTH-02 | Register with already-registered email | N | EP/EG | P2 | An account with the email already exists | 1. Go to `/register` 2. Use existing email 3. Submit | email of existing user | Form shows "Email already registered" (or equivalent) error; no duplicate account created |
| AUTH-03 | Register with invalid email format | N | BVA/EP | P2 | — | 1. Go to `/register` 2. Enter malformed email (`plainaddress`, `a@b`, `a@@b.com`) 3. Submit | Various malformed emails | Client-side validation blocks submit with inline error; no API call made |
| AUTH-04 | Register with weak/short password | N | BVA | P2 | — | 1. Go to `/register` 2. Enter password below minimum length / without required complexity 3. Submit | password="123" | Inline validation error on password strength; submit blocked |
| AUTH-05 | Register with empty required fields | N | EG | P2 | — | 1. Go to `/register` 2. Leave name/email/password blank 3. Click Submit | "" | Required-field errors shown for each blank field; no submission |
| AUTH-06 | Login with valid credentials | P | EP | P1 | Registered account exists | 1. Go to `/login` 2. Enter correct email/password 3. Submit | omkar@gmail.com / 123456789 | Redirected to `/dashboard`, session token stored, user name shown in header |
| AUTH-07 | Login with correct email, wrong password | N | EP | P1 | Registered account exists | 1. Go to `/login` 2. Enter correct email, incorrect password 3. Submit | valid email / wrong password | Generic "Invalid email or password" error (no user-enumeration); stays on login page |
| AUTH-08 | Login with unregistered email | N | EP | P2 | — | 1. Go to `/login` 2. Enter email not in system | nonexistent@example.com | Generic invalid-credentials error; no indication whether the email exists |
| AUTH-09 | Login with SQL-injection-style input | N | EG | P1 (security) | — | 1. Go to `/login` 2. Enter `' OR 1=1--` in email/password fields 3. Submit | `' OR 1=1--` | Request rejected/treated as invalid credentials; no auth bypass, no SQL error leaked |
| AUTH-10 | Direct navigation to protected route while logged out | N | ST | P1 | Logged out, no valid tokens | 1. Clear session/local storage 2. Navigate directly to `/dashboard` | — | Redirected to `/login?next=%2Fdashboard`; after successful login, redirected back to `/dashboard` |
| AUTH-11 | Sign out from a protected page redirects to home | P | ST | P1 | Logged in, on `/dashboard` or any protected page | 1. Open account menu 2. Click "Sign out" | — | Lands on `https://humanscriptai.interviewassistant.in/` (marketing/demo landing page), **not** `/login?next=...`; session cleared |
| AUTH-12 | Sign out clears session — back button doesn't restore access | N | ST/EG | P1 (security) | Just signed out | 1. After sign-out, press browser Back button | — | Does not show authenticated dashboard content from cache; redirects to login if a protected route is reloaded |
| AUTH-13 | Session expiry mid-session redirects to login with return path | P | ST | P2 | Logged in; access+refresh tokens expired/invalidated server-side | 1. Let tokens expire (or revoke server-side) 2. Trigger an authenticated API call (e.g. navigate within dashboard) | — | User is redirected to `/login?next=<original path>`; after re-login, returns to that same page |
| AUTH-14 | "Forgot password" with valid registered email | P | EP | P2 | Account exists | 1. Go to login → "Forgot password" 2. Enter registered email 3. Submit | registered email | Generic "If this email exists, a reset link was sent" message; reset email triggered |
| AUTH-15 | "Forgot password" with unregistered email | N | EP | P2 | — | 1. Enter unregistered email 2. Submit | unknown@example.com | Same generic success message shown (no account enumeration) |
| AUTH-16 | Reset password with valid token | P | ST | P2 | Valid reset token/link received | 1. Open reset link 2. Enter new valid password 3. Submit | Str0ngNewP@ss1 | Password updated; can log in with new password; old password no longer works |
| AUTH-17 | Reset password with expired/invalid/reused token | N | ST/EG | P2 | Token expired or already used | 1. Open stale reset link 2. Submit new password | — | Error: "Invalid or expired reset link"; password unchanged |
| AUTH-18 | Multiple failed login attempts (rate limiting / brute force) | N | EG | P1 (security) | — | 1. Submit wrong password 6–10 times in quick succession for same account | — | Account/IP is throttled or temporarily locked, or CAPTCHA triggered; no unlimited brute-force attempts allowed |
| AUTH-19 | Login/Register pages render correctly for already-authenticated user | P | ST | P3 | Already logged in | 1. While logged in, navigate to `/login` or `/register` | — | Either redirected to `/dashboard` automatically, or form still works without breaking session |

---

## 2. Functional Testing — Marketing / Landing Page & Demo Video

| TC ID | Title | Type | Technique | Priority | Preconditions | Test Steps | Test Data | Expected Result |
|---|---|---|---|---|---|---|---|---|
| LAND-01 | Landing page loads for anonymous visitor | P | EP | P1 | Logged out | 1. Navigate to `/` | — | Hero section, pricing cards, demo video link, Sign in/Start free trial buttons render; no console errors |
| LAND-02 | Demo video plays with audio (narration) | P | EP | P2 | — | 1. Go to `/demo` or click "Watch demo video" 2. Press play | — | Video plays smoothly, female voiceover audible, no extended static/silent segments, chapter markers navigate correctly |
| LAND-03 | Demo video chapter navigation | P | EP | P3 | On `/demo` page | 1. Click each chapter marker in the CHAPTERS list | — | Playback seeks to the correct timestamp for each chapter; no broken seeks |
| LAND-04 | Pricing cards display correct plans/prices | P | EP | P2 | Pricing API available | 1. View pricing section on `/` | — | Free/Basic/Pro (etc.) plans shown with correct USD price, word limits, and feature lists matching admin-configured data |
| LAND-05 | Clicking "Upgrade"/pay as anonymous user | N | ST | P2 | Logged out | 1. On `/`, click a paid plan's CTA | — | Redirected to `/login?next=/` instead of opening checkout |
| LAND-06 | Clicking free plan as anonymous user | P | EP | P3 | Logged out | 1. Click Free plan CTA | — | Redirects to `/dashboard` (will bounce to login first if unauthenticated) without attempting payment |
| LAND-07 | Footer/header navigation links work | P | EP | P4 | — | 1. Click "Sign in", "Start free trial", logo | — | Navigates to correct `/login`, `/register`, `/` respectively |
| LAND-08 | Landing page responsive layout | NFR | EP | P2 | — | 1. View `/` at mobile (375px), tablet (768px), desktop (1440px) widths | — | Layout reflows without overlapping text/images/broken buttons at all breakpoints |

---

## 3. Functional Testing — Rewrite My Paper / Assess Document

| TC ID | Title | Type | Technique | Priority | Preconditions | Test Steps | Test Data | Expected Result |
|---|---|---|---|---|---|---|---|---|
| RWR-01 | Upload valid PDF for rewriting | P | EP | P1 | Logged in | 1. Go to `/rewrite` 2. Upload a valid academic PDF 3. Start rewrite | sample.pdf (<40MB) | Paper parsed into sections; rewrite job starts; progress indicator shown; side-by-side original/rewritten output produced |
| RWR-02 | Upload valid TXT/MD file | P | EP | P2 | Logged in | 1. Upload .txt or .md file | sample.txt | Accepted and processed same as PDF |
| RWR-03 | Upload unsupported file type | N | EP/BVA | P2 | Logged in | 1. Attempt to upload .exe/.zip/.jpg | malware.exe | Upload rejected client-side with clear "unsupported file type" message; no server processing triggered |
| RWR-04 | Upload file exceeding max size limit | N | BVA | P2 | Logged in | 1. Upload file just over the configured max (e.g. 41MB when limit is 40MB) | 41MB.pdf | Rejected with "file too large" message before/at upload; boundary at exactly 40MB accepted |
| RWR-05 | Upload empty (0-byte) file | N | BVA | P3 | Logged in | 1. Upload a 0-byte file | empty.pdf | Rejected with validation error; no crash |
| RWR-06 | Upload corrupted/unreadable PDF | N | EG | P2 | Logged in | 1. Upload a corrupted PDF (truncated bytes) | corrupt.pdf | Graceful error: "Could not read document" rather than a stack trace or blank page |
| RWR-07 | Rewrite preserves citations/numbers/references | P | EP | P1 | A rewrite job completed | 1. Compare original vs rewritten text for numeric data and in-text citations | — | All citation markers, numbers, and reference list entries remain intact and unchanged in rewritten version |
| RWR-08 | Download rewritten paper as DOCX/PDF/TXT | P | EP | P1 | Rewrite completed | 1. Click Export/Download, choose each format | — | Correct file downloads in each format, opens without corruption, content matches on-screen preview |
| RWR-09 | Cancel an in-progress rewrite job | P | ST | P3 | Rewrite job running | 1. Trigger rewrite 2. Click Cancel before completion | — | Job stops; UI returns to idle/upload state; no partial/corrupt output persisted |
| RWR-10 | Re-upload and rewrite same document twice | P | EP | P4 | — | 1. Upload + rewrite 2. Upload identical file again | same file | Second run processes independently; no duplicate/stale results bleed between runs |
| ASSESS-01 | Assess Document with a valid paper | P | EP | P1 | Logged in | 1. Go to `/assessments` 2. Upload valid document 3. Run assessment | sample.pdf | Quality/AI-likelihood/structure assessment report generated with scores and actionable feedback |
| ASSESS-02 | Assess Document with invalid/empty file | N | EP | P2 | Logged in | 1. Upload invalid file type or empty file | — | Same validation errors as RWR-03/RWR-05 |
| ASSESS-03 | Assess very short document (near-empty content) | N | BVA | P3 | Logged in | 1. Upload a document with only a title, no body | title-only.pdf | Graceful message indicating insufficient content for meaningful assessment, not a crash |

---

## 4. Functional Testing — Research Projects / Literature / References / Writing / Review / Export

| TC ID | Title | Type | Technique | Priority | Preconditions | Test Steps | Test Data | Expected Result |
|---|---|---|---|---|---|---|---|---|
| PROJ-01 | Create new research project with valid details | P | EP | P1 | Logged in | 1. Go to `/projects/new` 2. Enter title, topic, discipline 3. Submit | "Impact of AI on Education" | Project created; redirected into project workspace; appears in `/projects` list |
| PROJ-02 | Create project with empty required title | N | EG | P2 | Logged in | 1. Leave title blank 2. Submit | "" | Inline validation error; project not created |
| PROJ-03 | Create project with excessively long title | N | BVA | P3 | Logged in | 1. Enter a 1000+ character title | long string | Either truncated/rejected with max-length validation, or stored and displayed without breaking layout |
| PROJ-04 | Switch between multiple projects via selector | P | EP | P2 | ≥2 projects exist | 1. Use "Select a project" dropdown 2. Choose a different project | — | All project-scoped nav (Literature, References, Write, Review, Export) reflects the newly selected project's data |
| PROJ-05 | Delete a project | P | ST | P2 | A disposable project exists | 1. Open project settings/delete 2. Confirm deletion | — | Project removed from list; associated data (sources, drafts) no longer accessible; confirmation dialog required before delete |
| PROJ-06 | Access project-scoped page with no project selected | N | ST | P2 | No project selected | 1. Navigate directly to `/go/literature` without selecting a project | — | Prompted to select/create a project rather than a blank/error page |
| LIT-01 | Literature discovery search returns sources | P | EP | P1 | Inside a project | 1. Go to Literature Library 2. Enter a research topic/keywords 3. Search | "machine learning in education" | Relevant sources (title, authors, abstract, year) returned and listed |
| LIT-02 | Literature search with nonsense/no-result query | N | EG | P3 | Inside a project | 1. Search for a gibberish string | "xzqwplmnop123456" | "No results found" message, not an error or infinite spinner |
| LIT-03 | Add/remove a source to/from the library | P | ST | P2 | Search results shown | 1. Add a source 2. Remove it | — | Source list updates accordingly; counts update in real time |
| REF-01 | Add a manual reference entry | P | EP | P2 | Inside a project | 1. Go to Reference Manager 2. Add reference with author/year/title/DOI | — | Reference saved and appears in list; citation style applied correctly |
| REF-02 | Add reference with missing required fields | N | EG | P3 | Inside a project | 1. Submit reference form with blank author/title | — | Validation error; reference not saved |
| REF-03 | Import references from a source added in Literature Library | P | EP | P2 | A source exists in Literature Library | 1. Import to Reference Manager | — | Reference auto-populated with correct metadata, no duplicates created on repeat import |
| WRITE-01 | Writing Workspace autosave | P | EP | P2 | Inside project's Writing Workspace | 1. Type content 2. Wait for autosave interval 3. Reload page | — | Content persisted after reload; no data loss |
| WRITE-02 | Writing Workspace with network interruption during save | N | EG | P2 | Writing Workspace open | 1. Go offline mid-edit 2. Attempt to save | — | Clear "offline/save failed, retrying" indicator; no silent data loss; retries or warns user to copy content |
| REVIEW-01 | Quality Review flags plagiarism/AI-detection risk | P | EP | P2 | Draft content exists | 1. Run Quality Review on a drafted section | — | Report shows readability, originality/AI-likelihood, and citation-completeness checks with scores |
| EXPORT-01 | Export Center generates final document in each format | P | EP | P1 | Project has content | 1. Go to Export Center 2. Export as DOCX/PDF/TXT | — | Each format downloads successfully and matches the latest saved content |
| EXPORT-02 | Export with incomplete/empty project content | N | EG | P3 | New empty project | 1. Attempt export immediately after project creation | — | Clear message that there is no content to export, rather than a broken/empty file |

---

## 5. Functional Testing — Settings, Subscription & Razorpay Payments

| TC ID | Title | Type | Technique | Priority | Preconditions | Test Steps | Test Data | Expected Result |
|---|---|---|---|---|---|---|---|---|
| SET-01 | Update profile name | P | EP | P3 | Logged in | 1. Go to `/settings` 2. Change full name 3. Save | "New Name" | Name updated, reflected in header/account menu immediately |
| SET-02 | Update profile with empty name | N | EG | P3 | Logged in | 1. Clear name field 2. Save | "" | Validation error; name not saved as blank |
| PAY-01 | View current plan and usage in Billing section | P | EP | P2 | Logged in | 1. Go to `/settings#billing` | — | Current plan, status (Trialing/Active/Expired), word usage/quota shown accurately |
| PAY-02 | Upgrade to a paid plan — successful payment | P | EP/DT | P1 | Logged in, Razorpay configured, valid test/live card | 1. Click "Upgrade" on a paid plan 2. Complete Razorpay checkout with valid payment details | Valid card | Toast "Subscription activated: <plan>"; redirected to `/dashboard`; plan/quota updated immediately |
| PAY-03 | Upgrade — user cancels checkout (modal dismissed) | N | ST | P1 | Checkout modal open | 1. Open Razorpay checkout 2. Close the modal without paying | — | Toast: "Payment cancelled. No charge was made."; plan remains unchanged; no duplicate toast |
| PAY-04 | Upgrade — card/payment declined | N | DT | P1 | Checkout modal open | 1. Use a declined/insufficient-funds test card | Test decline card | Toast: "Payment failed: <reason>"; plan remains unchanged |
| PAY-05 | Upgrade — payment captured but signature verification fails | N | EG | P1 | — | 1. Simulate/observe a tampered callback (security/negative path) | — | Toast: "Payment received but activation failed... Contact support with your payment ID <id>"; no duplicate generic error toast; subscription not silently activated |
| PAY-06 | Currency conversion shown before charge (non-USD settlement) | P | EP | P2 | Settlement currency ≠ plan currency (e.g. INR) | 1. Click Upgrade | — | Info toast shows live converted amount and FX rate (e.g. "Charging ₹X (live rate: $1 = ₹Y)") before checkout opens |
| PAY-07 | Attempt upgrade when Razorpay gateway not configured | N | ST | P2 | Gateway disabled/misconfigured | 1. Click Upgrade | — | Upgrade button disabled, with explanatory text ("Online checkout activates automatically once keys are configured") |
| PAY-08 | Downgrade/switch billing cycle (Monthly ↔ Yearly) | P | ST | P3 | Logged in | 1. Toggle Monthly/Yearly on Billing section | — | Prices update to reflect selected cycle before any payment is initiated |
| PAY-09 | Double-click "Upgrade" button (duplicate order prevention) | N | EG | P2 | — | 1. Rapidly double-click the Upgrade button | — | Only one order/checkout session created; button disabled while order creation is in flight |
| PAY-10 | Billing history shows past payments accurately | P | EP | P3 | At least one completed payment exists | 1. View recent payments list in Settings | — | Correct plan, cycle, amount (USD and charged currency), FX rate, status, and date shown |

---

## 6. Functional Testing — Admin Console (Role-Based Access)

| TC ID | Title | Type | Technique | Priority | Preconditions | Test Steps | Test Data | Expected Result |
|---|---|---|---|---|---|---|---|---|
| ADM-01 | Non-admin user cannot access Admin Console | N | ST/EG | P1 (security) | Logged in as a regular user | 1. Navigate directly to `/admin` | — | Redirected away (e.g. to `/dashboard`) or shown 403; admin data never loaded client-side |
| ADM-02 | Admin can view user list with correct roles/plans | P | EP | P2 | Logged in as admin | 1. Go to `/admin` | — | Users listed with name, email, role, plan, status, trial end date |
| ADM-03 | Admin grants Pro/Free plan to a user | P | ST | P2 | Admin logged in | 1. Click "Grant Pro"/"Grant Free" for a user | — | User's plan updates immediately in the list; audit log entry recorded |
| ADM-04 | Admin disables a user account | P | ST | P2 | Admin logged in | 1. Click "Disable" for a user | — | User flagged disabled; disabled user can no longer log in |
| ADM-05 | Admin edits pricing plan (price, word limits, features) | P | EP | P2 | Admin logged in | 1. Edit a plan's price/limits/features 2. Save | — | Changes persist and immediately reflect on the public pricing page |
| ADM-06 | Admin edits pricing plan with invalid (negative) price | N | BVA | P2 | Admin logged in | 1. Enter -10 in price field 2. Save | -10 | Validation error; price not saved as negative |
| ADM-07 | System & Gateway Status reflects real configuration | P | EP | P1 | Admin logged in | 1. View "System & Gateway Status" panel | — | Razorpay shows "Configured" when keys are set server-side, "Keys not set" otherwise; AI provider health (Healthy/Unreachable/Not configured) matches actual provider reachability |
| ADM-08 | Admin deactivates a pricing plan | P | ST | P3 | Admin logged in | 1. Toggle a plan's "Active" checkbox off 2. Save | — | Plan no longer shown/selectable on public pricing page, existing subscribers unaffected |

---

## 7. Negative / Edge-Case & Cross-Cutting Functional Tests

| TC ID | Title | Type | Technique | Priority | Test Steps | Expected Result |
|---|---|---|---|---|---|---|
| NEG-01 | Expired/invalid JWT sent to any API | N | EG | P1 | Call an authenticated endpoint with a tampered/expired token | 401 Unauthorized returned; frontend redirects to login, no sensitive data leaked |
| NEG-02 | XSS payload in free-text fields (project title, reference notes, profile name) | N | EG (security) | P1 | Enter `<script>alert(1)</script>` in each free-text field and save/render | Input is escaped/sanitized on render; no script execution |
| NEG-03 | Oversized request payload (very long text paste into Writing Workspace) | N | BVA | P3 | Paste an extremely large text block (e.g. 5MB) | Handled gracefully (chunked/paginated or capped with warning), no browser crash |
| NEG-04 | Simultaneous edits from two sessions of the same user | N | EG | P3 | Open same project in two tabs, edit concurrently | Last-write-wins or conflict warning; no silent data corruption |
| NEG-05 | Browser back/forward navigation through multi-step flows (e.g. project creation wizard) | N | ST | P3 | Use Back/Forward mid-flow | No duplicate submissions, no broken/blank intermediate states |
| NEG-06 | Deep-linking to a nonexistent project ID | N | EG | P2 | Navigate to `/projects/00000000-0000-0000-0000-000000000000/write` | Friendly "project not found" page/redirect, not a raw 500/stack trace |
| NEG-07 | Unicode/emoji/RTL text in inputs | P | EP | P3 | Enter "测试 🎉 اختبار" into title/notes fields | Rendered and saved correctly without mojibake or layout breakage |

---

## 8. Non-Functional Testing — Usability

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| USA-01 | Keyboard-only navigation through login, dashboard nav, and upgrade flow | P2 | Navigate entirely via Tab/Shift+Tab/Enter, no mouse | All interactive elements reachable and operable in logical order; visible focus indicator |
| USA-02 | Screen-reader compatibility on key pages (login, dashboard, settings) | P2 | Navigate with NVDA/VoiceOver | Form labels, buttons, and status/toast messages are announced correctly (ARIA roles present) |
| USA-03 | Color contrast meets WCAG AA | P3 | Run an automated contrast checker on text/background pairs | All body text and primary CTAs meet ≥4.5:1 (normal text) / ≥3:1 (large text) contrast ratio |
| USA-04 | Error messages are clear, specific, and actionable | P2 | Trigger validation errors across forms | Each error states what's wrong and how to fix it (no generic "Error occurred") |
| USA-05 | Loading/progress states are visible during long operations | P3 | Trigger rewrite/assessment/literature search | Spinner/progress indicator shown; UI doesn't appear frozen |
| USA-06 | Consistent navigation and branding across all pages | P4 | Browse all sidebar sections and marketing pages | Consistent header/sidebar, logo, and terminology throughout |

## 9. Non-Functional Testing — Compatibility (Browser/Device)

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| COMP-01 | Functional smoke test on Chrome (latest) | P1 | Run core flows: login, rewrite upload, payment | All flows work as expected |
| COMP-02 | Functional smoke test on Firefox (latest) | P2 | Same as COMP-01 | All flows work as expected |
| COMP-03 | Functional smoke test on Safari (latest, macOS/iOS) | P2 | Same as COMP-01 | All flows work as expected; note Safari's stricter third-party storage rules don't break auth |
| COMP-04 | Functional smoke test on Edge (latest) | P3 | Same as COMP-01 | All flows work as expected |
| COMP-05 | Mobile browser (Chrome/Safari on Android/iOS) responsive & functional | P1 | Load `/`, `/login`, `/dashboard`, file upload, payment on a real/simulated mobile device | Layout adapts, touch targets ≥44px, file upload and Razorpay checkout work on mobile viewports |
| COMP-06 | Tablet viewport layout | P3 | Load key pages at ~768–1024px width | No overlapping elements, sidebar collapses/adapts sensibly |
| COMP-07 | Older/low-resolution display (1024×768) | P4 | Load dashboard and workspace pages | No horizontal scroll/broken layout at minimum supported resolution |

## 10. Non-Functional Testing — Security

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| SEC-01 | All traffic enforced over HTTPS | P1 | Attempt `http://humanscriptai.interviewassistant.in/` | Redirects to HTTPS; HSTS header present |
| SEC-02 | Sensitive cookies/tokens not exposed insecurely | P1 | Inspect storage/cookies in DevTools | Refresh token (if cookie-based) has `HttpOnly`/`Secure`/`SameSite`; access token not logged to console |
| SEC-03 | Password fields masked and not autocompleted insecurely | P2 | Inspect login/register password fields | `type="password"`, no plaintext ever rendered |
| SEC-04 | Authorization checks enforced server-side, not just UI-hidden | P1 | Call admin/billing APIs directly (e.g. via curl) with a non-admin token | 403/401 returned even if UI element was hidden |
| SEC-05 | File upload type/content validation enforced server-side | P1 | Upload a renamed executable with a `.pdf` extension | Server rejects based on real content inspection, not just file extension |
| SEC-06 | Payment signature verification cannot be bypassed from the client | P1 | Attempt to call `/billing/razorpay/verify` with a forged signature (already partially covered in PAY-05) | Request rejected (400 Invalid signature); subscription not activated |
| SEC-07 | Sensitive error details (stack traces, SQL, internal paths) not leaked to client | P2 | Trigger a server error (e.g. malformed request body) | Generic error message shown; no internal details in response |
| SEC-08 | CSRF protection on state-changing requests | P2 | Attempt a cross-origin form submission to a state-changing endpoint | Request rejected (token-based auth header required / CORS policy blocks it) |

## 11. Non-Functional Testing — Reliability / Recovery

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| REL-01 | API error during rewrite job does not corrupt project data | P2 | Force a mid-job failure (e.g. network drop) during a rewrite | Partial/failed job marked clearly as failed; prior saved data remains intact; retry possible |
| REL-02 | Server restart/deploy mid-session doesn't log the user out unexpectedly | P2 | Trigger a backend redeploy while user has an active session with a valid refresh token | Next request transparently refreshes the token; user not forced to re-login |
| REL-03 | Graceful degradation when an AI provider is unreachable | P2 | Simulate a provider outage (as seen in Admin → "Unreachable" status) | System fails over to another configured provider or shows a clear retry message, not a silent hang |

---

## 12. Performance Testing

### 12.1 Load Testing

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| PERF-01 | Landing page load time under normal load | P1 | Measure Time-to-First-Byte and Largest Contentful Paint for `/` with a cold cache, single user | TTFB < 500ms, LCP < 2.5s (good Core Web Vitals threshold) |
| PERF-02 | Dashboard load time for authenticated user | P2 | Measure page load + API round trip for `/dashboard` after login | Full interactive render < 3s on broadband connection |
| PERF-03 | Concurrent user load — 50 concurrent virtual users browsing + logging in | P1 | Run a load test tool (e.g. k6/JMeter/Locust) simulating 50 concurrent users performing login + dashboard view for 5 minutes | 95th percentile response time < 2s; error rate < 1% |
| PERF-04 | Concurrent user load — 200 concurrent virtual users (target capacity) | P1 | Ramp to 200 concurrent users over 2 minutes, sustain for 10 minutes | Response times degrade gracefully (no timeouts/5xx spikes); error rate < 2% |
| PERF-05 | Rewrite/Assess job throughput under concurrent submissions | P2 | Submit 20 concurrent rewrite jobs (different users) | All jobs complete successfully; queueing/worker scaling handles the load without silent drops |
| PERF-06 | Razorpay order-creation API performance under load | P2 | Simulate 30 concurrent "Upgrade" clicks (order creation only, no real charge) | Order API 95th percentile response time < 1.5s including the live FX-rate fetch |

### 12.2 Stress Testing

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| PERF-07 | Push beyond expected peak load until failure point | P2 | Ramp virtual users well beyond PERF-04's target (e.g. 500–1000) until errors spike | System degrades predictably (e.g. 503/queueing) rather than crashing; recovers cleanly once load drops |
| PERF-08 | Large file upload stress (many large PDFs concurrently) | P2 | Upload 20 concurrent ~35–40MB PDFs for rewrite | Server handles or queues uploads without OOM/crash; appropriate backpressure/error messaging if capacity exceeded |

### 12.3 Soak (Endurance) Testing

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| PERF-09 | Sustained moderate load over an extended period | P3 | Run ~30–50 concurrent virtual users continuously for 2–4 hours | No memory leaks/response-time creep over time; worker/API containers remain stable (no restarts due to OOM) |

### 12.4 Spike Testing

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| PERF-10 | Sudden traffic spike (e.g. marketing campaign surge) | P2 | Jump from 10 to 300 concurrent users within 30 seconds, then back down | System absorbs the spike without crashing; auto-scaling or queueing kicks in; recovers to baseline response times post-spike |

### 12.5 Scalability Testing

| TC ID | Title | Priority | Test Steps | Expected Result |
|---|---|---|---|---|
| PERF-11 | Horizontal scalability of API containers | P3 | Incrementally scale API/worker container count under fixed increasing load | Throughput increases roughly linearly with added capacity; no shared-state bottleneck (e.g. DB connection pool exhaustion) observed prematurely |

---

## Summary Coverage Matrix

| Test Category | # Test Cases | Key Risk Areas Covered |
|---|---|---|
| Authentication & Session | 19 | Login/logout correctness, brute force, session fixation, redirect-after-logout bug class |
| Landing Page / Demo | 8 | First impression, conversion funnel, media playback |
| Rewrite / Assess | 13 | Core product value, file validation, data integrity of citations |
| Projects / Research Workflow | 16 | End-to-end research workflow across 5 workspace modules |
| Settings / Billing / Payments | 10 | Razorpay live payment correctness, FX conversion, failure handling |
| Admin Console | 8 | RBAC, pricing integrity, system status accuracy |
| Negative/Edge-Case Cross-Cutting | 7 | Security (XSS/JWT), concurrency, deep-linking |
| Usability | 6 | Accessibility, clarity of feedback |
| Compatibility | 7 | Cross-browser/cross-device |
| Security | 8 | AuthZ, payment integrity, data protection |
| Reliability | 3 | Resilience to partial failures |
| Performance (Load/Stress/Soak/Spike/Scalability) | 11 | Capacity planning, degradation behavior |
| **Total** | **116** | |

**Notes for execution:**
- Payment test cases (PAY-02 through PAY-10) should primarily be executed against a Razorpay **test-mode** key set in a staging environment before being spot-checked against live keys with the smallest possible real amount, to avoid unnecessary real transactions.
- Performance test cases require a dedicated load-testing tool (k6, JMeter, Locust, Artillery) and should **not** be run against the production environment without scheduling, given it is a live customer-facing system — prefer a staging/replica environment sized similarly to production.
- Security test cases (SEC-01 through SEC-08) overlap with what a dedicated penetration test would cover in more depth; treat this section as a baseline smoke check, not a substitute for a full security review.

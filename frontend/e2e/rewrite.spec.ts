import { expect, test } from "@playwright/test";

test("paste, follow job status, inspect changes and download on mobile (fixture API)", async ({ page }) => {
  page.setDefaultTimeout(8000);
  const author = { id: "fixture", full_name: "Test Author", role: "user", email: "author@example.org" };
  const original = "We recorded 3 mg [1].";
  const rewritten = "We measured 3 mg [1].";
  const job = {
    id: "example", title: "Test", filename: "pasted.txt", mode: "standard", word_count: 5,
    status: "done", stage: "done", models: [], progress: { done: 1, total: 1 },
    analysis: { profile: "scientific", inferred: false },
    quality: { score: 93, threshold: 72, models: ["groq:reviewer"], sections_checked: 1, sections_passed: 1 },
    sections: [{ index: 0, heading: "Text", status: "done", original, rewritten, verbatim: false, chunks: [],
      quality: { status: "ok", passed: true, score: 93, pass_votes: 1, reviewers: [{ provider: "groq", model: "reviewer" }] },
      assessment: { independent_review: true, overall_status: "unavailable", recommendations: [],
        dimensions: { readability: { status: "unavailable", issues: [], score: null } } },
    }],
  };
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/auth/providers")) return route.fulfill({ json: { google: { enabled: false } } });
    if (path.endsWith("/auth/login") || path.endsWith("/auth/refresh")) {
      return route.fulfill({ json: { access_token: "fixture", refresh_token: "fixture", expires_in: 3600 } });
    }
    if (path.endsWith("/auth/me")) return route.fulfill({ json: author });
    if (path.endsWith("/rewrite/jobs")) {
      expect(request.postData()).toContain(original);
      expect(request.postData()).toContain("scientific");
      return route.fulfill({ status: 201, json: { ...job, status: "queued", stage: "queued" } });
    }
    if (path.endsWith("/rewrite/jobs/example")) return route.fulfill({ json: job });
    if (path.endsWith("/download")) return route.fulfill({ body: rewritten, contentType: "text/plain" });
    if (path.endsWith("/usage")) return route.fulfill({ json: {
      plan: "test", status: "active", monthly_paid_token_quota: 10000, paid_tokens_used: 0,
      local_tokens_used: 0, cost_usd_period: 0, by_model: [],
    } });
    return route.fulfill({ status: 404, json: { detail: "No fixture for this route" } });
  });
  await page.goto("/login?next=/rewrite%3Fnew%3D1");
  await page.getByLabel("Email").fill(author.email);
  await page.getByLabel("Password", { exact: true }).fill("Synthetic-Only-123!");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/rewrite/);
  await page.getByLabel("Paste text").fill(original);
  await page.getByLabel("Writing profile").selectOption("scientific");
  await page.getByTestId("rewrite-start").click();
  await expect(page.getByText("2. Rewriting complete")).toBeVisible();
  await expect(page.getByTestId("rewrite-quality-0")).toContainText("Assessment incomplete");
  await expect(page.getByTestId("rewrite-quality-summary")).toContainText("0/1 editable sections passed all checks");
  await page.getByLabel("Highlight new wording").check();
  await expect(page.locator("mark")).toHaveText("measured");
  const download = page.waitForEvent("download");
  await page.getByTestId("rewrite-download-txt").first().click();
  expect((await download).suggestedFilename()).toMatch(/\.txt$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

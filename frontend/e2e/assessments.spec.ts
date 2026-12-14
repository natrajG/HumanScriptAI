import { expect, test } from "@playwright/test";

test("assess a saved version independently, navigate findings and export without changing the document", async ({ page, request }) => {
  test.setTimeout(90_000);
  page.setDefaultTimeout(15_000);
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  test.skip(!email || !password, "Set E2E_EMAIL and E2E_PASSWORD for an existing test account");
  const login = await request.post("/api/v1/auth/login", { data: { email, password } });
  expect(login.ok()).toBeTruthy();
  const { access_token: token } = await login.json();
  const headers = { Authorization: `Bearer ${token}` };
  const created = await request.post("/api/v1/projects", { headers, data: {
    title: `Assessment synthetic E2E ${Date.now()}`, domain: "Software testing",
    topic: "Synthetic fixture for assessment integration, not an authorship evaluation dataset.",
  } });
  expect(created.ok()).toBeTruthy();
  const project = await created.json();
  try {
    const sections = await (await request.get(`/api/v1/projects/${project.id}/sections`, { headers })).json();
    const section = sections[0];
    const text = (
      "In order to compare the synthetic observations, we used the same procedure for each condition. " +
      "The small sample restricts interpretation. Each observation should be checked against the recorded source. "
    ).repeat(12);
    expect((await request.patch(`/api/v1/sections/${section.id}`, {
      headers, data: { content_html: `<p>${text}</p>` },
    })).ok()).toBeTruthy();
    const versions = await (await request.get(`/api/v1/sections/${section.id}/versions`, { headers })).json();
    const version = versions[0];
    await request.patch(`/api/v1/sections/${section.id}`, {
      headers, data: { content_html: "<p>Latest manuscript content must remain unchanged.</p>" },
    });

    await page.goto("/login");
    await page.getByLabel("Email").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(password!);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await page.goto(`/projects/${project.id}/assessments?section=${section.id}`);
    await page.getByRole("combobox", { name: "Saved version", exact: true }).selectOption(version.id);
    await page.getByRole("button", { name: "Preview assessment input" }).click();
    await expect(page.getByText(`saved version ${version.version}`, { exact: false })).toBeVisible();
    await page.getByLabel(/I reviewed the extracted text/).check();
    await page.getByRole("button", { name: "Run selected assessments", exact: true }).click();
    await expect(page.getByText("Indicators: succeeded", { exact: true })).toBeVisible();
    await expect(page.getByText("Quality: succeeded", { exact: true })).toBeVisible();
    await expect(page.getByText("Indeterminate (experimental)", { exact: true })).toBeVisible();
    await expect(page.getByText(/No validated AI probability/)).toBeVisible();
    await page.getByRole("tab", { name: "Academic Quality", exact: true }).click();
    await expect(page.getByText(/Not assessed overall/)).toBeVisible();
    await page.getByRole("button", { name: /Show passage/ }).first().click();
    await expect(page.locator("mark").first()).toContainText("In order to");
    const downloaded = page.waitForEvent("download");
    await page.getByRole("button", { name: "PDF report" }).click();
    expect((await downloaded).suggestedFilename()).toMatch(/assessment-quality-.*\.pdf$/);

    const history = await (await request.get(`/api/v1/assessments/snapshots?project_id=${project.id}`, { headers })).json();
    expect(history).toHaveLength(1);
    expect(history[0].source.version).toBe(version.version);
    const jobs = await (await request.get(`/api/v1/assessments/snapshots/${history[0].id}/jobs`, { headers })).json();
    expect(jobs).toHaveLength(2);
    expect(jobs.every((j: { result: { content_hash: string } }) => j.result.content_hash === history[0].content_hash)).toBeTruthy();
    const current = await (await request.get(`/api/v1/sections/${section.id}`, { headers })).json();
    expect(current.content_text).toBe("Latest manuscript content must remain unchanged.");
    await page.getByRole("button", { name: "Re-run selected assessments", exact: true }).click();
    await expect(page.getByRole("combobox", { name: "Report run", exact: true })).toBeVisible();
    await page.screenshot({ path: test.info().outputPath("assessment-desktop.png") });
    await page.setViewportSize({ width: 390, height: 844 });
    const layout = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth,
      viewport: window.innerWidth,
      overflowing: Array.from(document.querySelectorAll("main *, header *")).filter(el =>
        el.getBoundingClientRect().right > window.innerWidth + 1).slice(0, 12).map(el => ({
          tag: el.tagName, classes: el.className, right: el.getBoundingClientRect().right,
        })),
    }));
    expect(layout.width, JSON.stringify(layout.overflowing)).toBeLessThanOrEqual(layout.viewport);
    await page.screenshot({ path: test.info().outputPath("assessment-mobile.png") });
  } finally {
    await request.delete(`/api/v1/projects/${project.id}`, { headers });
  }
});

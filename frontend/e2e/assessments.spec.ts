import { expect, test } from "@playwright/test";

test("inspect local overlap, exclude a source and download a separate rerun", async ({ page, request }) => {
  test.setTimeout(90_000);
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  test.skip(!email || !password, "Set E2E_EMAIL and E2E_PASSWORD for an existing test account");
  const login = await request.post("/api/v1/auth/login", { data: { email, password } });
  expect(login.ok()).toBeTruthy();
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const created = await request.post("/api/v1/projects", { headers, data: {
    title: `Local comparison ${Date.now()}`, domain: "Testing", topic: "Synthetic source overlap example.",
  } });
  expect(created.ok()).toBeTruthy();
  const { id } = await created.json();
  const project = `/api/v1/projects/${id}`;
  try {
    const words = "one two three four five six seven eight nine ten eleven twelve".split(" ");
    for (const [name, text] of [["first.txt", words.slice(0, 9).join(" ")], ["second.txt", words.slice(4).join(" ")]]) {
      expect((await request.post(`${project}/documents`, { headers, multipart: {
        file: { name, mimeType: "text/plain", buffer: Buffer.from(text) },
      } })).ok()).toBeTruthy();
    }
    await expect.poll(async () => {
      const docs = await (await request.get(`${project}/documents`, { headers })).json();
      return docs.filter((d: { status: string }) => d.status === "ready").length;
    }, { timeout: 30_000 }).toBe(2);
    const ready = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/providers"));
    await page.goto("/login");
    await ready;
    await page.getByLabel("Email").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(password!);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await page.goto(`/projects/${id}/assessments`);
    await page.getByLabel("Document text").fill(words.join(" "));
    await page.getByRole("button", { name: "Preview assessment input" }).click();
    const check = (name: string) => page.getByRole("checkbox", { name });
    await check("AI Writing Indicators").uncheck();
    await check("Academic Quality").uncheck();
    await check("Local similarity").check();
    await check("first.txt").check();
    await check("second.txt").check();
    const run = async (name: string) => {
      await check("I reviewed the extracted text").check();
      const submit = page.getByRole("button", { name, exact: true });
      await expect(submit).toBeDisabled();
      await check("I have permission").check();
      await submit.click();
    };
    await run("Run selected assessments");
    await expect(page.getByText("Local overlap: 100%")).toBeVisible();
    await page.getByRole("button", { name: /Show passage/ }).first().click();
    await expect(page.locator("mark")).toHaveCount(1);
    await check("second.txt").uncheck();
    await run("Re-run selected assessments");
    await expect(page.getByText("Local overlap: 75%")).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "JSON report" }).click();
    const stream = await (await download).createReadStream();
    const chunks = [];
    for await (const chunk of stream) chunks.push(chunk);
    const report = JSON.parse(Buffer.concat(chunks).toString());
    expect(report.result.matched_words).toBe(9);
    expect(report.configuration.comparison.excluded_documents).toHaveLength(1);
    await page.getByLabel("Report run").selectOption({ index: 1 });
    await expect(page.getByText("Local overlap: 100%")).toBeVisible();
  } finally {
    expect((await request.delete(project, { headers })).ok()).toBeTruthy();
  }
});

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

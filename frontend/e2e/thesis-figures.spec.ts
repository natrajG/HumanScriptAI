import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("create a local flow, inspect downloads, renumber figures and restore a pinned version", async ({ page, request }) => {
  test.setTimeout(90_000);
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  test.skip(!email || !password, "Set E2E_EMAIL and E2E_PASSWORD for a test account");
  const login = await request.post("/api/v1/auth/login", { data: { email, password } });
  expect(login.ok()).toBeTruthy();
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const created = await request.post("/api/v1/projects", { headers, data: {
    title: `Synthetic flow ${Date.now()}`, domain: "Software testing", paper_type: "thesis",
    topic: "Verify author-supplied illustrations in a synthetic manuscript.",
  } });
  expect(created.ok()).toBeTruthy();
  const { id } = await created.json();
  const project = `/api/v1/projects/${id}`;
  try {
    const sections: { id: string; number: string | null }[] =
      await (await request.get(`${project}/sections`, { headers })).json();
    const [first, second] = sections.filter(s => s.number);
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const caption = page.locator('.tiptap[contenteditable="true"] figcaption');
    const ready = page.waitForResponse(r => r.url().endsWith("/api/v1/auth/providers"));
    await page.goto("/login");
    await ready;
    await page.getByLabel("Email").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(password!);
    await button("Sign in").click();
    await expect(page).toHaveURL(/\/dashboard/);
    await page.goto(`/projects/${id}/write?section=${first.id}`);
    await button("Figures & tables").click();
    await button("Create diagram").click();
    await page.getByLabel(/Describe a flow/).fill("Collect -> Screen & review -> Compare");
    await button("Build diagram").click();
    await page.getByLabel("I verified the labels", { exact: false }).check();
    async function download(format: string) {
      const event = page.waitForEvent("download");
      await button(`Download ${format}`).click();
      return readFile(await (await event).path());
    }
    const svg = (await download("SVG")).toString();
    expect(svg).toContain("Screen &amp; review");
    const png = await download("PNG");
    expect(png.toString("ascii", 1, 4)).toBe("PNG");
    expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([1600, 900]);
    await page.getByLabel("Caption *").fill("Initial flow");
    await page.getByLabel("Alternative text *").fill("Screening before comparison");
    await page.getByLabel("Origin or source *").fill("Author");
    await button("Save version").click();
    async function place(action: string) {
      const saved = page.waitForResponse(r => r.request().method() === "PATCH" &&
        r.url().endsWith(`/sections/${first.id}`));
      await button(action).click();
      expect((await saved).ok()).toBeTruthy();
    }
    await place("Insert here");
    await expect(caption).toContainText("Initial flow");
    await button("Figures & tables").click();
    await page.getByRole("button", { name: /v1.*Initial flow/ }).click();
    await button("Edit as new version").click();
    await page.getByLabel("Step 1").fill("Gather");
    await page.getByLabel("Caption *").fill("Revised flow");
    await page.getByLabel(/I verified the labels/).check();
    await button("Save version").click();
    await place("Apply this version");
    const uploaded = await request.post(`${project}/assets`, { headers, multipart: {
      metadata: JSON.stringify({ kind: "figure", caption: "Other flow", alt: "Example", origin: "Author",
        permission: "Owned", approved: true }),
      file: { name: "example.png", mimeType: "image/png", buffer: png },
    } });
    expect(uploaded.ok()).toBeTruthy();
    const other = (await uploaded.json()).id;
    expect((await request.patch(`/api/v1/sections/${second.id}`, { headers, data: {
      content_html: `<figure data-asset="${other}"></figure>`,
    } })).ok()).toBeTruthy();
    await page.reload();
    await button("Actions for Introduction").click();
    await page.getByRole("menuitem", { name: "Move down" }).click();
    await expect(caption).toContainText("Figure 2 · v2: Revised flow");
    await button("History").click();
    await page.getByRole("dialog").getByRole("listitem").last().getByRole("button").click();
    await button("Restore").click();
    await page.getByRole("dialog", { name: /Restore version/ }).getByRole("button", { name: "Restore" }).click();
    await expect(caption).toContainText("Figure 2 · v1: Initial flow");
    const preview = await (await request.get(`${project}/preview`, { headers })).json();
    expect(preview.content).toMatch(/Figure 1: Other flow[\s\S]*Figure 2: Initial flow/);
    expect(preview.content).not.toContain("Revised flow");

    await page.goto(`/projects/${id}/export`);
    await page.getByText("Prepare a new package").click();
    await button("Preview package").click();
    await page.getByText("manuscript.docx · Markdown preview").click();
    const manuscript = page.locator("details").filter({ has: page.getByText("manuscript.docx · Markdown preview") })
      .locator("article");
    await expect(manuscript).toContainText("Figure 2: Initial flow");
    await expect(manuscript).not.toContainText("Revised flow");
    await expect(button("Freeze package")).toBeDisabled();
    await page.getByLabel(/I checked the selected material/).check();
    await button("Freeze package").click();
    await expect(page.getByText(/Matches current project/)).toBeVisible();
    const event = page.waitForEvent("download");
    await button("Download").click();
    const archive = await readFile(await (await event).path());
    expect(archive.subarray(0, 4)).toEqual(Buffer.from([80, 75, 3, 4]));
    for (const file of ["manuscript.docx", "references.bib", "checklist.json"]) {
      expect(archive.includes(file)).toBeTruthy();
    }
  } finally {
    expect((await request.delete(project, { headers })).ok()).toBeTruthy();
  }
});

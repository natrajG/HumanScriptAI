import { expect, test } from "@playwright/test";

/**
 * Smoke test against a running stack (frontend + API): register → create project → open the writing workspace.
 * Run with: E2E_BASE_URL=http://localhost:3000 npm run e2e
 */
test("register, create a project and open the writing workspace", async ({ page }) => {
  const stamp = Date.now();
  const email = `e2e-${stamp}@example.com`;
  const password = "Sm0keTest-Passw0rd";

  await page.goto("/register");
  await page.getByLabel("Full name").fill("E2E Researcher");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await page.goto("/projects/new");
  await page.getByLabel("Working title").fill(`Smoke test paper ${stamp}`);
  await page.getByLabel("Research domain").fill("Computer Science");
  await page.getByLabel("Topic & scope").fill("Evaluating retrieval-augmented generation for literature reviews.");

  const create = page.getByRole("button", { name: "Create project" });
  for (let i = 0; i < 8 && !(await create.isVisible()); i++) {
    await page.getByRole("button", { name: "Continue" }).click();
  }
  await create.click();
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/);
  const projectUrl = page.url();

  await page.goto(`${projectUrl}/write`);
  await expect(page.getByLabel("Section outline").or(page.getByText("No sections yet")).first()).toBeVisible();
});

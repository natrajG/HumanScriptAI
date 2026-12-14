import { expect, test, type Page } from "@playwright/test";

async function checkVisibleBrands(page: Page) {
  const brands = page.getByRole("img", { name: "HumanScriptAI", exact: true });
  await expect(brands.first()).toBeAttached();
  let visible = 0;
  for (const brand of await brands.all()) {
    if (!await brand.isVisible()) continue;
    visible++;
    const mark = brand.locator("img");
    await expect(mark).toHaveJSProperty("complete", true);
    expect(await mark.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
    await expect.poll(async () => (await brand.boundingBox())?.x ?? -1).toBeGreaterThanOrEqual(0);
    const bounds = await brand.boundingBox();
    expect(bounds).not.toBeNull();
    expect(bounds!.x).toBeGreaterThanOrEqual(0);
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    const markBounds = await mark.boundingBox();
    expect(markBounds!.width).toBe(markBounds!.height);
    expect(markBounds!.height).toBeGreaterThanOrEqual(28);
  }
  expect(visible).toBeGreaterThan(0);
  await expect(page.locator('img[src*="humanscriptai-full"]')).toHaveCount(0);
}

test("public pages use readable branding at mobile, tablet and desktop sizes in both themes", async ({ page }) => {
  test.setTimeout(120_000);
  await page.route("**/api/v1/auth/providers", route => route.fulfill({
    json: { google: { enabled: false } },
  }));
  for (const theme of ["light", "dark"]) {
    await page.addInitScript(value => localStorage.setItem("theme", value), theme);
    for (const width of [320, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      for (const route of ["/", "/login", "/register", "/demo", "/walkthrough"]) {
        await page.goto(route);
        await expect(page.locator("html")).toHaveClass(new RegExp(theme));
        await checkVisibleBrands(page);
        if (route === "/") {
          const header = page.locator("header");
          expect(await header.evaluate(el => el.scrollWidth)).toBeLessThanOrEqual(width);
          await expect(page.getByRole("link", { name: "Start free trial", exact: true })).toBeVisible();
          await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", "/brand/humanscriptai-mark.svg");
        }
      }
    }
    await page.screenshot({ path: test.info().outputPath(`branding-${theme}.png`) });
  }
});

test("app branding fits shared navigation, collapsed sidebar and mobile drawer", async ({ page }) => {
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  test.skip(!email || !password, "Set E2E_EMAIL and E2E_PASSWORD for an existing account");
  await page.goto("/login");
  await page.getByLabel("Email").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(password!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  for (const route of ["/dashboard", "/rewrite", "/assessments", "/projects", "/projects/new", "/settings"]) {
    await page.locator(`nav[aria-label="Main"] a[href="${route}"]`).click();
    await expect(page).toHaveURL(route);
    await checkVisibleBrands(page);
    const brand = page.locator("aside").first().getByRole("img", { name: "HumanScriptAI" });
    const sidebar = await page.locator("aside").first().boundingBox();
    const bounds = await brand.boundingBox();
    expect(bounds!.x + bounds!.width).toBeLessThanOrEqual(sidebar!.x + sidebar!.width);
  }
  await page.getByRole("button", { name: "Collapse sidebar", exact: true }).click();
  await expect(page.getByRole("button", { name: "Expand sidebar", exact: true })).toBeVisible();
  await checkVisibleBrands(page);
  await page.getByRole("button", { name: "Expand sidebar", exact: true }).click();
  for (const theme of ["light", "dark"]) {
    await page.evaluate(value => {
      document.documentElement.classList.remove("light", "dark");
      document.documentElement.classList.add(value);
    }, theme);
    for (const width of [320, 390, 768]) {
      await page.setViewportSize({ width, height: 844 });
      await checkVisibleBrands(page);
      const header = page.locator("header");
      expect(await header.evaluate(el => el.scrollWidth)).toBeLessThanOrEqual(await header.evaluate(el => el.clientWidth));
      if (width < 768) {
        await page.getByRole("button", { name: "Open navigation", exact: true }).click();
        await expect(page.getByRole("dialog")).toBeVisible();
        await checkVisibleBrands(page);
        await page.screenshot({ path: test.info().outputPath(`branding-drawer-${theme}-${width}.png`) });
        await page.keyboard.press("Escape");
        await expect(page.getByRole("dialog")).not.toBeVisible();
      }
    }
  }
});

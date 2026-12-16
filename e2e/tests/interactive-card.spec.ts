import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const password = process.env.E2E_SEED_PASSWORD ?? "";

async function loginGuest(page: Page) {
  await page.goto("/");
  await page.locator("input[type=email]").fill("guest@sf-helpdesk.test");
  await page.locator("input[type=password]").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("button", { name: "Chats", exact: true })).toBeVisible();
  await page.locator(".conv-row").filter({ hasText: "HelpDesk" }).first().click();
  await expect(page.locator(".dv-card").last()).toBeVisible({ timeout: 20_000 });
}

test("interactive knowledge card screenshot QA desktop and mobile", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await loginGuest(page);
  await page.locator(".dv-card").last().scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.resolve(__dirname, "../../docs/qa/playwright-card-desktop.png"), fullPage: false });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(page.getByRole("button", { name: "Chats", exact: true })).toBeVisible();
  await page.locator(".conv-row").filter({ hasText: "HelpDesk" }).first().click();
  await expect(page.locator(".dv-card").last()).toBeVisible({ timeout: 20_000 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.locator(".dv-card").last().scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.resolve(__dirname, "../../docs/qa/playwright-card-mobile.png"), fullPage: false });
});

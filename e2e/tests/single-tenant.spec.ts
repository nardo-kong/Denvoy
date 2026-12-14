import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "SingleTenant-GateA-pass";
const ADMIN_EMAIL = "admin@wmhotel.test";
const SEED_PASSWORD = process.env.E2E_SEED_PASSWORD ?? "";
const suffix = `${Date.now().toString(36)}${Math.floor(Math.random() * 999)}`;
const A_EMAIL = `alice.${suffix}@example.test`;
const B_EMAIL = `bob.${suffix}@example.test`;

test.skip(!SEED_PASSWORD, "E2E_SEED_PASSWORD is required");
test.skip(process.env.E2E_SINGLE_TENANT !== "true", "single-tenant staging only");

function tab(page: Page, name: string) {
  return page.locator(".tabbar").getByRole("button", { name, exact: true });
}

async function register(page: Page, email: string, name: string) {
  await page.goto("/");
  await page.getByRole("button", { name: "Create an account" }).click();
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await page.getByLabel("Display name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("New password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(tab(page, "Chats")).toBeVisible();
}

async function signIn(page: Page, email: string, password: string) {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(tab(page, "Chats")).toBeVisible();
}

test("self-registration, single workspace, admin grants and DM", async ({ browser }) => {
  const aCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const bCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const adminCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });

  const a = await aCtx.newPage();
  await register(a, A_EMAIL, "Alice Single");
  await tab(a, "Profile").click();
  await expect(a.getByLabel("Switch tenant")).toHaveCount(0);
  await expect(a.getByText("Platform", { exact: true })).toHaveCount(0);

  const b = await bCtx.newPage();
  await register(b, B_EMAIL, "Bob Single");

  const admin = await adminCtx.newPage();
  await signIn(admin, ADMIN_EMAIL, SEED_PASSWORD);
  await tab(admin, "Contacts").click();
  await admin.getByRole("button", { name: "Admin", exact: true }).click();
  await admin.locator(".admin-tabs").getByRole("button", { name: "Contacts", exact: true }).click();

  const grantSection = admin.locator("section", { hasText: "Grant a contact" });
  const selects = grantSection.locator("select");
  async function pick(who: string, index: number) {
    const select = selects.nth(index);
    await expect
      .poll(async () => (await select.locator("option").allTextContents()).some((t) => t.includes(who)))
      .toBe(true);
    const labels = await select.locator("option").allTextContents();
    await select.selectOption({ index: labels.findIndex((t) => t.includes(who)) });
  }
  await pick("Alice Single", 0);
  await pick("Bob Single", 1);
  await grantSection.getByRole("button", { name: "Allow them to chat" }).click();
  await expect(admin.getByText("Contact grant saved")).toBeVisible();

  await tab(a, "Contacts").click();
  const bRow = a.locator(".contact-row", { hasText: "Bob Single" });
  await expect(bRow).toBeVisible();
  await bRow.getByRole("button", { name: "Message" }).click();
  await a.locator(".composer textarea").fill("Hello from self-registration");
  await a.getByRole("button", { name: "Send" }).click();

  await tab(b, "Chats").click();
  await b.locator(".conv-row", { hasText: "Alice Single" }).click();
  await expect(b.locator(".bubble p", { hasText: "Hello from self-registration" })).toBeVisible();

  await a.setViewportSize({ width: 390, height: 844 });
  await a.waitForTimeout(300);
  await a.screenshot({ path: "../docs/qa/single-tenant-mobile.png", fullPage: false });
});

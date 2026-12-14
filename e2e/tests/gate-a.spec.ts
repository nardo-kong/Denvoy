import { expect, test, type BrowserContext, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_SEED_PASSWORD ?? "";
const OPERATOR_EMAIL = process.env.E2E_OPERATOR_EMAIL ?? "ops@example.com";
const suffix = `${Date.now()}`.slice(-7);
const TENANT_NAME = `Gate A ${suffix}`;
const TENANT_SLUG = `gate-a-${suffix}`;
const ADMIN_EMAIL = `admin-${suffix}@gate-a.test`;
const USER_A = `alice-${suffix}@gate-a.test`;
const USER_B = `bob-${suffix}@gate-a.test`;
const USER_C = `carol-${suffix}@gate-a.test`;

test.skip(!PASSWORD, "E2E_SEED_PASSWORD must be provided; tests never use demo data from the repository");

function tab(page: Page, name: string) {
  return page.locator(".tabbar").getByRole("button", { name, exact: true });
}

async function login(page: Page, email: string, password: string, expectChats = true) {
  await page.goto("/");
  await page.locator("input[type=email]").fill(email);
  await page.locator("input[type=password]").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  if (expectChats) {
    await expect(tab(page, "Chats")).toBeVisible();
  } else {
    await expect(page.getByText("Platform", { exact: true })).toBeVisible();
  }
}

async function redeem(page: Page, link: string, name: string) {
  await page.goto(link);
  await expect(page.getByText("Accept your invitation")).toBeVisible();
  await expect(page.locator(".invite-preview")).toBeVisible();
  await page.getByLabel("Display name").fill(name);
  await page.getByLabel("New password").fill(`GateA-${suffix}-pass`);
  await page.getByRole("button", { name: "Set password & sign in" }).click();
  await expect(tab(page, "Chats")).toBeVisible();
}

async function adminInvite(page: Page, email: string): Promise<string> {
  const section = page.locator("section", { hasText: "Invite a member" });
  const done = section.getByRole("button", { name: "Done" });
  if (await done.count()) await done.click();
  await section.locator('input[placeholder="email@example.com"]').fill(email);
  await section.getByRole("button", { name: "Create invitation" }).click();
  const code = section.locator(".secret-box code").first();
  await expect(code).toBeVisible();
  const token = (await code.textContent())!.trim();
  await done.click();
  return token;
}

test.skip(process.env.E2E_SINGLE_TENANT === "true", "legacy multi-tenant onboarding flow");

test("new accounts, contacts, direct chat and group chat through the UI", async ({ browser }) => {
  const operatorCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const adminCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const aCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const bCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const cCtx = await browser.newContext({ viewport: { width: 1400, height: 900 } });

  const operator = await operatorCtx.newPage();
  await login(operator, OPERATOR_EMAIL, PASSWORD, false);

  // Operator lands on the Platform page when they have no tenant membership.
  await operator.locator('input[placeholder="slug (lowercase, e.g. harbour-hotel)"]').fill(TENANT_SLUG);
  await operator.locator('input[placeholder="Organisation name"]').fill(TENANT_NAME);
  await operator.locator('input[placeholder="First admin email"]').fill(ADMIN_EMAIL);
  await operator.getByRole("button", { name: "Create organisation" }).click();
  const adminInviteLink = (await operator.locator(".secret-box code").first().textContent())!.trim();
  expect(adminInviteLink).toContain("?invite=");

  // Admin registers through the invitation UI.
  const admin = await adminCtx.newPage();
  await redeem(admin, adminInviteLink, "Tenant Admin");

  // Admin invites three ordinary users via the UI.
  await tab(admin, "Contacts").click();
  await admin.getByRole("button", { name: "Admin", exact: true }).click();
  const inviteA = await adminInvite(admin, USER_A);
  const inviteB = await adminInvite(admin, USER_B);
  const inviteC = await adminInvite(admin, USER_C);

  // Three independent browser contexts redeem their own invitations.
  const a = await aCtx.newPage();
  const b = await bCtx.newPage();
  const c = await cCtx.newPage();
  await redeem(a, inviteA, "User A");
  await redeem(b, inviteB, "User B");
  await redeem(c, inviteC, "User C");

  // Admin approves A<->B and A<->C through the Contacts tab (admin_only default).
  await admin.locator(".admin-tabs").getByRole("button", { name: "Contacts", exact: true }).click();
  const grantSection = admin.locator("section", { hasText: "Grant a contact" });
  const selects = grantSection.locator("select");

  async function pick(who: string, index: number) {
    const select = selects.nth(index);
    await expect
      .poll(async () => (await select.locator("option").allTextContents()).some((t) => t.includes(who)))
      .toBe(true);
    const labels = await select.locator("option").allTextContents();
    const optionIndex = labels.findIndex((t) => t.includes(who));
    await select.selectOption({ index: optionIndex });
  }

  await pick("User A", 0);
  await pick("User B", 1);
  await grantSection.getByRole("button", { name: "Allow them to chat" }).click();
  await expect(admin.getByText("Contact grant saved")).toBeVisible();
  await pick("User A", 0);
  await pick("User C", 1);
  await grantSection.getByRole("button", { name: "Allow them to chat" }).click();

  // A sees B as a contact and starts a direct conversation.
  await tab(a, "Contacts").click();
  const bRow = a.locator(".contact-row", { hasText: "User B" });
  await expect(bRow).toBeVisible();
  await bRow.getByRole("button", { name: "Message" }).click();
  await a.locator(".composer textarea").fill("Hello Bob, this is Alice");
  await a.getByRole("button", { name: "Send" }).click();
  await expect(a.locator(".bubble p", { hasText: "Hello Bob, this is Alice" })).toBeVisible();

  // B receives it in realtime, opens the chat and replies.
  await tab(b, "Chats").click();
  const convRow = b.locator(".conv-row", { hasText: "User A" });
  await expect(convRow).toBeVisible();
  await convRow.click();
  await expect(b.locator(".bubble p", { hasText: "Hello Bob, this is Alice" })).toBeVisible();
  await b.locator(".composer textarea").fill("Hi Alice, got it");
  await b.getByRole("button", { name: "Send" }).click();
  await expect(b.locator(".bubble p", { hasText: "Hi Alice, got it" })).toBeVisible();

  // A receives the reply without reloading and sees B's read cursor on their DM.
  await expect(a.locator(".bubble p", { hasText: "Hi Alice, got it" })).toBeVisible();
  await expect(a.locator(".read-flag")).toBeVisible();

  // A creates a group with B and C from the contacts picker.
  await tab(a, "Contacts").click();
  for (const name of ["User B", "User C"]) {
    const row = a.locator(".contact-row", { hasText: name });
    await row.locator('input[type=checkbox]').check();
  }
  await a.getByRole("button", { name: /Create a group \(2 selected\)/ }).click();
  await a.locator('input[placeholder="Group name"]').fill("Wedding Gate A");
  await a.getByRole("button", { name: "Create", exact: true }).click();
  await expect(a.locator(".conv-head-text strong")).toHaveText("Wedding Gate A");
  await a.locator(".composer textarea").fill("Welcome everyone");
  await a.getByRole("button", { name: "Send" }).click();

  // C, who was offline from the conversation, sees the group and the message.
  await tab(c, "Chats").click();
  const groupRow = c.locator(".conv-row", { hasText: "Wedding Gate A" });
  await expect(groupRow).toBeVisible();
  await groupRow.click();
  await expect(c.locator(".bubble p", { hasText: "Welcome everyone" })).toBeVisible();

  // Evidence screenshots across the responsive matrix.
  for (const [name, width, height] of [
    ["360", 360, 740],
    ["390", 390, 844],
    ["768", 768, 1024],
    ["1024", 1024, 768],
    ["1440", 1440, 900],
  ] as const) {
    await a.setViewportSize({ width, height });
    await a.waitForTimeout(300);
    await a.screenshot({ path: `../docs/qa/gate-a-${name}.png`, fullPage: false });
  }
  await a.setViewportSize({ width: 390, height: 844 });
  await a.screenshot({ path: "../docs/qa/gate-a-mobile.png", fullPage: false });
  await a.setViewportSize({ width: 1400, height: 900 });
  await a.screenshot({ path: "../docs/qa/gate-a-desktop.png", fullPage: false });

  await operatorCtx.close();
  await adminCtx.close();
  await aCtx.close();
  await bCtx.close();
  await cCtx.close();
});

test.skip(process.env.E2E_SINGLE_TENANT === "true", "legacy multi-tenant contact flow");

test("mutual contact invitation creates a contact without an admin grant", async ({ browser }) => {
  const slug = `mutual-${suffix}`;
  const adminEmail = `admin@${slug}.test`;
  const aEmail = `alice@${slug}.test`;
  const bEmail = `bob@${slug}.test`;

  const operatorCtx = await browser.newContext();
  const adminCtx = await browser.newContext();
  const aCtx = await browser.newContext();
  const bCtx = await browser.newContext();
  const operator = await operatorCtx.newPage();
  await login(operator, OPERATOR_EMAIL, PASSWORD, false);
  await operator.locator('input[placeholder="slug (lowercase, e.g. harbour-hotel)"]').fill(slug);
  await operator.locator('input[placeholder="Organisation name"]').fill("Mutual Contacts");
  await operator.locator('input[placeholder="First admin email"]').fill(adminEmail);
  await operator.getByRole("button", { name: "Create organisation" }).click();
  const adminInviteLink = (await operator.locator(".secret-box code").first().textContent())!.trim();

  const admin = await adminCtx.newPage();
  await redeem(admin, adminInviteLink, "Mutual Admin");
  await tab(admin, "Contacts").click();
  await admin.getByRole("button", { name: "Admin", exact: true }).click();
  const inviteA = await adminInvite(admin, aEmail);
  const inviteB = await adminInvite(admin, bEmail);

  // Set the policy before A/B register so their tenant state carries it.
  await admin.locator(".admin-tabs").getByRole("button", { name: "Contacts", exact: true }).click();
  const policy = admin.locator("section", { hasText: "Contact policy" }).locator("select");
  await policy.selectOption("mutual_invite");
  await expect(admin.getByText("Policy updated")).toBeVisible();

  const a = await aCtx.newPage();
  const b = await bCtx.newPage();
  await redeem(a, inviteA, "Alice Mutual");
  await redeem(b, inviteB, "Bob Mutual");

  await tab(a, "Contacts").click();
  await a.getByRole("button", { name: "Create a contact invitation" }).click();
  const contactLink = (await a.locator(".secret-box code").first().textContent())!.trim();
  const contactCode = new URL(contactLink).searchParams.get("contact")!;

  await tab(b, "Contacts").click();
  await b.locator('input[placeholder="Or paste a contact invitation code"]').fill(contactCode);
  await b.getByRole("button", { name: "Redeem", exact: true }).click();

  await expect(a.locator(".contact-row", { hasText: "Bob Mutual" })).toBeVisible();
  await a.getByRole("button", { name: "Accept", exact: true }).click();
  const bRow = a.locator(".contact-row", { hasText: "Bob Mutual" });
  await expect(bRow).toBeVisible();
  await bRow.getByRole("button", { name: "Message" }).click();
  await a.locator(".composer textarea").fill("Mutual hello");
  await a.getByRole("button", { name: "Send" }).click();
  await tab(b, "Chats").click();
  await b.locator(".conv-row", { hasText: "Alice Mutual" }).click();
  await expect(b.locator(".bubble p", { hasText: "Mutual hello" })).toBeVisible();
});

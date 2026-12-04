const { expect, test } = require("./fixtures");
const { configureCampKioskAccess, openKiosk } = require("./kioskAccess");

async function setupFirstAdmin(page) {
  await page.goto("/setup/");
  if (page.url().includes("/login/")) {
    await page.locator("#id_username").fill("admin");
    await page.locator("#id_password").fill("strong-test-pass-123");
    await page.getByRole("button", { name: "Anmelden", exact: true }).click();
    await expect(page).toHaveURL(/\/camps\/$/);
    return;
  }
  await page.locator("#id_username").fill("admin");
  await page.locator("#id_email").fill("admin@example.test");
  await page.locator("#id_password1").fill("strong-test-pass-123");
  await page.locator("#id_password2").fill("strong-test-pass-123");
  await page.getByRole("button", { name: "Admin anlegen" }).click();
  await expect(page).toHaveURL(/\/camps\/$/);
}

async function createCampAndParticipant(page) {
  const start = new Date();
  const end = new Date(start);
  end.setDate(end.getDate() + 2);
  const dateValue = (date) => {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  };
  await page.goto("/camps/");
  await page.getByRole("link", { name: "Lager anlegen" }).click();
  await page.getByLabel("Name").fill(`Rechtliches ${Date.now()}`);
  await page.getByLabel("Jahr").fill(String(start.getFullYear()));
  await page.getByLabel("Beginn").fill(dateValue(start));
  await page.locator("#id_ends_on").fill(dateValue(end));
  await page.getByRole("button", { name: "Speichern" }).click();
  await configureCampKioskAccess(page);

  await page.getByRole("link", { name: "Teilnehmer anlegen" }).click();
  await page.getByLabel("Vorname").fill("Rechtliches");
  await page.getByLabel("Nachname").fill("Testkonto");
  await page.getByRole("button", { name: "Speichern" }).click();
  await page.locator(".participant-more-actions > summary").click();
  await page.getByRole("link", { name: "PIN setzen", exact: true }).click();
  await page.getByLabel("Neue PIN").fill("2468");
  await page.getByRole("button", { name: "Speichern", exact: true }).click();
}

test.use({ serviceWorkers: "block" });

test("global admin edits escaped legal pages and gets an explicit template action", async ({ page }, testInfo) => {
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await setupFirstAdmin(page);
  await page.goto("/settings/legal/");

  await expect(page.getByRole("heading", { name: "Impressum und Datenschutz" })).toBeVisible();
  await expect(page.getByText(/Die Beispiele sind vollständig formuliert/i)).toBeVisible();
  await expect(page.locator(".site-footer")).toContainText("Built with love by Jan Sellerbeck 🦫");
  await expect(page.locator(".site-footer").getByRole("link", { name: "Impressum" })).toHaveAttribute(
    "href",
    "/legal/impressum/",
  );
  await expect(page.locator(".site-footer").getByRole("link", { name: "Datenschutz" })).toHaveAttribute(
    "href",
    "/legal/datenschutz/",
  );

  const imprintField = page.locator("#id_imprint_text");
  const imprintPreview = page.locator('[data-legal-preview="imprint"]');
  const privacyField = page.locator("#id_privacy_text");
  await page.getByRole("button", { name: "Impressum-Beispiel übernehmen" }).click();
  await expect(imprintField).toHaveValue(/\[Vor- und Nachname des Anbieters\]/);
  await expect(imprintPreview).toContainText("Angaben gemäß § 5 DDG");
  await page.getByRole("button", { name: "Datenschutz-Beispiel übernehmen" }).click();
  await expect(privacyField).toHaveValue(/\[Vor- und Nachname des Verantwortlichen\]/);
  await expect(privacyField).toHaveValue(/Art. 6 Abs. 1 lit. b DSGVO/);
  await expect(page.locator('[data-legal-preview="privacy"]')).toContainText("Browser-Speicher und installierbare Web-App");
  await testInfo.attach("legal-editor-desktop.png", {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  await imprintField.fill("Beispielzeile\n<script>window.injected = true</script>");
  await expect(imprintPreview).toHaveText("Beispielzeile\n<script>window.injected = true</script>");
  await expect(imprintPreview.locator("script")).toHaveCount(0);
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Impressum-Beispiel übernehmen" }).click();
  await expect(imprintField).toHaveValue(/\[Vor- und Nachname des Anbieters\]/);
  await expect(imprintPreview).toContainText("[Anschrift: Straße und Hausnummer]");
  await imprintField.fill("Testinhalt\n<script>alert('sicher')</script>");
  await page.getByRole("button", { name: "Rechtstexte speichern und veröffentlichen" }).click();
  await expect(page.getByText("Impressum und Datenschutzhinweise wurden gespeichert.")).toBeVisible();
  await expect(page.getByText(/Zuletzt geändert:/)).toBeVisible();

  await page.goto("/legal/impressum/");
  const legalText = page.locator(".legal-page-text");
  await expect(legalText).toHaveText("Testinhalt\n<script>alert('sicher')</script>");
  await expect(legalText.locator("script")).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/legal/datenschutz/");
  await expect(page.locator(".legal-page-text")).toContainText("Fliegerlager-App");
  await testInfo.attach("legal-page-mobile.png", {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/settings/legal/");
  const globalMenu = page.locator(".admin-global-menu");
  if (!(await globalMenu.evaluate((details) => details.open))) {
    await globalMenu.locator(":scope > summary").click();
  }
  const legalMenu = globalMenu.locator(".admin-legal-menu");
  if (!(await legalMenu.evaluate((details) => details.open))) {
    await legalMenu.locator(":scope > summary").click();
  }
  await expect(globalMenu.getByRole("link", { name: "Impressum", exact: true })).toBeVisible();
  await expect(globalMenu.getByRole("link", { name: "Datenschutz", exact: true })).toBeVisible();
  const layout = await page.evaluate(() => ({
    viewportWidth: innerWidth,
    documentWidth: document.documentElement.scrollWidth,
    footerWidth: document.querySelector(".site-footer").scrollWidth,
  }));
  expect(layout.documentWidth - layout.viewportWidth).toBeLessThanOrEqual(1);
  expect(layout.footerWidth).toBeLessThanOrEqual(layout.viewportWidth);
  expect(pageErrors).toEqual([]);
});

test("private and central kiosk menus link to the same protected legal pages", async ({ page }) => {
  await setupFirstAdmin(page);
  await page.goto("/settings/legal/");
  await page.locator("#id_imprint_text").fill("Gemeinsamer globaler Rechtstext");
  await page.locator("#id_privacy_text").fill("Gemeinsame Datenschutzhinweise");
  await page.getByRole("button", { name: "Rechtstexte speichern und veröffentlichen" }).click();
  await createCampAndParticipant(page);

  await openKiosk(page, "/kiosk/login/");
  await page.getByLabel("Teilnehmer").selectOption({ label: "Rechtliches Testkonto" });
  await page.getByLabel("PIN:", { exact: true }).fill("2468");
  await page.getByRole("button", { name: "Anmelden", exact: true }).click();
  await expect(page).toHaveURL(/\/kiosk\/$/);
  await expect(page.locator(".site-footer")).toContainText("Built with love by Jan Sellerbeck 🦫");
  await expect(page.locator(".site-footer").getByRole("link", { name: "Impressum" })).toHaveAttribute(
    "href",
    "/kiosk/legal/impressum/",
  );

  const openKioskMenu = page.getByRole("button", { name: /Weitere Bereiche öffnen/ }).or(
    page.locator(".kiosk-mobile-bottom-nav").getByRole("link", { name: "Mehr" }),
  );
  const menu = page.locator("dialog#kiosk-menu-dialog");
  for (const viewport of [{ width: 1280, height: 900 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport);
    await page.goto("/kiosk/");
    await openKioskMenu.click();
    await expect(menu.getByRole("link", { name: "Impressum", exact: true })).toBeVisible();
    await expect(menu.getByRole("link", { name: "Datenschutz", exact: true })).toBeVisible();
    await menu.getByRole("link", { name: "Impressum", exact: true }).click();
    await expect(page).toHaveURL(/\/kiosk\/legal\/impressum\/$/);
    await expect(page.locator(".legal-page-text")).toHaveText("Gemeinsamer globaler Rechtstext");
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/kiosk/");
  await expect(page.locator(".kiosk-mobile-bottom-nav")).toBeVisible();
  await expect(page.locator(".kiosk-site-footer")).toHaveClass(/kiosk-site-footer--mobile-nav/);
  const footerLinks = page.locator(".kiosk-site-footer nav a");
  await expect(footerLinks).toHaveCount(2);
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  const footerHitTargets = await footerLinks.evaluateAll((links) => {
    const bottomNav = document.querySelector(".kiosk-mobile-bottom-nav").getBoundingClientRect();
    return links.map((link) => {
      const rect = link.getBoundingClientRect();
      const target = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
      return {
        clickable: target === link || link.contains(target),
        aboveBottomNav: rect.bottom <= bottomNav.top,
      };
    });
  });
  expect(footerHitTargets).toEqual([
    { clickable: true, aboveBottomNav: true },
    { clickable: true, aboveBottomNav: true },
  ]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  const privacyLink = footerLinks.nth(1);
  const privacyBox = await privacyLink.boundingBox();
  await page.mouse.click(privacyBox.x + privacyBox.width / 2, privacyBox.y + privacyBox.height / 2);
  await expect(page).toHaveURL(/\/kiosk\/legal\/datenschutz\/$/);

  await page.setViewportSize({ width: 1280, height: 900 });
  await openKiosk(page, "/central/kiosk/login/");
  await page.getByLabel("Teilnehmer").selectOption({ label: "Rechtliches Testkonto" });
  await page.getByLabel("PIN:", { exact: true }).fill("2468");
  await page.getByRole("button", { name: "Anmelden", exact: true }).click();
  await expect(page).toHaveURL(/\/central\/kiosk\/$/);
  await page.getByRole("button", { name: "Weitere Bereiche öffnen" }).click();
  const centralMenu = page.locator("dialog#kiosk-menu-dialog");
  await expect(centralMenu.getByRole("link", { name: "Impressum", exact: true })).toHaveAttribute(
    "href",
    "/central/kiosk/legal/impressum/",
  );
  await expect(centralMenu.getByRole("link", { name: "Datenschutz", exact: true })).toHaveAttribute(
    "href",
    "/central/kiosk/legal/datenschutz/",
  );
  await centralMenu.getByRole("link", { name: "Datenschutz", exact: true }).click();
  await expect(page.locator(".legal-page-text")).toHaveText("Gemeinsame Datenschutzhinweise");
  await expect(page.locator(".site-footer").getByRole("link", { name: "Datenschutz" })).toHaveAttribute(
    "href",
    "/central/kiosk/legal/datenschutz/",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator(".site-footer").getByRole("link", { name: "Datenschutz" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});

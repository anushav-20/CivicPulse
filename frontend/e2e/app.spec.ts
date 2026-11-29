import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("Password123!");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
}

test("public visitor explores a district and adds it to a comparison", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "CO-HD-01" }).click();
  await expect(page.getByRole("heading", { name: "Colorado House District 1" })).toBeVisible();
  await expect(page.locator("dt", { hasText: "Energy Burden Pct" })).toHaveCount(0);
  await page.getByRole("button", { name: "Add to compare" }).click();
  await page.getByRole("button", { name: "WY-HD-02" }).click();
  await page.getByRole("button", { name: "Add to compare" }).click();
  await page.getByRole("link", { name: /Compare \(2\)/ }).click();
  await expect(page.getByText("Comparing 2 districts")).toBeVisible();
});

test("bill search filters and detail page", async ({ page }) => {
  await page.goto("/bills");
  await page.getByLabel("State").selectOption("CO");
  await expect(page.getByRole("link", { name: /^CO / }).first()).toBeVisible();
  await page.getByRole("link", { name: /^CO / }).first().click();
  await expect(page.getByRole("heading", { name: "Timeline" })).toBeVisible();
  await expect(page.getByText("Sign in to track this bill")).toBeVisible();
});

test("analyst sees advanced data; admin sees data management", async ({ page }) => {
  await signIn(page, "analyst@civicpulse.dev");
  await expect(page.getByText("Advanced datasets (policy analysts)")).toBeVisible();
  await expect(page.getByText("Import data (CSV)")).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, "admin@civicpulse.dev");
  await expect(page.getByText("Import data (CSV)")).toBeVisible();
});

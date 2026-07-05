import { expect, test } from "@playwright/test";

test.describe("Authentication gate", () => {
  test("redirects unauthenticated users to the login page", async ({ page }) => {
    await page.goto("/");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("tab", { name: /sign in/i })).toBeVisible();
  });

  test("shows validation errors for empty login", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: /^sign in$/i }).click();
    await expect(page.getByText(/email is required/i)).toBeVisible();
  });

  test("supports switching to the register tab", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("tab", { name: /create account/i }).click();
    await expect(page.getByRole("button", { name: /create account/i })).toBeVisible();
  });
});

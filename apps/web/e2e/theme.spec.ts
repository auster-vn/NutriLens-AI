import { expect, test } from "@playwright/test";

test("appearance follows the system until the user chooses a persistent override", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  const body = page.locator("body");
  const appearance = page.getByRole("group", { name: "Giao diện" });
  const light = "rgb(250, 248, 244)";
  const dark = "rgb(36, 35, 33)";
  await expect(body).toHaveCSS("background-color", dark);
  await appearance.getByRole("button", { name: "Sáng", exact: true }).click();
  await expect(body).toHaveCSS("background-color", light);
  await page.reload();
  await expect(body).toHaveCSS("background-color", light);
  await page.getByRole("link", { name: "Quét mã vạch", exact: true }).click();
  await expect(appearance.getByRole("button", { name: "Sáng", exact: true })).toHaveAttribute("aria-pressed", "true");
  await appearance.getByRole("button", { name: "Theo hệ thống" }).click();
  await expect(body).toHaveCSS("background-color", dark);
  await page.emulateMedia({ colorScheme: "light" });
  await expect(body).toHaveCSS("background-color", light);
  await page.setViewportSize({ width: 390, height: 844 });
  await appearance.getByRole("button", { name: "Tối", exact: true }).click();
  await expect(body).toHaveCSS("background-color", dark);
  await page.reload();
  await expect(body).toHaveCSS("background-color", dark);
});

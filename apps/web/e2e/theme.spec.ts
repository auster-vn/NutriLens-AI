import { expect, test } from "@playwright/test";

test("light and dark are the only choices and manual selection persists", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  // A returning visitor may still have the previous system preference.
  await page.addInitScript(() => {
    if (!localStorage.getItem("nutrilens-theme")) localStorage.setItem("nutrilens-theme", "system");
  });
  await page.goto("/");
  const body = page.locator("body");
  const appearance = page.getByRole("group", { name: "Giao diện" });
  const light = "rgb(250, 249, 245)";
  const dark = "rgb(38, 38, 36)";
  await expect(appearance.getByRole("button")).toHaveCount(2);
  await expect(appearance.getByRole("button", { name: "Tối", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(body).toHaveCSS("background-color", dark);
  await appearance.getByRole("button", { name: "Sáng", exact: true }).click();
  await expect(body).toHaveCSS("background-color", light);
  await page.reload();
  await expect(body).toHaveCSS("background-color", light);
  await page.getByRole("link", { name: "Quét mã vạch", exact: true }).click();
  await expect(appearance.getByRole("button", { name: "Sáng", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.setViewportSize({ width: 390, height: 844 });
  await appearance.getByRole("button", { name: "Tối", exact: true }).click();
  await expect(body).toHaveCSS("background-color", dark);
  await page.reload();
  await expect(body).toHaveCSS("background-color", dark);
});

test("a guest can ask from home, read sources and start again on a small phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/");
  const input = page.getByLabel("Câu hỏi của bạn");
  const send = page.getByRole("button", { name: "Gửi câu hỏi" });
  await expect(send).toBeDisabled();
  await expect(page.getByRole("link", { name: "So sánh nhãn", exact: true })).toHaveAttribute("href", "/compare");
  await input.fill("Một tô phở bò bao nhiêu calo?");
  await input.press("Shift+Enter");
  await expect(input).toHaveValue("Một tô phở bò bao nhiêu calo?\n");
  await send.click();
  await expect(page.locator(".assistant .answer-sources a")).toHaveCount(2);
  await expect(page).toHaveURL(/\/$/);
  await page.getByRole("button", { name: "Tra cứu mới" }).click();
  await expect(page.locator(".assistant")).toHaveCount(0);
  await expect(input).toBeFocused();
  await expect(input).toHaveValue("");
  await expect(page.getByRole("button", { name: "Mở tài khoản mẫu" })).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

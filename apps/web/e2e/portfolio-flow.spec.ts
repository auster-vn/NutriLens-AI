import { expect, test } from "@playwright/test";

test("demo user completes a personalized nutrition workflow", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Mở tài khoản mẫu" }).click();
  await expect(page.getByRole("heading", { name: /Chào lại/ })).toBeVisible();

  await page.getByRole("link", { name: "Hồ sơ" }).click();
  await page.getByLabel("Mục tiêu dinh dưỡng").selectOption("high_protein");
  await page.getByRole("button", { name: "Lưu vào hồ sơ" }).click();
  await expect(page.getByText("Đã lưu hồ sơ", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Chat AI" }).click();
  await page.getByLabel("Câu hỏi của bạn").fill("Protein trên nhãn dinh dưỡng có ý nghĩa gì?");
  await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
  await expect(page.getByRole("heading", { name: "Nguồn trích dẫn" })).toBeVisible();
  await expect(page.getByText("Chất đạm (protein) trên nhãn thực phẩm", { exact: true }).first()).toBeVisible();
});

test("featured food opens a cited answer with expandable passages", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("link", { name: "Tra cứu diếp cá trong chat" }).click();
  const answer = page.locator(".assistant");
  await expect(answer.locator(".answer-text")).toContainText("Houttuynia cordata");
  await expect(answer.locator(".answer-sources a")).toHaveCount(2);
  await expect(answer.locator('a[href$="#page=173"]')).toBeVisible();
  const excerpt = answer.locator("blockquote").first();
  await expect(excerpt).toBeHidden();
  await answer.getByRole("link", { name: "Xem nguồn 1" }).click();
  await answer.getByText("Đọc đoạn trích").first().click();
  await expect(excerpt).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

import { expect, test } from "@playwright/test";
import { resolve } from "node:path";

test("a queued label survives reload and confirms against the scanned barcode", async ({ page }) => {
  const barcode = "4006381333931";
  let confirmed = false;
  let uploads = 0;
  let finished = false;
  await page.route("**/api/products/scan", async (route) => {
    expect(route.request().postDataJSON().barcode).toBe(barcode);
    if (!confirmed) {
      await route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "Product not found." }) });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        product: { barcode, name: "Sữa yến mạch", brand: "Test", categories: [], allergens: ["milk"], additives: [], nutriments: { proteins_100g: 4 }, source: "package_ocr_private" },
        score: { score: 65, label: "Khá", risk_level: "low", warnings: [], good_points: [], missing_data: [], disclaimer: "Test" },
      }),
    });
  });
  await page.route("**/api/products/label-jobs", async (route) => {
    uploads++;
    await route.fulfill({ status: 202, json: { id: "job-1", status: "queued" } });
  });
  await page.route("**/api/products/label-jobs/job-1", async (route) => {
    const result = { id: "extract-1", barcode, status: "needs_review", raw_text: "Thành phần: yến mạch, sữa", ingredients_text: "yến mạch, sữa", allergens: ["milk"], additives: [], nutriments: {}, fields: { proteins_100g: { raw_value: "4 g", basis: "100g", requires_review: true, suggested_value: 4 } }, confidence: 0.88, validation_issues: [], ocr_provider: "tesseract", extractor_version: "document-ai-v3" };
    await route.fulfill({ json: finished ? { status: "succeeded", result } : { status: "running" } });
  });
  await page.route("**/api/products/label-extractions/extract-1/confirm", async (route) => {
    expect(route.request().postDataJSON().nutriments).toEqual({ proteins_100g: 4 });
    expect(route.request().postDataJSON().reviewed_fields).toEqual(["proteins_100g"]);
    confirmed = true;
    await route.fulfill({ json: { barcode, name: "Sữa yến mạch", categories: [], allergens: ["milk"], additives: [], nutriments: {}, source: "package_ocr_private" } });
  });

  await page.goto("/scan");
  await page.getByLabel("Mã vạch", { exact: true }).fill(barcode);
  await page.getByRole("button", { name: "Tra cứu" }).click();
  await expect(page.getByRole("heading", { name: "Đọc thành phần từ nhãn bao bì" })).toBeVisible();
  await page.locator('.label-recovery input[type="file"]').setInputFiles(resolve(process.cwd(), "e2e/fixtures/gs1-digital-link.png"));
  await expect(page.getByRole("status").filter({ hasText: "Đang đọc nội dung" })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Mã vạch", { exact: true })).toHaveValue(barcode);
  await expect(page.getByRole("status").filter({ hasText: "Đang đọc nội dung" })).toBeVisible();
  finished = true;
  await expect(page.getByText("Độ tin cậy 88%")).toBeVisible();
  await expect(page.getByRole("spinbutton", { name: /Protein/ })).toHaveValue("");
  await page.getByLabel("Đã đối chiếu số, đơn vị và khẩu phần").check();
  await expect(page.getByRole("spinbutton", { name: /Protein/ })).toHaveValue("4");
  await page.getByLabel("Tên sản phẩm *").fill("Sữa yến mạch");
  await page.getByLabel("Thương hiệu").fill("Test");
  await page.reload();
  await expect(page.getByLabel("Tên sản phẩm *")).toHaveValue("Sữa yến mạch");
  await expect(page.getByLabel("Thương hiệu")).toHaveValue("Test");
  await expect(page.getByLabel("Đã đối chiếu số, đơn vị và khẩu phần")).toBeChecked();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Tải bản sao nhãn" }).click();
  expect((await download).suggestedFilename()).toBe("NutriLens-" + barcode + "-nhan.json");
  await page.getByRole("button", { name: "Xác nhận dữ liệu sản phẩm" }).click();
  await expect(page.getByRole("heading", { name: "Sữa yến mạch" })).toBeVisible();
  await page.reload();
  await expect(page.locator(".label-recovery")).toHaveCount(0);
  expect(uploads).toBe(1);
});

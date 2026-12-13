import { expect, test, type Page } from "@playwright/test";

async function signedIn(page: Page) {
  await page.route("**/api/auth/me", (route) =>
    route.fulfill({ json: { id: "sample", display_name: "Tài khoản mẫu", role: "user", is_active: true } }),
  );
}

test("scan B keeps both label versions and the goal until a barcode is edited", async ({ page }) => {
  const first = "4006381333931",
    second = "3017620422003";
  const va = "a".repeat(64),
    vb = "b".repeat(64);
  const item = (barcode: string, version_id: string, name: string, protein: number) => ({
    product: {
      barcode,
      version_id,
      name,
      nutriments: { proteins_100ml: protein },
      allergens: [],
      additives: [],
      source: "open_food_facts",
    },
    score: { warnings: [], good_points: [], missing_data: [] },
  });
  const a = item(first, va, "Nhãn thứ nhất", 3),
    b = item(second, vb, "Nhãn thứ hai", 4);
  const payloads: unknown[] = [];
  await page.setViewportSize({ width: 360, height: 760 });
  await page.route("**/api/products/scan", (r) => r.fulfill({ json: b }));
  await page.route("**/api/products/compare", (r) => {
    payloads.push(r.request().postDataJSON());
    return r.fulfill({
      json: {
        product_a: a,
        product_b: b,
        recommendation: "Đối chiếu trên cùng 100 ml.",
        dimensions: [
          { key: "sugars_100ml", label: "Đường (g/100 ml)", a: 2, b: 3 },
          { key: "proteins_100ml", label: "Đạm (g/100 ml)", a: 3, b: 4 },
        ],
      },
    });
  });
  await page.goto(`/compare?barcode=${first}&version=${va}`);
  const goal = page.getByLabel("Ưu tiên");
  const codeA = page.getByLabel("Mã vạch A"),
    codeB = page.getByLabel("Mã vạch B");
  await expect(codeA).toHaveValue(first);
  await goal.selectOption("high_protein");
  await page.getByRole("link", { name: "Quét mã B" }).click();
  await expect(page.getByRole("heading", { name: "Quét mã B" })).toBeVisible();
  await page.getByLabel("Mã vạch", { exact: true }).fill(second);
  await page.getByRole("button", { name: "Tra cứu", exact: true }).click();
  await page.getByRole("link", { name: "Dùng làm nhãn B" }).click();
  await expect(codeB).toHaveValue(second);
  await expect(codeA).toHaveValue(first);
  await expect(goal).toHaveValue("high_protein");
  const compare = page.getByRole("button", { name: "So sánh", exact: true });
  await compare.click();
  await expect(page.getByRole("rowheader").first()).toHaveText("Đạm (g/100 ml)");
  await expect(page.getByRole("link", { name: "Hỏi về nhãn B" })).toHaveAttribute(
    "href",
    `/chat?barcode=${second}&version=${vb}`,
  );
  expect(payloads[0]).toMatchObject({
    barcode_a: first,
    barcode_b: second,
    version_a: va,
    version_b: vb,
    user_profile: { goal: "high_protein" },
  });
  await codeB.fill("5901234123457");
  await expect(page.getByRole("table")).toHaveCount(0);
  await compare.click();
  await expect.poll(() => payloads.length).toBe(2);
  expect(payloads[1]).toMatchObject({ barcode_b: "5901234123457", version_a: va, version_b: null });
});

test("pantry deletion can be cancelled by keyboard and must be confirmed", async ({ page }) => {
  await signedIn(page);
  await page.setViewportSize({ width: 320, height: 640 });
  const item = {
    id: "one",
    barcode: "4006381333931",
    product_name: "Yến mạch hạt điều",
    quantity: 2,
    unit: "pack",
    expiry_date: "2027-01-12",
    storage_location: "fridge",
    expiry_status: "ok",
  };
  let deletes = 0;
  await page.route("**/api/pantry", (r) => r.fulfill({ json: [item] }));
  await page.route("**/api/pantry/one", (r) => {
    expect(r.request().method()).toBe("DELETE");
    deletes++;
    return r.fulfill({ status: 204 });
  });
  await page.goto("/pantry");
  const trigger = page.getByRole("button", { name: /Xóa Yến mạch/ });
  await trigger.click();
  const keep = page.getByRole("button", { name: "Giữ lại" });
  await expect(keep).toBeFocused();
  await keep.press("Escape");
  await expect(trigger).toBeFocused();
  expect(deletes).toBe(0);
  await trigger.click();
  const remove = page.getByRole("button", { name: "Xác nhận xóa" });
  await expect(remove).toBeVisible();
  expect(await remove.evaluate((el) => el.getBoundingClientRect().right <= innerWidth)).toBe(true);
  await remove.click();
  await expect(page.getByText(/Tủ đồ đang trống/)).toBeVisible();
  expect(deletes).toBe(1);
});

test("profile retains comma-separated entries, a custom diet and edits after a failed save", async ({
  page,
}) => {
  await signedIn(page);
  const saved: unknown[] = [];
  await page.route("**/api/profile", (r) => {
    if (r.request().method() === "GET")
      return r.fulfill({ json: { goal: "general", allergies: [], disliked_ingredients: [] } });
    const data = r.request().postDataJSON();
    saved.push(data);
    return saved.length === 1 ? r.fulfill({ status: 503, json: {} }) : r.fulfill({ json: data });
  });
  await page.goto("/profile");
  const allergies = page.getByLabel("Dị ứng");
  await allergies.pressSequentially("milk, eggs, ");
  await page.getByLabel("Nguyên liệu không thích").fill("ớt, hành");
  await page.getByRole("combobox", { name: "Chế độ ăn", exact: true }).selectOption("other");
  await page.getByLabel("Chế độ ăn khác").fill("Thực đơn riêng");
  const save = page.getByRole("button", { name: "Lưu vào hồ sơ" });
  await save.click();
  await expect(page.locator("p.error")).toBeVisible();
  await expect(allergies).toHaveValue("milk, eggs, ");
  await save.click();
  await expect(page.getByText("Đã lưu hồ sơ", { exact: true })).toBeVisible();
  expect(saved[1]).toMatchObject({
    allergies: ["milk", "eggs"],
    disliked_ingredients: ["ớt", "hành"],
    diet: "Thực đơn riêng",
  });
});

test("a generated plan fits a phone, receives focus and clears on edit", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/");
  await page.getByRole("button", { name: "Mở tài khoản mẫu" }).click();
  await expect(page.getByRole("heading", { name: /Chào lại/ })).toBeVisible();
  await page.goto("/meal-planner");
  await page.getByRole("button", { name: "Tạo thực đơn" }).click();
  const heading = page.getByRole("heading", { name: "Ước tính cho 3 ngày" });
  await expect(heading).toBeFocused();
  await expect(page.locator(".meal-day")).toHaveCount(3);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByLabel("Số ngày").fill("2");
  await expect(heading).toHaveCount(0);
  await expect(page.locator(".meal-day")).toHaveCount(0);
});

test("a slow comparison page hydrates once and restores the URL before accepting input", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const first = "3017620422003";
  const path = `/compare?barcode=${first}&goal=high_protein`;
  await page.route("**/compare?*", async (route) => {
    if (route.request().resourceType() !== "document") return route.continue();
    const response = await route.fetch();
    const html = await response.text();
    const body = html.replace(/<meta charset="utf-8"[^>]*>/i, "$&\n<!-- Hosting comment -->");
    expect(body).toContain("Hosting comment");
    await route.fulfill({ response, body });
  });
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/*.js*", async (route) => {
    await ready;
    await route.continue();
  });
  const input = page.locator("#code-a");
  try {
    await page.goto(path, { waitUntil: "commit" });
    await expect(input).toBeDisabled();
    await expect(page.locator(".compare-form")).toHaveAttribute("inert", "");
  } finally {
    release();
  }
  await expect(input).toBeEnabled();
  await expect(input).toHaveValue(first);
  await expect(page.getByRole("link", { name: "Quét mã B" })).toHaveAttribute(
    "href",
    `/scan?barcode=${first}&goal=high_protein&for=b`,
  );
  await input.fill("4006381333931");
  await expect(page.getByRole("link", { name: "Quét mã B" })).toHaveAttribute(
    "href",
    /barcode=4006381333931/,
  );
  expect(errors).toEqual([]);
});

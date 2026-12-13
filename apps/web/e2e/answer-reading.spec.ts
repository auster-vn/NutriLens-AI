import { expect, test } from "@playwright/test";

test("food lookups preserve portion, source order and calculation on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto("/chat?food=pho-bo");
  const first = page.locator(".assistant").first();
  await expect(first.locator(".portion")).toContainText("phần mẫu");
  await expect(first.locator(".nutrients dd")).toHaveCount(2);
  for (const row of await first.locator(".nutrients > div").all()) {
    const name = (await row.locator("dt").innerText()).split(" [")[0];
    expect(name).toMatch(/Phở bò (tái|chín)/);
    const link = row.locator(".reference");
    await expect(page.locator((await link.getAttribute("href"))!).locator("blockquote")).toContainText(name);
  }
  await expect(first.locator(".difference")).toContainText("15 kcal");
  const question = page.getByLabel("Câu hỏi của bạn");
  await question.fill("150 g ức gà bao nhiêu đạm?");
  await question.press("Control+Enter");
  const next = page.locator(".assistant").nth(1);
  await expect(next.locator(".portion")).toHaveText("150 g phần ăn được");
  await expect(next.locator("dd")).toHaveText("34,29 g");
  await next.getByText("Cách tính").click();
  await expect(next.locator(".calculation p")).toContainText("22,86 g × 150 ÷ 100");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("scan pins the label, preserves a qualified value and lets the reader remove context", async ({
  page,
}) => {
  const barcode = "4006381333931",
    version = "b".repeat(64);
  const payloads: unknown[] = [];
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/products/scan", (route) =>
    route.fulfill({
      json: {
        product: {
          name: "Ngũ cốc",
          barcode,
          version_id: version,
          source: "package_ocr_private",
          allergens: ["milk"],
          traces: ["eggs"],
          additives: [],
          nutriments: {},
          label_fields: {
            sugars_100g: {
              raw_value: "<1 g",
              qualifier: "<",
              basis: "serving",
              serving_size: 30,
              serving_unit: "g",
            },
          },
        },
        score: { warnings: [], good_points: [], missing_data: ["sodium_100g"] },
      },
    }),
  );
  await page.route("**/api/chat/stream", (route) => {
    payloads.push(route.request().postDataJSON());
    return route.fulfill({
      json: {
        route: "product",
        answer: "Kết quả dạng văn bản",
        abstained: false,
        citations: [],
        product_evidence: { barcode, version, source: "package_ocr_private", stale: true },
        nutrition: {
          items: [
            { name: "Ngũ cốc", facts: [{ label: "Đường", amount: "<1 g", basis: "mỗi khẩu phần 30 g" }] },
          ],
        },
      },
    });
  });
  await page.goto("/scan");
  await page.getByLabel("Mã vạch", { exact: true }).fill(barcode);
  await page.getByRole("button", { name: "Tra cứu", exact: true }).click();
  await expect(page.locator(".scan-result dd")).toHaveText("<1 g");
  await expect(page.locator(".scan-result")).toContainText("Mỗi khẩu phần 30 g");
  await expect(page.locator(".scan-result")).toContainText("Có thể chứa · trứng");
  await page.getByRole("link", { name: "Hỏi về nhãn này" }).click();
  await page.getByRole("button", { name: /Sản phẩm này có bao nhiêu đường/ }).click();
  await expect(page.locator(".assistant dd")).toHaveText("<1 g");
  await expect(page.locator(".assistant")).toContainText("bản lưu cũ");
  expect(payloads[0]).toMatchObject({ barcode, version });
  await expect(page.getByRole("link", { name: "So sánh với nhãn khác" })).toHaveAttribute(
    "href",
    `/compare?barcode=${barcode}&version=${version}`,
  );
  await page.getByRole("button", { name: "Bỏ mã vạch" }).click();
  await page.getByLabel("Câu hỏi của bạn").fill("Diếp cá");
  await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
  await expect.poll(() => payloads.length).toEqual(2);
  expect(payloads[1]).toMatchObject({ barcode: null, version: null });
});

test("a failed lookup preserves the question and permits a retry on the legacy response format", async ({
  page,
}) => {
  let tries = 0;
  await page.route("**/api/chat/stream", (route) =>
    ++tries === 1
      ? route.fulfill({ status: 503, json: {} })
      : route.fulfill({
          json: {
            route: "rag",
            answer: "Chưa có dữ liệu cho món này.",
            abstained: true,
            citations: [],
          },
        }),
  );
  await page.goto("/chat");
  const question = page.getByLabel("Câu hỏi của bạn");
  await question.fill("Món này có bao nhiêu calo?");
  const send = page.getByRole("button", { name: "Gửi câu hỏi" });
  await send.click();
  await expect(page.locator("p.error")).toBeVisible();
  await expect(question).toHaveValue("Món này có bao nhiêu calo?");
  await send.click();
  await expect(page.locator(".answer-text")).toContainText("Chưa có dữ liệu cho món này.");
  await expect(page.locator(".assistant")).toHaveCount(1);
});

test("both comparison values fit a small screen and disappear when the goal changes", async ({ page }) => {
  const first = "4006381333931",
    second = "3017620422003",
    version = "a".repeat(64);
  const product = (name: string, barcode: string, sugar: number) => ({
    product: {
      name,
      barcode,
      nutriments: { sugars_100g: sugar },
      source: "open_food_facts",
      allergens: [],
      additives: [],
    },
    score: { warnings: [], good_points: [], missing_data: ["sodium_100g"] },
  });
  await page.setViewportSize({ width: 320, height: 640 });
  await page.route("**/api/products/compare", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      barcode_a: first,
      barcode_b: second,
      version_a: version,
    });
    return route.fulfill({
      json: {
        recommendation: "Hai nhãn chênh nhau 0,4 g đường trên 100 g.",
        product_a: product("Ngũ cốc yến mạch", first, 5.6),
        product_b: product("Yến mạch hạt điều", second, 6),
        dimensions: [
          { key: "sugars_100g", label: "Đường (g/100 g)", a: 5.6, b: 6 },
          { key: "sodium_100g", label: "Natri (g/100 g)", a: 0, b: null },
        ],
      },
    });
  });
  await page.goto(`/compare?barcode=${first}&version=${version}`);
  await page.getByLabel("Mã vạch B").fill(second);
  await page.getByRole("button", { name: "So sánh", exact: true }).click();
  const table = page.getByRole("table");
  await expect(table.getByRole("cell")).toHaveText(["5,6", "6", "0", "—"]);
  expect(await table.evaluate((el) => el.getBoundingClientRect().right <= innerWidth)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByLabel("Ưu tiên").selectOption("high_protein");
  await expect(table).toHaveCount(0);
});

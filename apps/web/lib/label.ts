export function labelSource(source: string) {
  switch (source) {
    case "package_ocr_private":
      return "Nhãn cá nhân chờ duyệt";
    case "package_ocr_reviewed":
      return "Nhãn đã duyệt";
    case "openfoodfacts":
    case "open_food_facts":
      return "Open Food Facts";
    default:
      return "Dữ liệu sản phẩm";
  }
}

const allergenNames: Record<string, string> = {
  milk: "sữa",
  eggs: "trứng",
  egg: "trứng",
  fish: "cá",
  peanuts: "đậu phộng",
  peanut: "đậu phộng",
  tree_nuts: "hạt cây",
  shellfish: "hải sản có vỏ",
  sesame: "mè",
  soybeans: "đậu nành",
  soy: "đậu nành",
  nuts: "hạt cây",
  crustaceans: "giáp xác",
  wheat: "lúa mì",
  "sesame-seeds": "hạt mè",
};
export function allergenList(values: string[]) {
  return values
    .map((v) => {
      const name = v.replace(/^en:/, "");
      return Object.hasOwn(allergenNames, name) ? allergenNames[name] : name;
    })
    .join(", ");
}

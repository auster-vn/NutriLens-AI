type Label = { barcode: string; version: string | null };
export type Comparison = { a: Label; b: Label; goal: string };
export type Side = "a" | "b";

export const goals = [
  { value: "low_sugar", label: "Ít đường", nutrient: "sugars" },
  { value: "low_sodium", label: "Ít natri", nutrient: "sodium" },
  { value: "high_protein", label: "Nhiều đạm", nutrient: "proteins" },
  { value: "weight_loss", label: "Ít năng lượng", nutrient: "energy-kcal" },
  { value: "general", label: "Tổng quát", nutrient: null },
];

export function readComparison(query: string): Comparison {
  const params = new URLSearchParams(query);
  function label(suffix: string): Label {
    const barcode = params.get("barcode" + suffix) || "";
    return { barcode, version: barcode ? params.get("version" + suffix) : null };
  }
  const goal = goals.find((option) => option.value === params.get("goal")) ?? goals[0];
  return { a: label(""), b: label("B"), goal: goal.value };
}

export function comparisonUrl(pair: Comparison, scan?: Side) {
  const params = new URLSearchParams();
  for (const [label, suffix] of [
    [pair.a, ""],
    [pair.b, "B"],
  ] as const) {
    if (label.barcode.trim()) {
      params.set("barcode" + suffix, label.barcode.trim());
      if (label.version) params.set("version" + suffix, label.version);
    }
  }
  if (pair.goal !== goals[0].value) params.set("goal", pair.goal);
  if (scan) params.set("for", scan);
  return (scan ? "/scan?" : "/compare?") + params;
}

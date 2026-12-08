import type { LabelExtraction } from "@/lib/api";

export type LabelDraft = {
  format: 1;
  barcode: string;
  imageHash: string;
  extractionId: string;
  name: string;
  brand: string;
  ingredients: string;
  allergens: string;
  traces: string;
  additives: string;
  basis: string;
  nutriments: Record<string, number>;
  reviewed: string[];
};

export function draftKey(owner: string, extraction: LabelExtraction) {
  return ["nutrilens.labelDraft.v1", owner, extraction.barcode, extraction.image_sha256 || extraction.id].join(".");
}

const nutrient = /^(energy-kcal|proteins|carbohydrates|sugars|fat|saturated-fat|fiber|sodium|salt)_100(g|ml)$/;

export function readDraft(raw: string, source: LabelExtraction): LabelDraft {
  if (raw.length > 150000) throw new Error("Bản sao vượt quá kích thước cho phép.");
  const d = JSON.parse(raw);
  if (!d || d.format !== 1 || d.barcode !== source.barcode ||
      (source.image_sha256 ? d.imageHash !== source.image_sha256 : d.extractionId !== source.id)) {
    throw new Error("Bản sao này không khớp với mã vạch và ảnh đang mở.");
  }
  if (![d.name, d.brand, d.ingredients, d.allergens, d.traces, d.additives].every(v => typeof v === "string") ||
      !["100g", "100ml"].includes(d.basis) || !d.nutriments || Array.isArray(d.nutriments) ||
      typeof d.nutriments !== "object" || !Array.isArray(d.reviewed) ||
      !Object.entries(d.nutriments).every(([k, v]) => nutrient.test(k) && typeof v === "number" && Number.isFinite(v) && v >= 0)) {
    throw new Error("Dữ liệu trong bản sao nhãn không hợp lệ.");
  }
  // An earlier reading can supply manual edits, but it cannot verify a new OCR observation.
  d.reviewed = d.extractionId === source.id ? d.reviewed.filter((k: unknown) =>
    typeof k === "string" && nutrient.test(k) && typeof d.nutriments[k] === "number" &&
    d.nutriments[k] === source.fields?.[k]?.suggested_value) : [];
  return d as LabelDraft;
}

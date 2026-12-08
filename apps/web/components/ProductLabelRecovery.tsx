"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Check, FileText, ImageUp, LoaderCircle } from "lucide-react";
import { draftKey, readDraft, type LabelDraft } from "@/lib/label-draft";
import { useAuth } from "./AuthProvider";
import { ApiError, apiFetch, toUserMessage, type LabelExtraction, type Product } from "@/lib/api";

const NUTRIENT_FIELDS = [
  ["energy-kcal_100g", "Năng lượng", "kcal"],
  ["proteins_100g", "Protein", "g"],
  ["carbohydrates_100g", "Carbohydrate", "g"],
  ["sugars_100g", "Đường", "g"],
  ["fat_100g", "Chất béo", "g"],
  ["saturated-fat_100g", "Béo bão hòa", "g"],
  ["fiber_100g", "Chất xơ", "g"],
  ["sodium_100g", "Natri", "g"],
  ["salt_100g", "Muối", "g"],
] as const;

type Props = {
  barcode: string;
  onConfirmed: () => void;
};

export function ProductLabelRecovery({ barcode, onConfirmed }: Props) {
  const { user, loading: loadingUser } = useAuth();
  const owner = user?.id ?? "guest";
  const [draftOwner, setDraftOwner] = useState("");
  const [draftNotice, setDraftNotice] = useState("");
  const importRef = useRef<HTMLInputElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [extraction, setExtraction] = useState<LabelExtraction | null>(null);
  const [name, setName] = useState("");
  const [brand, setBrand] = useState("");
  const [ingredients, setIngredients] = useState("");
  const [allergens, setAllergens] = useState("");
  const [traces, setTraces] = useState("");
  const [additives, setAdditives] = useState("");
  const [nutriments, setNutriments] = useState<Record<string, number>>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [photoUrl, setPhotoUrl] = useState("");
  const [reviewed, setReviewed] = useState<string[]>([]);
  const [consent, setConsent] = useState(false);
  const [basis, setBasis] = useState("100g");
  const [processing, setProcessing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [job, setJob] = useState<string | null>(null);
  const [progress, setProgress] = useState("");
  const storageKey = "nutrilens.labelJob." + barcode;

  const fillDraft = useCallback((draft: LabelDraft) => {
    setName(draft.name);
    setBrand(draft.brand);
    setIngredients(draft.ingredients);
    setAllergens(draft.allergens);
    setTraces(draft.traces);
    setAdditives(draft.additives);
    setNutriments(draft.nutriments);
    setBasis(draft.basis);
    setReviewed(draft.reviewed);
    setConsent(false);
  }, []);

  const applyResult = useCallback((result: LabelExtraction, currentOwner: string) => {
    setDraftOwner(currentOwner);
    setDraftNotice("");
    setName("");
    setBrand("");
    setExtraction(result);
    setReviewed([]);
    setConsent(false);
    setBasis(Object.keys({ ...result.nutriments, ...result.fields }).some((key) => key.endsWith("_100ml")) ? "100ml" : "100g");
    setIngredients(result.ingredients_text ?? "");
    setAllergens(result.ocr_provider === "rapidocr-latin" ? "" : result.allergens.join(", "));
    setTraces(result.ocr_provider === "rapidocr-latin" ? "" : (result.traces ?? []).join(", "));
    setAdditives(result.additives.join(", "));
    setNutriments(result.nutriments);
    try {
      const saved = localStorage.getItem(draftKey(currentOwner, result));
      if (saved) {
        fillDraft(readDraft(saved, result));
        setDraftNotice("Đã khôi phục các mục đã nhập trên thiết bị này.");
      }
    } catch {
      setDraftNotice("Không đọc được bản nháp trên thiết bị. Bạn có thể mở bản sao từ tệp.");
    }
  }, [fillDraft]);

  const draft = useMemo<LabelDraft | null>(() => extraction && ({
    format: 1, barcode: extraction.barcode, imageHash: extraction.image_sha256 ?? "", extractionId: extraction.id,
    name, brand, ingredients, allergens, traces, additives, basis, nutriments, reviewed
  }), [extraction, name, brand, ingredients, allergens, traces, additives, basis, nutriments, reviewed]);

  useEffect(() => {
    if (!extraction || !draft || loadingUser || draftOwner !== owner) return;
    try {
      localStorage.setItem(draftKey(owner, extraction), JSON.stringify(draft));
    } catch {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setDraftNotice("Thiết bị không lưu được bản nháp. Bạn có thể tải bản sao xuống.");
    }
  }, [extraction, draft, loadingUser, owner, draftOwner]);

  function downloadDraft() {
    if (!draft) return;
    const data = new Blob([JSON.stringify(draft, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(data);
    const link = document.createElement("a");
    link.href = url;
    link.download = "NutriLens-" + barcode + "-nhan.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function importDraft(file?: File) {
    if (!file || !extraction) return;
    try {
      if (file.size > 600000) throw new Error("Tệp bản sao quá lớn.");
      fillDraft(readDraft(await file.text(), extraction));
      setDraftNotice("Đã mở bản sao. Hãy đối chiếu lại trước khi xác nhận.");
      setError(null);
    } catch (err) {
      setError(err instanceof Error && !(err instanceof SyntaxError) ? err.message : "Không đọc được tệp bản sao.");
    }
    if (importRef.current) importRef.current.value = "";
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setJob(sessionStorage.getItem(storageKey));
  }, [storageKey]);

  useEffect(() => {
    if (!job || loadingUser) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;
    async function poll() {
      try {
        const state = await apiFetch<{ status: string; result?: LabelExtraction; error?: string }>("/api/products/label-jobs/" + job);
        if (cancelled) return;
        failures = 0;
        if (state.result) {
          applyResult(state.result, owner);
          setProgress("");
          setProcessing(false);
          setJob(null);
          return;
        }
        if (state.status === "failed") {
          forgetJob(storageKey, barcode, job);
          throw new Error(state.error ?? "Không đọc được ảnh.");
        }
        setProcessing(true);
        setProgress(state.status === "queued" ? "Ảnh đang chờ xử lý." : "Đang đọc nội dung nhãn…");
        timer = setTimeout(poll, 1200);
      } catch (err) {
        if (cancelled) return;
        if ((err instanceof TypeError || (err instanceof ApiError && err.status >= 500)) && ++failures < 4) {
          timer = setTimeout(poll, 2000 * failures);
          return;
        }
        if (err instanceof ApiError && [403, 404].includes(err.status)) forgetJob(storageKey, barcode, job);
        setError(err instanceof ApiError && err.status === 404 ? "Phiên đọc trên máy chủ đã hết. Hãy chọn lại đúng ảnh cũ để khôi phục bản nháp trên thiết bị." : toUserMessage(err, "Không tải được kết quả đọc nhãn."));
        setProcessing(false);
        setProgress("");
        setJob(null);
      }
    }
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [job, storageKey, barcode, owner, loadingUser, applyResult]);

  useEffect(() => {
    if (!photo) return;
    const url = URL.createObjectURL(photo);
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPhotoUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  async function restorePhoto(file?: File) {
    if (!file || !extraction?.image_sha256) return;
    try {
      const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer()));
      if (Array.from(digest, b => b.toString(16).padStart(2, "0")).join("") !== extraction.image_sha256) {
        setError("Ảnh này khác ảnh đã gửi. Hãy chọn lại ảnh của lần đọc nhãn này.");
        return;
      }
      setPhoto(file);
      setError(null);
    } catch {
      setError("Không mở được ảnh trên thiết bị này.");
    }
  }

  async function processImage(file: File | undefined) {
    if (!file) return;
    setProcessing(true);
    setError(null);
    const body = new FormData();
    body.set("barcode", barcode);
    body.set("image", file);
    try {
      try {
        const created = await apiFetch<{ id: string }>("/api/products/label-jobs", { method: "POST", body });
        sessionStorage.setItem(storageKey, created.id);
        sessionStorage.setItem("nutrilens.labelBarcode", barcode);
        setPhoto(file);
        setExtraction(null);
        setJob(created.id);
        setProgress("Ảnh đang chờ xử lý.");
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 404) throw err;
        applyResult(await apiFetch<LabelExtraction>("/api/products/label-extractions", { method: "POST", body }), owner);
        setPhoto(file);
        setProcessing(false);
      }
    } catch (err) {
      setError(toUserMessage(err, "Không thể đọc ảnh nhãn. Vui lòng thử ảnh rõ hơn."));
      setProcessing(false);
    } finally {
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  async function confirm() {
    if (!extraction || !name.trim()) {
      setError("Vui lòng nhập tên sản phẩm trước khi xác nhận.");
      return;
    }
    setConfirming(true);
    setError(null);
    try {
      await apiFetch<Product>(`/api/products/label-extractions/${extraction.id}/confirm`, {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          brand: brand.trim() || null,
          ingredients_text: ingredients.trim() || null,
          allergens: splitTerms(allergens),
          traces: splitTerms(traces),
          additives: splitTerms(additives),
          nutriments, reviewed_fields: reviewed, consent_evaluation: consent,
        }),
      });
      forgetJob(storageKey, barcode, sessionStorage.getItem(storageKey));
      onConfirmed();
    } catch (err) {
      setError(toUserMessage(err, "Không thể lưu dữ liệu nhãn. Vui lòng thử lại."));
    } finally {
      setConfirming(false);
    }
  }

  return (
    <section className="card label-recovery">
      <div className="label-recovery-heading">
        <div className="label-recovery-icon"><FileText size={20} /></div>
        <div>
          <p className="eyebrow">Bổ sung dữ liệu sản phẩm</p>
          <h2>Đọc thành phần từ nhãn bao bì</h2>
          <p className="muted">Chụp thẳng, đủ sáng và lấy trọn bảng thành phần hoặc dinh dưỡng.</p>
        </div>
      </div>

      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        capture="environment"
        hidden
        onChange={(event) => void processImage(event.target.files?.[0])}
      />
      <button className="button secondary" type="button" onClick={() => inputRef.current?.click()} disabled={processing || !!job || loadingUser}>
        {processing ? <LoaderCircle className="spin" size={16} /> : <ImageUp size={16} />}
        {processing ? "Đang đọc và phân tích…" : extraction ? "Đọc ảnh khác" : "Chụp hoặc tải ảnh nhãn"}
      </button>

      {progress && <p role="status">{progress}</p>}
      {extraction && draftOwner === owner ? (
        <div className="label-review">
          <div className="toolbar">
            <span className="badge">Độ tin cậy {Math.round(extraction.confidence * 100)}%</span>
            <span className="muted">{extraction.ocr_provider} · {extraction.extractor_version}</span>
          </div>
          {extraction.validation_issues.length ? (
            <div className="label-warnings">
              <AlertTriangle size={17} />
              <div>{extraction.validation_issues.map((issue) => <p key={issue}>{issue}</p>)}</div>
            </div>
          ) : null}

          {photo && photoUrl ? <details open>
            <summary>Đối chiếu với ảnh gốc</summary>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={photoUrl} alt="Nhãn bao bì đã gửi" style={{ width: "100%", maxHeight: 420, objectFit: "contain" }} />
          </details> : extraction.image_sha256 && <label className="field">Mở lại ảnh gốc để đối chiếu
            <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e => void restorePhoto(e.target.files?.[0])} />
          </label>}
          <div className="form-grid two">
            <label className="field"><span>Tên sản phẩm *</span><input value={name} onChange={(e) => setName(e.target.value)} /></label>
            <label className="field"><span>Thương hiệu</span><input value={brand} onChange={(e) => setBrand(e.target.value)} /></label>
          </div>
          <label className="field"><span>Thành phần</span><textarea rows={4} value={ingredients} onChange={(e) => setIngredients(e.target.value)} /></label>
          {extraction.ocr_provider === "rapidocr-latin" && <p className="muted">Đối chiếu dòng dị ứng trên ảnh trước khi nhập. Để trống nếu nhãn thiếu hoặc khó đọc.</p>}
          <div className="form-grid two">
            <label className="field"><span>Chất gây dị ứng ghi có chứa</span><input value={allergens} onChange={(e) => setAllergens(e.target.value)} /></label>
            <label className="field"><span>Chất gây dị ứng ghi có thể chứa</span><input value={traces} onChange={(e) => setTraces(e.target.value)} /></label>
            <label className="field"><span>Phụ gia</span><input value={additives} onChange={(e) => setAdditives(e.target.value)} /></label>
          </div>

          <div>
            <label className="field"><span>Giá trị quy đổi trên</span><select value={basis} onChange={(e) => setBasis(e.target.value)}><option value="100g">100 g</option><option value="100ml">100 ml</option></select></label>
            <div className="nutrient-review-grid">
              {NUTRIENT_FIELDS.map(([massKey, label, unit]) => {
                const key = massKey.replace("100g", basis);
                const original = extraction.fields?.[key];
                return (
                <div className="field" key={key}><label className="field">
                  <span>{label} ({unit})</span>
                  {original?.raw_value != null && <small>Trên nhãn · {String(original.raw_value)} · {original.basis === "serving" ? "mỗi khẩu phần " + [original.serving_size, original.serving_unit].filter(Boolean).join(" ") : original.basis === "unknown" ? "chưa rõ mẫu số" : String(original.basis)}</small>}
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={nutriments[key] ?? ""}
                    onChange={(event) => {
                      const value = event.target.value;
                      setReviewed(old => old.filter(k => k !== key));
                      setNutriments(current => updateNumber(current, key, value));
                    }}
                  />
                </label>
                {original?.requires_review === true && original.raw_value != null &&
                  <label><input type="checkbox" checked={reviewed.includes(key)} onChange={(event) => {
                    const checked = event.target.checked;
                    setReviewed(old => checked ? [...old.filter(k => k !== key), key] : old.filter(k => k !== key));
                    setNutriments(old => updateNumber(old, key, checked && typeof original.suggested_value === "number"
                      ? String(original.suggested_value) : ""));
                  }} /> Đã đối chiếu số, đơn vị và khẩu phần</label>}
                </div>
              ); })}
            </div>
          </div>
          <div className="toolbar">
            <button className="button secondary" type="button" onClick={downloadDraft}>Tải bản sao nhãn</button>
            <button className="button secondary" type="button" onClick={() => importRef.current?.click()}>Mở bản sao nhãn</button>
            <input ref={importRef} type="file" accept="application/json,.json" hidden onChange={e => void importDraft(e.target.files?.[0])} />
          </div>
          <p className="muted" role="status">{draftNotice || "Bản nháp được lưu trên thiết bị. Đọc lại cùng ảnh để khôi phục hoặc tải bản sao để dùng trên thiết bị khác."}</p>
          <details><summary>Văn bản OCR gốc</summary><pre className="ocr-raw">{extraction.raw_text}</pre></details>
          <label><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> Cho phép dùng dữ liệu nhãn đã duyệt để đánh giá OCR.</label>
          <p className="muted">Bạn có thể dùng nhãn ngay trong phiên này. Người duyệt sẽ đối chiếu trước khi chia sẻ với mọi người.</p>
          <button className="button" type="button" onClick={() => void confirm()} disabled={confirming}>
            {confirming ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />}
            {confirming ? "Đang lưu…" : "Xác nhận dữ liệu sản phẩm"}
          </button>
        </div>
      ) : null}
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}

function forgetJob(key: string, barcode: string, id: string | null) {
  if (sessionStorage.getItem(key) !== id) return;
  sessionStorage.removeItem(key);
  if (sessionStorage.getItem("nutrilens.labelBarcode") === barcode) sessionStorage.removeItem("nutrilens.labelBarcode");
}

function splitTerms(value: string): string[] {
  return value.split(",").map((term) => term.trim()).filter(Boolean);
}

function updateNumber(current: Record<string, number>, key: string, raw: string): Record<string, number> {
  const next = { ...current };
  if (raw === "") delete next[key];
  else next[key] = Number(raw);
  return next;
}

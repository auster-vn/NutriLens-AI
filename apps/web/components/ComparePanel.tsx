"use client";

import { useEffect, useState } from "react";
import { GitCompare } from "lucide-react";
import { apiFetch, defaultProfile, toUserMessage, type ProductWithScore } from "@/lib/api";
import { ProductSummary } from "./ProductSummary";

type CompareResult = {
  product_a: ProductWithScore;
  product_b: ProductWithScore;
  recommendation: string;
  dimensions: Array<{ key: string; label: string; a: number | null; b: number | null }>;
};
function value(amount: number | null) {
  return amount === null ? (
    <span className="muted" aria-label="Chưa có số liệu">
      —
    </span>
  ) : (
    String(amount).replace(".", ",")
  );
}
export function ComparePanel() {
  const [barcodeA, setBarcodeA] = useState("");
  const [barcodeB, setBarcodeB] = useState("");
  const [versionA, setVersionA] = useState<string | null>(null);
  const [goal, setGoal] = useState("low_sugar");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const linkedBarcode = params.get("barcode");
    if (linkedBarcode) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setBarcodeA(linkedBarcode);
      setVersionA(params.get("version"));
    }
  }, []);

  async function compare() {
    if (loading) return;
    setResult(null);
    if (barcodeA.trim() === barcodeB.trim()) {
      setError("Hai mã đang trùng nhau. Hãy nhập mã của sản phẩm thứ hai.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      setResult(
        await apiFetch<CompareResult>("/api/products/compare", {
          method: "POST",
          body: JSON.stringify({
            barcode_a: barcodeA.trim(),
            barcode_b: barcodeB.trim(),
            version_a: versionA,
            user_profile: { ...defaultProfile, goal },
          }),
        }),
      );
    } catch (err) {
      setError(toUserMessage(err, "Không thể so sánh sản phẩm."));
    } finally {
      setLoading(false);
    }
  }
  const rows = result?.dimensions.filter((row) => row.a !== null || row.b !== null) ?? [];
  return (
    <div className="page scan-page">
      <header>
        <h1>So sánh hai nhãn</h1>
        <p>Chọn chất bạn quan tâm để xem mức chênh lệch trên cùng 100 g hoặc 100 ml.</p>
      </header>
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault();
          void compare();
        }}
        onChange={() => {
          setResult(null);
          setError("");
        }}
      >
        <div className="toolbar" style={{ gap: 12 }}>
          <label className="field" style={{ flex: "1 1 180px" }}>
            <span>Mã vạch A{versionA && " · Bản " + versionA.slice(0, 8)}</span>
            <input
              required
              inputMode="numeric"
              value={barcodeA}
              disabled={loading}
              onChange={(e) => {
                setBarcodeA(e.target.value);
                setVersionA(null);
              }}
              placeholder="Sản phẩm thứ nhất"
            />
          </label>
          <label className="field" style={{ flex: "1 1 180px" }}>
            <span>Mã vạch B</span>
            <input
              required
              inputMode="numeric"
              value={barcodeB}
              disabled={loading}
              onChange={(e) => setBarcodeB(e.target.value)}
              placeholder="Sản phẩm thứ hai"
            />
          </label>
          <label className="field" style={{ flex: "1 1 180px" }}>
            <span>Ưu tiên</span>
            <select value={goal} disabled={loading} onChange={(e) => setGoal(e.target.value)}>
              <option value="low_sugar">Ít đường</option>
              <option value="low_sodium">Ít natri</option>
              <option value="high_protein">Nhiều đạm</option>
              <option value="weight_loss">Ít năng lượng</option>
              <option value="general">Tổng quát</option>
            </select>
          </label>
          <button
            className="button"
            type="submit"
            disabled={loading || !barcodeA.trim() || !barcodeB.trim()}
            style={{ alignSelf: "flex-end" }}
          >
            <GitCompare size={16} aria-hidden />
            {loading ? "Đang so sánh…" : "So sánh"}
          </button>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
      {result && (
        <>
          <section className="compare-summary">
            <h2 role="status">{result.recommendation}</h2>
            {!!rows.length && (
              <table>
                <thead>
                  <tr>
                    <th scope="col">Chỉ số</th>
                    <th scope="col">
                      A · {result.product_a.product.name || result.product_a.product.barcode}
                    </th>
                    <th scope="col">
                      B · {result.product_b.product.name || result.product_b.product.barcode}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.key}>
                      <th scope="row">{row.label}</th>
                      <td>{value(row.a)}</td>
                      <td>{value(row.b)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {rows.some((row) => row.a === null || row.b === null) && (
              <p className="muted">Dấu gạch ngang cho biết nhãn thiếu số liệu trên cùng đơn vị.</p>
            )}
          </section>
          <div className="grid two">
            <ProductSummary data={result.product_a} />
            <ProductSummary data={result.product_b} />
          </div>
        </>
      )}
    </div>
  );
}

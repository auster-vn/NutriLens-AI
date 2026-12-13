"use client";

import { ResultHeading } from "./ResultHeading";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ScanLine } from "lucide-react";
import { apiFetch, defaultProfile, toUserMessage, type ProductWithScore } from "@/lib/api";
import { comparisonUrl, goals, readComparison, type Comparison, type Side } from "@/lib/comparison";
import { ProductSummary } from "./ProductSummary";

type CompareResult = {
  product_a: ProductWithScore;
  product_b: ProductWithScore;
  recommendation: string;
  dimensions: Array<{ key: string; label: string; a: number | null; b: number | null }>;
};

function value(amount: number | null) {
  return amount === null ? (
    <span role="img" aria-label="Chưa có số liệu">
      —
    </span>
  ) : (
    String(amount).replace(".", ",")
  );
}

function ComparisonResult({ result, goal }: { result: CompareResult; goal: string }) {
  const nutrient = goals.find((option) => option.value === goal)?.nutrient;
  const rows = result.dimensions
    .filter((row) => row.a !== null || row.b !== null)
    .map((row) => ({ ...row, priority: !!nutrient && row.key.startsWith(nutrient + "_") }))
    .sort((a, b) => Number(b.priority) - Number(a.priority));
  const labels = [result.product_a, result.product_b];
  return (
    <>
      <section className="compare-summary" aria-labelledby="comparison-title">
        <ResultHeading id="comparison-title">{result.recommendation}</ResultHeading>
        <dl className="compare-key">
          {labels.map(({ product }, i) => (
            <div key={i}>
              <dt>{i === 0 ? "A" : "B"}</dt>
              <dd>
                <Link
                  className="reading-link"
                  href={`/product/${product.barcode}${product.version_id ? "?version=" + product.version_id : ""}`}
                >
                  {product.name || product.barcode}
                </Link>
                {product.stale && <strong> · Bản lưu cũ</strong>}
              </dd>
            </div>
          ))}
        </dl>
        {rows.length > 0 ? (
          <table>
            <caption className="sr-only">Giá trị dinh dưỡng theo cùng đơn vị trên hai nhãn</caption>
            <thead>
              <tr>
                <th scope="col">Chỉ số</th>
                {labels.map(({ product }, i) => (
                  <th key={i} scope="col">
                    Nhãn {i === 0 ? "A" : "B"}
                    <span className="sr-only"> · {product.name || product.barcode}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const [name, unit] = row.label.split(/ (?=\([^()]+\)$)/);
                return (
                  <tr key={row.key} className={row.priority ? "priority" : undefined}>
                    <th scope="row">
                      {name}
                      {unit && <small> {unit}</small>}
                    </th>
                    <td>{value(row.a)}</td>
                    <td>{value(row.b)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <p>Hai nhãn chưa có số liệu có thể đưa vào bảng. Xem khẩu phần gốc bên dưới.</p>
        )}
        {rows.some((row) => row.a === null || row.b === null) && (
          <p className="muted">Dấu gạch ngang nghĩa là thiếu số liệu theo đơn vị này.</p>
        )}
      </section>
      <div className="comparison-labels">
        {labels.map((data, i) => (
          <ProductSummary key={i} data={data} side={i === 0 ? "A" : "B"} />
        ))}
      </div>
    </>
  );
}

export function ComparePanel() {
  const [selection, setPair] = useState<Comparison | null>(null);
  const pair = selection ?? readComparison("");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  // Wait for the URL to restore both labels before accepting edits or opening the scanner.
  const busy = selection === null || loading;
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPair(readComparison(window.location.search));
  }, []);

  async function compare() {
    if (busy) return;
    setResult(null);
    const first = pair.a.barcode.trim(),
      second = pair.b.barcode.trim();
    if (first.replace(/[\s-]/g, "") === second.replace(/[\s-]/g, "")) {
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
            barcode_a: first,
            barcode_b: second,
            version_a: pair.a.version,
            version_b: pair.b.version,
            user_profile: { ...defaultProfile, goal: pair.goal },
          }),
        }),
      );
    } catch (err) {
      setError(toUserMessage(err, "Không thể so sánh sản phẩm."));
    } finally {
      setLoading(false);
    }
  }

  function field(side: Side) {
    const { barcode, version } = pair[side];
    const letter = side.toUpperCase();
    return (
      <div className="compare-code">
        <label htmlFor={"code-" + side}>Mã vạch {letter}</label>
        {version && <small>Bản {version.slice(0, 8)}</small>}
        <input
          id={"code-" + side}
          inputMode="numeric"
          required
          value={barcode}
          disabled={busy}
          placeholder={side === "a" ? "Sản phẩm thứ nhất" : "Sản phẩm thứ hai"}
          onChange={(event) => setPair({ ...pair, [side]: { barcode: event.target.value, version: null } })}
        />
        <Link
          href={comparisonUrl(pair, side)}
          prefetch={false}
          aria-label={"Quét mã " + letter}
          title={"Quét mã " + letter}
        >
          <ScanLine size={21} aria-hidden />
        </Link>
      </div>
    );
  }
  return (
    <div className="page scan-page compare-page">
      <header>
        <h1>So sánh hai nhãn</h1>
        <p>Quét hoặc nhập hai mã vạch để đối chiếu số liệu trên cùng 100 g hoặc 100 ml.</p>
      </header>
      <form
        className="compare-form"
        aria-busy={busy}
        inert={selection === null}
        onSubmit={(e) => {
          e.preventDefault();
          void compare();
        }}
        onChange={() => {
          setResult(null);
          setError("");
        }}
      >
        {field("a")}
        {field("b")}
        <label>
          Ưu tiên
          <select
            value={pair.goal}
            disabled={busy}
            onChange={(e) => setPair({ ...pair, goal: e.target.value })}
          >
            {goals.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button
          className="button"
          type="submit"
          disabled={busy || !pair.a.barcode.trim() || !pair.b.barcode.trim()}
        >
          {loading ? "Đang so…" : "So sánh"}
        </button>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
      {result && <ComparisonResult result={result} goal={pair.goal} />}
    </div>
  );
}

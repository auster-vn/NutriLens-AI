import Image from "next/image";
import Link from "next/link";
import { GitCompare, MessageSquare } from "lucide-react";
import type { Product, ProductWithScore } from "@/lib/api";
import { labelSource, allergenList } from "@/lib/label";

const labels: Record<string, string> = {
  "energy-kcal": "Năng lượng",
  proteins: "Đạm",
  carbohydrates: "Carbohydrate",
  sugars: "Đường",
  "added-sugars": "Đường bổ sung",
  fat: "Chất béo",
  "saturated-fat": "Chất béo bão hòa",
  fiber: "Chất xơ",
  sodium: "Natri",
  salt: "Muối",
};
export function LabelActions({ product, details = false }: { product: Product; details?: boolean }) {
  const version = product.version_id;
  const query = `barcode=${product.barcode}${version ? "&version=" + version : ""}`;
  return (
    <>
      <Link className="button" href={`/chat?${query}`}>
        <MessageSquare size={16} aria-hidden />
        Hỏi về nhãn này
      </Link>
      <Link className="button secondary" href={`/compare?${query}`}>
        <GitCompare size={16} aria-hidden />
        So sánh
      </Link>
      {details && (
        <Link
          className="reading-link"
          href={`/product/${product.barcode}${version ? "?version=" + version : ""}`}
        >
          Xem chi tiết
        </Link>
      )}
    </>
  );
}

function rowsFor(product: Product) {
  return (["100g", "100ml"] as const).flatMap((suffix) =>
    Object.entries(labels).flatMap(([name, label]) => {
      const key = name + "_" + suffix;
      const field = product.label_fields?.[key];
      const amount = product.nutriments[key];
      const basis = suffix === "100g" ? "100 g" : "100 ml";
      const unit = name === "energy-kcal" ? "kcal" : "g";
      const normalized =
        (typeof amount === "number" || (typeof amount === "string" && amount.trim() !== "")) &&
        Number.isFinite(Number(amount)) &&
        Number(amount) >= 0
          ? String(amount).replace(".", ",") + " " + unit
          : null;
      const serving = field?.basis === "serving";
      const size = serving ? [field.serving_size, field.serving_unit].filter(Boolean).join(" ") : "";
      const original = field?.raw_value != null ? String(field.raw_value) : null;
      const originalBasis = serving
        ? "Mỗi khẩu phần " + size
        : field?.basis === suffix
          ? "Trên " + basis
          : "Chưa rõ khẩu phần";
      if (original && (field?.qualifier || !normalized || field?.basis === "unknown")) {
        return [{ key, label, basis: originalBasis, value: original, extra: null }];
      }
      return normalized
        ? [
            {
              key,
              label,
              basis: "Trên " + basis,
              value: normalized,
              extra: original && serving ? originalBasis + " · " + original : null,
            },
          ]
        : [];
    }),
  );
}

export function ProductSummary({
  data,
  showName = true,
  side,
}: {
  data: ProductWithScore;
  showName?: boolean;
  side?: "A" | "B";
}) {
  const { product, score } = data;
  const rows = rowsFor(product);
  const missing = score.missing_data.map((key) => labels[key.replace(/_100(g|ml)$/, "")]).filter(Boolean);
  const facts = rows.length ? (
    <dl className="nutrients">
      {rows.map((row) => (
        <div key={row.key}>
          <dt>
            {row.label}
            <small>{row.basis}</small>
            {row.extra && <small>{row.extra}</small>}
          </dt>
          <dd>{row.value}</dd>
        </div>
      ))}
    </dl>
  ) : (
    <p>Chưa có số liệu dinh dưỡng cho nhãn này.</p>
  );
  return (
    <div className="label-content">
      <header className="product-identity">
        {product.image_url && <Image src={product.image_url} alt="" width={70} height={80} />}
        <div>
          {showName && (
            <h2>
              {side && side + " · "}
              {product.name || "Sản phẩm " + product.barcode}
            </h2>
          )}
          {showName && <p>{[product.brand, product.barcode].filter(Boolean).join(" · ")}</p>}
          <p className="label-source">
            {labelSource(product.source)}
            {product.verified_at && " · " + new Date(product.verified_at).toLocaleDateString("vi-VN")}
            {product.version_id && <span> · Bản {product.version_id.slice(0, 8)}</span>}
          </p>
          {product.stale && <strong>Bản lưu cũ. Hãy kiểm tra lại bao bì.</strong>}
        </div>
      </header>
      <div className="label-columns">
        {!side && (
          <section>
            <h3>Dinh dưỡng trên nhãn</h3>
            {facts}
          </section>
        )}
        <div className="label-notes">
          <section>
            <h3>Chất gây dị ứng</h3>
            {!!product.allergens.length && (
              <p>
                <strong>Có chứa</strong> · {allergenList(product.allergens)}
              </p>
            )}
            {!!product.traces?.length && (
              <p>
                <strong>Có thể chứa</strong> · {allergenList(product.traces)}
              </p>
            )}
            {!product.allergens.length && !product.traces?.length && (
              <p>Chưa có thông tin. Nếu bạn bị dị ứng, hãy kiểm tra trực tiếp trên bao bì.</p>
            )}
          </section>
          <section>
            <h3>Thành phần</h3>
            <p>{product.ingredients_text || "Chưa có danh sách thành phần."}</p>
            <p>Phụ gia · {product.additives.length ? product.additives.join(", ") : "Chưa có thông tin"}</p>
          </section>
          <details className="label-review-score">
            <summary>Đánh giá và dữ liệu còn thiếu</summary>
            {product.nutriscore && <p>Nutri-Score {product.nutriscore.toUpperCase()}</p>}
            {product.completeness_score != null && <p>Độ đầy đủ dữ liệu · {product.completeness_score}%</p>}
            {!!missing.length && <p>Chưa có số liệu trên 100 g cho các mục sau · {missing.join(", ")}.</p>}
            {rows.length > 0 && !score.missing_data.length && score.score != null && (
              <p>Điểm tham khảo · {score.score}/100</p>
            )}
            {rows.length > 0 &&
              [...score.warnings, ...score.good_points].map((line, i) => <p key={i}>{line}</p>)}
            <p className="muted">{score.disclaimer}</p>
          </details>
        </div>
        {side && (
          <details className="label-facts">
            <summary>Số liệu trên nhãn {side}</summary>
            {facts}
          </details>
        )}
      </div>
      {side && (
        <Link
          className="reading-link ask-label"
          href={`/chat?barcode=${product.barcode}${product.version_id ? "&version=" + product.version_id : ""}`}
        >
          Hỏi về nhãn {side}
        </Link>
      )}
    </div>
  );
}

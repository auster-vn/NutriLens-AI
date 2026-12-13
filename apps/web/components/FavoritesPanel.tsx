"use client";

import Link from "next/link";
import { useState } from "react";
import { ScanLine } from "lucide-react";
import type { Product } from "@/lib/api";
import { RemoveLabel, SavedLabel, useSavedLabels } from "./SavedLabels";

export function FavoritesPanel() {
  const { items, setItems, error, loading, reload } = useSavedLabels<Product>("/api/favorites");
  const [message, setMessage] = useState("");
  return (
    <div className="page inventory">
      <header className="inventory-heading">
        <h1>Sản phẩm yêu thích</h1>
        <Link className="button" href="/scan">
          <ScanLine size={16} aria-hidden />
          Quét sản phẩm
        </Link>
      </header>
      {error && (
        <div>
          <p role="alert" className="error">
            {error}
          </p>
          <button className="button secondary" onClick={reload}>
            Thử lại
          </button>
        </div>
      )}
      {loading && <p role="status">Đang tải sản phẩm…</p>}
      {message && <p role="status">{message}</p>}
      {items?.length === 0 && (
        <p>Bạn chưa lưu sản phẩm nào. Chọn “Lưu yêu thích” trên trang chi tiết để xem lại ở đây.</p>
      )}
      {!!items?.length && (
        <ul className="inventory-list favorites">
          {items.map((product) => (
            <li key={product.barcode}>
              <SavedLabel item={{ ...product, product_name: product.name }}>
                {product.nutriscore && <small>Nutri-Score {product.nutriscore.toUpperCase()}</small>}
              </SavedLabel>
              <Link
                className="reading-link"
                href={`/compare?barcode=${product.barcode}${product.version_id ? "&version=" + product.version_id : ""}`}
              >
                So sánh
              </Link>
              <RemoveLabel
                path={`/api/favorites/${product.barcode}`}
                label={`Xóa ${product.name || product.barcode} khỏi yêu thích`}
                onRemoved={() => {
                  setItems((current) => current?.filter((row) => row.barcode !== product.barcode) ?? null);
                  setMessage(`Đã xóa ${product.name || product.barcode} khỏi yêu thích.`);
                }}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

"use client";

import Link from "next/link";
import { useAuth } from "./AuthProvider";
import { useEffect, useState } from "react";

import { Heart, PackagePlus, CheckCircle } from "lucide-react";
import { apiFetch, toUserMessage, type ProductWithScore } from "@/lib/api";
import { LabelActions, ProductSummary } from "./ProductSummary";

export function ProductDetailPanel({ barcode, version }: { barcode: string; version?: string }) {
  const { user, loading } = useAuth();
  const [saving, setSaving] = useState<"pantry" | "favorite" | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [data, setData] = useState<ProductWithScore | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);

  function showFlash(msg: string) {
    setFlash(msg);
    setTimeout(() => setFlash(null), 3000);
  }

  async function addToPantry() {
    if (!data || saving) return;
    setError(null);
    try {
      setSaving("pantry");
      await apiFetch("/api/pantry", {
        method: "POST",
        body: JSON.stringify({
          barcode: data.product.barcode,
          quantity: 1,
          unit: "item",
          expiry_date: null,
          storage_location: "pantry",
        }),
      });
      showFlash("Đã thêm vào tủ đồ");
    } catch (err) {
      setError(toUserMessage(err, "Không thể thêm sản phẩm vào tủ đồ."));
    } finally {
      setSaving(null);
    }
  }

  async function addFavorite() {
    if (!data || saving) return;
    setError(null);
    try {
      setSaving("favorite");
      await apiFetch(`/api/favorites/${data.product.barcode}`, { method: "POST" });
      showFlash("Đã lưu vào yêu thích");
    } catch (err) {
      setError(toUserMessage(err, "Không thể lưu sản phẩm yêu thích."));
    } finally {
      setSaving(null);
    }
  }

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const summary = await apiFetch<ProductWithScore>(
          `/api/products/${barcode}/summary${version ? "?version=" + encodeURIComponent(version) : ""}`,
        );
        if (active) setData(summary);
      } catch (err) {
        if (active) setError(toUserMessage(err, "Không thể tra cứu sản phẩm."));
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [barcode, version, attempt]);

  return (
    <div className="page product-page">
      <header>
        <h1>{data?.product.name || `Mã vạch ${barcode}`}</h1>
        {data?.product.name && (
          <p className="muted">{[data.product.brand, barcode].filter(Boolean).join(" · ")}</p>
        )}
      </header>
      {error && (
        <div>
          <p className="error" role="alert">
            {error}
          </p>
          {!data && (
            <button
              className="button secondary"
              onClick={() => {
                setError(null);
                setAttempt((n) => n + 1);
              }}
            >
              Thử lại
            </button>
          )}
        </div>
      )}
      {flash && (
        <div role="status" className="saved-notice">
          <CheckCircle size={16} aria-hidden />
          {flash}
        </div>
      )}
      {data && (
        <div className="entry-actions">
          <LabelActions product={data.product} />
          {user ? (
            <>
              <button className="button secondary" onClick={addToPantry} disabled={!!saving}>
                <PackagePlus size={15} aria-hidden />
                {saving === "pantry" ? "Đang thêm…" : "Thêm vào tủ đồ"}
              </button>
              <button className="button secondary" onClick={addFavorite} disabled={!!saving}>
                <Heart size={15} aria-hidden />
                {saving === "favorite" ? "Đang lưu…" : "Lưu yêu thích"}
              </button>
            </>
          ) : (
            !loading && (
              <Link
                className="reading-link"
                href={`/auth?barcode=${data.product.barcode}${data.product.version_id ? "&version=" + data.product.version_id : ""}`}
              >
                Đăng nhập để lưu
              </Link>
            )
          )}
        </div>
      )}
      {data ? (
        <ProductSummary data={data} showName={false} />
      ) : !error ? (
        <p role="status">Đang tải dữ liệu sản phẩm…</p>
      ) : null}
    </div>
  );
}

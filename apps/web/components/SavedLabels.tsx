"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Trash2 } from "lucide-react";
import { apiFetch, toUserMessage, type Product } from "@/lib/api";

export function useSavedLabels<T>(path: string, refreshKey = 0) {
  const [items, setItems] = useState<T[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const request = new AbortController();
    void apiFetch<T[]>(path, { signal: request.signal })
      .then((rows) => {
        if (!request.signal.aborted) {
          setItems(rows);
          setError("");
        }
      })
      .catch((err) => {
        if (!request.signal.aborted) setError(toUserMessage(err, "Không thể tải danh sách."));
      })
      .finally(() => {
        if (!request.signal.aborted) setLoading(false);
      });
    return () => request.abort();
  }, [path, refreshKey, retry]);
  function reload() {
    setError("");
    setLoading(true);
    setRetry((n) => n + 1);
  }
  return { items, setItems, loading, error, reload };
}

type SavedProduct = Pick<Product, "barcode" | "brand" | "image_url"> & { product_name?: string | null };

export function SavedLabel({ item, children }: { item: SavedProduct; children?: React.ReactNode }) {
  return (
    <Link className="saved-label" href={`/product/${item.barcode}`}>
      {item.image_url && <Image src={item.image_url} alt="" width={48} height={52} />}
      <span>
        <strong>{item.product_name || item.barcode}</strong>
        <small>{[item.brand, item.product_name && item.barcode].filter(Boolean).join(" · ")}</small>
        {children}
      </span>
    </Link>
  );
}

export function RemoveLabel({
  label,
  path,
  onRemoved,
  disabled,
}: {
  label: string;
  path: string;
  onRemoved: () => void;
  disabled?: boolean;
}) {
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const trigger = useRef<HTMLButtonElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (confirm) cancel.current?.focus();
  }, [confirm]);
  function dismiss() {
    if (busy) return;
    setError("");
    setConfirm(false);
    requestAnimationFrame(() => trigger.current?.focus());
  }
  async function remove() {
    setBusy(true);
    setError("");
    try {
      await apiFetch<void>(path, { method: "DELETE" });
      onRemoved();
    } catch (err) {
      setError(toUserMessage(err, "Không thể xóa sản phẩm. Hãy thử lại."));
      setBusy(false);
    }
  }
  return confirm ? (
    <div
      className="remove-confirm"
      onKeyDown={(e) => {
        if (e.key === "Escape") dismiss();
      }}
    >
      <span>{label}?</span>
      <button className="button secondary" ref={cancel} disabled={busy} onClick={dismiss}>
        Giữ lại
      </button>
      <button className="button danger" disabled={busy || disabled} onClick={remove}>
        {busy ? "Đang xóa…" : "Xác nhận xóa"}
      </button>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </div>
  ) : (
    <button
      type="button"
      className="icon-button"
      title={label}
      aria-label={label}
      ref={trigger}
      disabled={disabled}
      onClick={() => setConfirm(true)}
    >
      <Trash2 size={18} aria-hidden />
    </button>
  );
}

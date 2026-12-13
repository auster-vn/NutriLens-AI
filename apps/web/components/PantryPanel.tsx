"use client";

import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { apiFetch, toUserMessage } from "@/lib/api";
import { RemoveLabel, SavedLabel, useSavedLabels } from "./SavedLabels";

type PantryItem = {
  id: string;
  barcode: string;
  quantity?: number | null;
  unit?: string | null;
  expiry_date?: string | null;
  storage_location?: string | null;
  product_name?: string | null;
  brand?: string | null;
  image_url?: string | null;
  expiry_status: "expired" | "urgent" | "soon" | "ok" | "unknown";
};

const expiryLabel = {
  expired: "Đã hết hạn",
  urgent: "Sắp hết hạn",
  soon: "Gần hết hạn",
  ok: "Hạn dùng",
  unknown: "Chưa có hạn dùng",
};
const locations: Record<string, string> = { pantry: "Tủ bếp", fridge: "Tủ lạnh", freezer: "Ngăn đông" };
const blank = { barcode: "", quantity: "1", unit: "gói", expiry_date: "", storage_location: "pantry" };

export function PantryPanel() {
  const { items, setItems, loading, error, reload } = useSavedLabels<PantryItem>("/api/pantry");
  const [form, setForm] = useState(blank);
  const [failure, setFailure] = useState("");
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState("");

  async function add() {
    if (adding || loading) return;
    setFailure("");
    setMessage("");
    setAdding(true);
    try {
      const item = await apiFetch<PantryItem>("/api/pantry", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          barcode: form.barcode.trim(),
          quantity: Number(form.quantity),
          expiry_date: form.expiry_date || null,
        }),
      });
      setItems((current) => [item, ...(current || [])]);
      setForm(blank);
      setMessage(`Đã thêm ${item.product_name || item.barcode} vào tủ đồ.`);
    } catch (err) {
      setFailure(toUserMessage(err, "Không thể thêm sản phẩm vào tủ đồ."));
    } finally {
      setAdding(false);
    }
  }

  return (
    <div className="page inventory">
      <header className="inventory-heading">
        <h1>Tủ đồ của tôi</h1>
        <button className="button secondary" disabled={loading || adding} onClick={reload}>
          <RefreshCw size={16} aria-hidden />
          Làm mới
        </button>
      </header>
      {items !== null && (
        <details className="pantry-add" open={items.length === 0 || undefined}>
          <summary>Thêm sản phẩm</summary>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void add();
            }}
            onChange={() => {
              setFailure("");
              setMessage("");
            }}
          >
            <fieldset disabled={adding}>
              <label className="field">
                <span>Mã vạch</span>
                <input
                  required
                  inputMode="numeric"
                  value={form.barcode}
                  onChange={(e) => setForm({ ...form, barcode: e.target.value })}
                  placeholder="Nhập mã trên bao bì"
                />
              </label>
              <label className="field">
                <span>Số lượng</span>
                <input
                  required
                  type="number"
                  min="0.01"
                  step="any"
                  value={form.quantity}
                  onChange={(e) => setForm({ ...form, quantity: e.target.value })}
                />
              </label>
              <label className="field">
                <span>Đơn vị</span>
                <input
                  value={form.unit}
                  onChange={(e) => setForm({ ...form, unit: e.target.value })}
                  placeholder="gói, hộp, kg"
                />
              </label>
              <label className="field">
                <span>Hạn dùng</span>
                <input
                  type="date"
                  value={form.expiry_date}
                  onChange={(e) => setForm({ ...form, expiry_date: e.target.value })}
                />
              </label>
              <label className="field">
                <span>Vị trí</span>
                <select
                  value={form.storage_location}
                  onChange={(e) => setForm({ ...form, storage_location: e.target.value })}
                >
                  {Object.entries(locations).map(([key, name]) => (
                    <option key={key} value={key}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <button className="button" disabled={loading || !form.barcode.trim()}>
                {adding ? "Đang thêm…" : "Thêm"}
              </button>
            </fieldset>
            {failure && (
              <p className="error" role="alert">
                {failure}
              </p>
            )}
          </form>
        </details>
      )}
      {loading && <p role="status">Đang tải tủ đồ…</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {message && <p role="status">{message}</p>}
      {items?.length === 0 && (
        <p>Tủ đồ đang trống. Bạn cũng có thể thêm sản phẩm từ trang chi tiết sau khi quét mã.</p>
      )}
      {!!items?.length && (
        <ul className="inventory-list">
          {items.map((item) => (
            <li key={item.id}>
              <SavedLabel item={item} />
              <div>
                <span>
                  {item.quantity?.toLocaleString("vi-VN") ?? "Chưa rõ số lượng"}{" "}
                  {item.unit === "pack" ? "gói" : item.unit === "item" ? "món" : item.unit}
                </span>
                <small>{locations[item.storage_location ?? ""] ?? item.storage_location}</small>
              </div>
              <span className={`expiry-${item.expiry_status}`}>
                {expiryLabel[item.expiry_status]}
                {item.expiry_date && (
                  <time dateTime={item.expiry_date}> {item.expiry_date.split("-").reverse().join("/")}</time>
                )}
              </span>
              <RemoveLabel
                label={`Xóa ${item.product_name || item.barcode} khỏi tủ đồ`}
                path={`/api/pantry/${item.id}`}
                disabled={loading}
                onRemoved={() => {
                  setItems((current) => current?.filter((row) => row.id !== item.id) ?? null);
                  setMessage(`Đã xóa ${item.product_name || item.barcode} khỏi tủ đồ.`);
                }}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

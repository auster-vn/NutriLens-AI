"use client";

import { useState } from "react";
import { apiFetch, toUserMessage, type Product } from "@/lib/api";

type Proposal = {
  id: string;
  barcode: string;
  payload: Product & { raw_summary?: { traces?: string[]; legacy_nutriments?: Record<string, number> } };
  current: Product | null;
  current_version: string | null;
  base_version: string | null;
  raw_text: string;
  issues: string[];
};

export function LabelReviewQueue({ adminKey }: { adminKey: string }) {
  const [rows, setRows] = useState<Proposal[] | null>(null);
  const [reason, setReason] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const headers = { "X-Admin-Key": adminKey };
  async function refresh() {
    setBusy(true);
    try {
      setRows(await apiFetch<Proposal[]>("/api/admin/label-proposals", { headers }));
      setMessage("");
    } catch (err) {
      setMessage(toUserMessage(err, "Không tải được hàng đợi."));
    } finally { setBusy(false); }
  }
  async function review(row: Proposal, approve: boolean) {
    setBusy(true);
    try {
      await apiFetch("/api/admin/label-proposals/" + row.id, {
        method: "POST", headers,
        body: JSON.stringify({ approve, reason: reason[row.id].trim(), current_version: row.current_version }),
      });
      setRows((previous) => previous?.filter((item) => item.id !== row.id) ?? null);
      setMessage(approve ? "Đã công bố nhãn." : "Đã từ chối đề nghị.");
    } catch (err) {
      setMessage(toUserMessage(err, "Chưa ghi được quyết định. Hãy tải lại danh sách để đối chiếu."));
    } finally { setBusy(false); }
  }
  return <section className="card">
    <h2>Duyệt nhãn bao bì</h2>
    <button type="button" className="button secondary" disabled={busy} onClick={refresh}>Tải danh sách chờ duyệt</button>
    {rows?.length === 0 && <p>Đã xử lý hết đề nghị.</p>}
    {rows?.map((row) => <article key={row.id}>
      <h3>{row.payload.name} · {row.barcode}</h3>
      {row.base_version !== row.current_version && <p className="error">Nhãn dùng chung đã thay đổi kể từ lúc gửi.</p>}
      {row.issues.map((issue) => <p key={issue}>{issue}</p>)}
      <details><summary>Xem văn bản trên nhãn</summary><pre className="ocr-raw">{row.raw_text}</pre></details>
      {row.payload.raw_summary?.legacy_nutriments && <details><summary>Số liệu bản cũ cần đối chiếu mẫu số</summary><pre>{JSON.stringify(row.payload.raw_summary.legacy_nutriments, null, 2)}</pre></details>}
      <table className="table"><thead><tr><th>Trường</th><th>Đang công bố</th><th>Đề nghị</th></tr></thead><tbody>
        {(["name", "brand", "ingredients_text", "allergens", "additives"] as const).map((key) =>
          <tr key={key}><td>{key}</td><td>{String(row.current?.[key] ?? "—")}</td><td>{String(row.payload[key] ?? "—")}</td></tr>)}
        <tr><td>Có thể chứa</td><td>{row.current?.traces?.join(", ") || "—"}</td><td>{row.payload.raw_summary?.traces?.join(", ") || "—"}</td></tr>
        {Array.from(new Set([...Object.keys(row.current?.nutriments ?? {}), ...Object.keys(row.payload.nutriments)])).map((key) =>
          <tr key={key}><td>{key}</td><td>{String(row.current?.nutriments[key] ?? "—")}</td><td>{String(row.payload.nutriments[key] ?? "—")}</td></tr>)}
      </tbody></table>
      <label className="field"><span>Lý do quyết định</span><input maxLength={500} value={reason[row.id] ?? ""} onChange={(e) => setReason({ ...reason, [row.id]: e.target.value })} /></label>
      <div className="toolbar">{[true, false].map((approve) => <button type="button" key={String(approve)} className={approve ? "button" : "button secondary"} disabled={busy || !reason[row.id]?.trim()} onClick={() => void review(row, approve)}>{approve ? "Công bố nhãn" : "Từ chối"}</button>)}</div>
    </article>)}
    <p role="status">{message}</p>
  </section>;
}

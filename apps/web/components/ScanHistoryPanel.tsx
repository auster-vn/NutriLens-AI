"use client";

import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { useAuth } from "./AuthProvider";
import { SavedLabel, useSavedLabels } from "./SavedLabels";

type ScanHistoryItem = {
  id: string;
  barcode: string;
  score?: number | null;
  created_at: string;
  product_name?: string | null;
  brand?: string | null;
  image_url?: string | null;
};

function History({ refreshKey }: { refreshKey: number }) {
  const { items, error, loading, reload } = useSavedLabels<ScanHistoryItem>("/api/scan/history", refreshKey);
  return (
    <section>
      <button className="button secondary" disabled={loading} onClick={reload}>
        <RefreshCw size={16} aria-hidden />
        Làm mới
      </button>
      {loading && <p role="status">Đang tải lịch sử…</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {items?.length === 0 && <p>Sản phẩm sẽ xuất hiện ở đây sau lần quét đầu tiên.</p>}
      {!!items?.length && (
        <ul className="inventory-list history">
          {items.map((item) => (
            <li key={item.id}>
              <SavedLabel item={item}>
                <small>
                  {new Date(item.created_at).toLocaleString("vi-VN")} ·{" "}
                  {item.score == null ? "Chưa chấm" : `${item.score}/100 điểm`}
                </small>
              </SavedLabel>
              <Link className="reading-link" href={`/compare?barcode=${item.barcode}`}>
                So sánh
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ScanHistoryPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const { user, loading } = useAuth();
  if (loading) return <p role="status">Đang kiểm tra tài khoản…</p>;
  return user ? (
    <History key={user.id} refreshKey={refreshKey} />
  ) : (
    <p className="history-login">
      <Link href="/auth">Đăng nhập</Link> để lưu và xem lại các sản phẩm bạn đã quét.
    </p>
  );
}

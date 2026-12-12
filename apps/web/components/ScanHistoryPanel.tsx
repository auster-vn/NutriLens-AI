"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "./AuthProvider";

type ScanHistoryItem = {
  id: string;
  barcode: string;
  score?: number | null;
  created_at: string;
  product_name?: string | null;
  brand?: string | null;
  image_url?: string | null;
};

export function ScanHistoryPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const { user } = useAuth();
  const [items, setItems] = useState<ScanHistoryItem[]>([]);

  async function load() {
    setItems(await apiFetch<ScanHistoryItem[]>("/api/scan/history"));
  }

  useEffect(() => {
    if (!user) return;
    // Initial client-side fetch for recent scans.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load().catch(() => undefined);
  }, [refreshKey, user]);

  if (!user) {
    return (
      <p className="history-login">
        <Link href="/auth">Đăng nhập</Link> để lưu và xem lại các sản phẩm bạn đã quét.
      </p>
    );
  }

  return (
    <section>
      <div className="toolbar" style={{ justifyContent: "space-between" }}>
        <button className="button secondary" onClick={load}>
          <RefreshCw size={16} />
          Làm mới
        </button>
      </div>
      <ul className="list">
        {items.map((item) => (
          <li key={item.id}>
            <Link className="product-cell" href={`/product/${item.barcode}`}>
              {item.image_url ? (
                <Image src={item.image_url} alt={item.product_name ?? item.barcode} width={42} height={42} />
              ) : (
                <div className="thumb-placeholder" />
              )}
              <span>
                <strong>{item.product_name ?? item.barcode}</strong>
                <span className="muted">
                  {item.brand ?? item.barcode} · Điểm {item.score ?? "chưa có"}
                </span>
              </span>
            </Link>
          </li>
        ))}
        {!items.length ? <li className="muted">Sản phẩm sẽ xuất hiện ở đây sau lần quét đầu tiên.</li> : null}
      </ul>
    </section>
  );
}

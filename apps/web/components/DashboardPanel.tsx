"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ChevronRight, ScanLine } from "lucide-react";
import { apiFetch, toUserMessage } from "@/lib/api";
import { WelcomePanel } from "./WelcomePanel";
import { useAuth } from "./AuthProvider";

type Dashboard = {
  metrics: Array<{ label: string; value: number; detail: string }>;
  risk_distribution: Record<string, number>;
  top_warnings: Array<{ warning: string; count: number }>;
  recent_scans: Array<{
    barcode: string;
    product_name?: string | null;
    score?: number | null;
    created_at: string;
  }>;
};

const number = new Intl.NumberFormat("vi-VN");
const date = new Intl.DateTimeFormat("vi-VN", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const bands = [
  { key: "low", range: "75–100" },
  { key: "medium", range: "45–74" },
  { key: "high", range: "Dưới 45" },
];
const savedLinks = [
  { metric: "Pantry items", title: "Tủ đồ", href: "/pantry" },
  { metric: "Favorites", title: "Yêu thích", href: "/favorites" },
  { metric: "Meal plans", title: "Thực đơn", href: "/meal-planner" },
];

function Overview({ data }: { data: Dashboard }) {
  // The API returns lifetime totals but counts scores and warnings for at most 100 scans.
  const metrics = new Map(data.metrics.map((item) => [item.label, item]));
  const scans = metrics.get("Products scanned")?.value;
  const average = metrics.get("Average score")?.value;
  const expiring = Number(/^(\d+) expiring soon$/.exec(metrics.get("Pantry items")?.detail ?? "")?.[1]);
  const scored = bands.reduce((count, band) => count + (data.risk_distribution[band.key] ?? 0), 0);
  const recent =
    scans == null ? "Các lượt quét gần đây" : `${number.format(Math.min(100, scans))} lượt quét gần nhất`;
  return (
    <div className="overview">
      <div className="recent-labels">
        <section aria-labelledby="recent-title">
          <h2 id="recent-title">Nhãn vừa quét</h2>
          {data.recent_scans.length ? (
            <>
              <div className="history-caption">
                <span>{scans == null ? "Lịch sử quét" : `Tổng cộng ${number.format(scans)} lượt quét`}</span>
                <span>Điểm / 100</span>
              </div>
              <ul className="label-history">
                {data.recent_scans.map((scan, index) => (
                  <li key={index}>
                    <Link href={`/product/${scan.barcode}`}>
                      <span>
                        <strong>{scan.product_name || scan.barcode}</strong>
                        {Number.isFinite(Date.parse(scan.created_at)) && (
                          <time dateTime={scan.created_at}>{date.format(new Date(scan.created_at))}</time>
                        )}
                      </span>
                      {scan.score == null ? (
                        <small>Chưa chấm</small>
                      ) : (
                        <b>
                          {scan.score}
                          <span className="sr-only"> trên 100 điểm</span>
                        </b>
                      )}
                      <ChevronRight size={17} aria-hidden />
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>
              Bạn chưa quét sản phẩm nào. Quét mã vạch trên bao bì để xem thành phần và lưu nhãn đầu tiên.
            </p>
          )}
        </section>
        <section className="saved">
          <h2>Đã lưu</h2>
          <nav aria-label="Thực phẩm và thực đơn đã lưu">
            {savedLinks.map(({ metric, title, href }) => {
              const count = metrics.get(metric)?.value;
              return (
                <Link key={href} href={href}>
                  <span>
                    {title}
                    {href === "/pantry" && expiring > 0 && (
                      <small>{number.format(expiring)} món hết hạn trong 7 ngày tới</small>
                    )}
                  </span>
                  <strong>{count == null ? "—" : number.format(count)}</strong>
                  <ChevronRight size={17} aria-hidden />
                </Link>
              );
            })}
          </nav>
        </section>
      </div>
      <div className="scan-stats">
        <section>
          <h2>Điểm dinh dưỡng</h2>
          {scored > 0 ? (
            <>
              {average != null && (
                <p className="average">
                  <strong>{number.format(average)}</strong> / 100 <span>Trung bình tất cả lượt đã chấm</span>
                </p>
              )}
              <p>
                {scans != null && scored === Math.min(scans, 100)
                  ? "Phân bố điểm của " + recent
                  : `Có ${number.format(scored)} lượt được chấm điểm trong ${recent.toLocaleLowerCase("vi")}.`}
              </p>
              <dl className="score-bands" aria-label="Số lượt quét theo khoảng điểm">
                {bands.map(({ key, range }) => {
                  const count = data.risk_distribution[key];
                  if (count == null) return null;
                  return (
                    <div key={key}>
                      <dt>
                        {range}
                        <span className="sr-only"> điểm</span>
                      </dt>
                      <dd>
                        <span className="score-track" aria-hidden>
                          <span style={{ width: (count / scored) * 100 + "%" }} />
                        </span>
                        {number.format(count)}
                        <span className="sr-only"> lượt</span>
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </>
          ) : (
            <p>Chưa có điểm cho các lượt quét gần đây.</p>
          )}
        </section>
        <section>
          <h2>Lưu ý trên nhãn</h2>
          {data.top_warnings.length ? (
            <>
              <p>{recent}</p>
              <ul className="label-warnings-list">
                {data.top_warnings.map(({ warning, count }) => (
                  <li key={warning}>
                    {warning}
                    <b>{number.format(count)} lần</b>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>Chưa ghi nhận cảnh báo trong các lượt quét gần đây.</p>
          )}
        </section>
      </div>
    </div>
  );
}

function PersonalOverview({ displayName }: { displayName: string }) {
  const [data, setData] = useState<Dashboard | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    void apiFetch<Dashboard>("/api/dashboard", { signal: request.signal })
      .then(setData)
      .catch((err) => {
        if (!request.signal.aborted) setError(toUserMessage(err, "Không thể tải dữ liệu tổng quan."));
      });
    return () => request.abort();
  }, [attempt]);
  return (
    <div className="page dashboard-page">
      <header className="overview-header">
        <h1>Chào lại, {displayName}</h1>
        <div className="entry-actions">
          <Link className="button" href="/scan">
            <ScanLine size={18} aria-hidden />
            Quét sản phẩm
          </Link>
          <Link className="reading-link" href="/chat">
            Hỏi về dinh dưỡng
          </Link>
          <Link className="reading-link" href="/compare">
            So sánh
          </Link>
        </div>
      </header>
      {error ? (
        <div>
          <p className="error" role="alert">
            {error}
          </p>
          <button
            className="button secondary"
            onClick={() => {
              setError("");
              setAttempt((n) => n + 1);
            }}
          >
            Thử lại
          </button>
        </div>
      ) : data ? (
        <Overview data={data} />
      ) : (
        <p role="status">Đang tải lịch sử quét…</p>
      )}
    </div>
  );
}

export function DashboardPanel() {
  const { user } = useAuth();
  return user ? <PersonalOverview key={user.id} displayName={user.display_name} /> : <WelcomePanel />;
}

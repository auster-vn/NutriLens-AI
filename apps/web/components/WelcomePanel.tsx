"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, ArrowUpRight, Columns2, FlaskConical, MessagesSquare, ScanLine, Soup } from "lucide-react";
import { toUserMessage } from "@/lib/api";
import { useAuth } from "./AuthProvider";

const tools = [
  { href: "/chat", icon: MessagesSquare, title: "Hỏi trợ lý AI", description: "Tìm lời giải cho câu hỏi dinh dưỡng, kèm nguồn tham khảo.", tone: "clay" },
  { href: "/compare", icon: Columns2, title: "So sánh sản phẩm", description: "Đặt hai nhãn thực phẩm cạnh nhau để dễ dàng lựa chọn.", tone: "sage" },
  { href: "/meal-planner", icon: Soup, title: "Lên thực đơn", description: "Lập kế hoạch bữa ăn theo mục tiêu và nguyên liệu sẵn có.", tone: "ochre" },
];

export function WelcomePanel() {
  const { enterDemo, loading } = useAuth();
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");

  async function openDemo() {
    setOpening(true);
    setError("");
    try {
      await enterDemo();
    } catch (err) {
      setError(toUserMessage(err, "Không thể mở bản demo. Vui lòng thử lại."));
    } finally {
      setOpening(false);
    }
  }

  return (
    <div className="welcome-page">
      <section className="welcome-hero" aria-labelledby="welcome-heading">
        <div className="welcome-copy">
          <h1 id="welcome-heading">Hiểu hơn về <br /><em>bữa ăn của bạn.</em></h1>
          <p>Quét nhãn thực phẩm để hiểu thành phần dinh dưỡng và chọn sản phẩm phù hợp với bạn.</p>
          <Link className="button scan-cta" href="/scan"><ScanLine size={19} />Quét mã vạch<ArrowRight size={16} /></Link>
        </div>
        <Image className="vegetable-study" src="/vegetable-study.webp" width={880} height={587} alt="" unoptimized loading="eager" />
      </section>

      <section aria-labelledby="tools-heading">
        <h2 id="tools-heading" className="welcome-section-title">Công cụ dinh dưỡng</h2>
        <div className="tool-grid">
          {tools.map(({ href, icon: Icon, title, description, tone }) => (
            <Link className="tool-card" key={href} href={href}>
              <div className="tool-top"><span className={`tool-icon ${tone}`}><Icon size={21} /></span><ArrowUpRight size={17} /></div>
              <h3>{title}</h3><p>{description}</p>
            </Link>
          ))}
        </div>
      </section>

      <section className="demo-panel">
        <span className="demo-icon"><FlaskConical size={22} /></span>
        <div><h2>Khám phá với dữ liệu mẫu</h2><p>Xem thử lịch sử quét, tủ đồ và thực đơn trong một tài khoản demo.</p></div>
        <button type="button" className="button secondary" disabled={opening || loading} onClick={openDemo}>
          {opening ? "Đang mở…" : "Mở demo workspace"}<ArrowRight size={15} />
        </button>
        {error && <p className="error" role="alert">{error}</p>}
      </section>
    </div>
  );
}

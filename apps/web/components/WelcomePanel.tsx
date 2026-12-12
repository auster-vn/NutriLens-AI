"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, BookOpen, ChevronRight, Columns2, MessagesSquare, ScanLine, Soup } from "lucide-react";
import { toUserMessage } from "@/lib/api";
import { useAuth } from "./AuthProvider";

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
          <h1 id="welcome-heading">Đọc nhãn và tra cứu thực phẩm</h1>
          <p>
            Xem lượng đường trong hộp sữa hay tìm hiểu một loại rau quen thuộc. Mở từng nguồn để đối chiếu số liệu.
          </p>
          <div className="entry-actions">
            <Link className="button" href="/scan">
              <ScanLine size={19} aria-hidden />
              Quét mã vạch
            </Link>
            <Link className="button secondary" href="/chat">
              <MessagesSquare size={18} aria-hidden />
              Hỏi về dinh dưỡng
            </Link>
          </div>
        </div>
        <Link className="food-feature" href="/chat?food=diep-ca" aria-label="Tra cứu diếp cá trong chat">
          <Image
            src="/diep-ca.webp"
            width={960}
            height={620}
            alt="Lá hình tim và cụm hoa của cây diếp cá"
            unoptimized
            loading="eager"
            fetchPriority="high"
          />
          <div className="food-caption">
            <div>
              <strong>Diếp cá</strong>
              <i lang="la">Houttuynia cordata</i>
            </div>
            <span>
              Tra cứu <ArrowRight size={18} aria-hidden />
            </span>
          </div>
        </Link>
      </section>
      <div className="welcome-lower">
        <section className="tools" aria-labelledby="tools-heading">
          <h2 id="tools-heading">Công cụ dinh dưỡng</h2>
          <Link href="/compare">
            <Columns2 aria-hidden />
            <span>
              <strong>So sánh sản phẩm</strong>
              <small>Đối chiếu hai nhãn theo cùng đơn vị.</small>
            </span>
            <ChevronRight aria-hidden />
          </Link>
          <Link href="/meal-planner">
            <Soup aria-hidden />
            <span>
              <strong>Lên thực đơn</strong>
              <small>Chọn bữa ăn theo nguyên liệu và ngân sách.</small>
            </span>
            <ChevronRight aria-hidden />
          </Link>
        </section>
        <section className="demo-panel">
          <BookOpen size={22} aria-hidden />
          <h2>Dùng thử với dữ liệu mẫu</h2>
          <p>Xem lịch sử quét, tủ đồ và thực đơn trong một tài khoản mẫu.</p>
          <button type="button" disabled={opening || loading} onClick={openDemo}>
            {opening ? "Đang mở…" : "Mở tài khoản mẫu"}
          </button>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </section>
      </div>
    </div>
  );
}

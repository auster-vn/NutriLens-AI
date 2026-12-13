"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Beef, ChevronRight, Columns2, MessagesSquare, ScanLine, Soup } from "lucide-react";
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
          <h1 id="welcome-heading">Dinh dưỡng trong từng khẩu phần</h1>
          <p>Quét mã vạch để đọc nhãn, hoặc nhập tên món và lượng bạn ăn để tra cứu theo khẩu phần.</p>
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
          <h2 id="tools-heading">Tra cứu món ăn</h2>
          <Link href="/chat?food=pho-bo">
            <Soup aria-hidden />
            <span>
              <strong>Một tô phở bò bao nhiêu calo?</strong>
              <small>Đối chiếu phở bò chín và phở bò tái.</small>
            </span>
            <ChevronRight aria-hidden />
          </Link>
          <Link href="/chat?food=uc-ga">
            <Beef aria-hidden />
            <span>
              <strong>150 g ức gà bao nhiêu đạm?</strong>
              <small>Xem cách quy đổi từ 100 g thịt sống.</small>
            </span>
            <ChevronRight aria-hidden />
          </Link>
        </section>
        <section className="tools">
          <h2>Đọc nhãn thực phẩm</h2>
          <Link href="/compare">
            <Columns2 aria-hidden />
            <span>
              <strong>So sánh sản phẩm</strong>
              <small>Đối chiếu hai nhãn theo cùng đơn vị.</small>
            </span>
            <ChevronRight aria-hidden />
          </Link>
          <Link href="/chat?food=chat-xo">
            <MessagesSquare aria-hidden />
            <span>
              <strong>Chất xơ trên nhãn có ý nghĩa gì?</strong>
              <small>Đọc lượng chất xơ theo mỗi phần ăn.</small>
            </span>
            <ChevronRight aria-hidden />
          </Link>
        </section>
      </div>
      <div className="demo-panel">
        <p>Tài khoản mẫu dùng chung. Đừng nhập thông tin cá nhân.</p>
        <button type="button" disabled={opening || loading} onClick={openDemo}>
          {opening ? "Đang mở…" : "Mở tài khoản mẫu"}
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}

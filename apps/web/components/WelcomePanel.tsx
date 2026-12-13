"use client";

import Link from "next/link";
import { useState } from "react";
import { ChatPanel } from "./ChatPanel";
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
    <ChatPanel
      welcome={
        <>
          <nav className="food-topics" aria-label="Gợi ý tra cứu">
            <Link href="/chat?food=pho-bo" aria-label="Một tô phở bò bao nhiêu calo?">
              Một tô phở bò
            </Link>
            <Link href="/chat?food=uc-ga" aria-label="150 g ức gà bao nhiêu đạm?">
              150 g ức gà
            </Link>
            <Link href="/chat?food=diep-ca" aria-label="Tra cứu diếp cá trong chat">
              Diếp cá
            </Link>
            <Link href="/chat?food=chat-xo" aria-label="Chất xơ trên nhãn có ý nghĩa gì?">
              Chất xơ
            </Link>
          </nav>
          <div className="demo-panel">
            <button type="button" disabled={opening || loading} onClick={openDemo}>
              {opening ? "Đang mở…" : "Mở tài khoản mẫu"}
            </button>
            <p>Tài khoản mẫu dùng chung. Đừng nhập thông tin cá nhân.</p>
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
          </div>
        </>
      }
    />
  );
}

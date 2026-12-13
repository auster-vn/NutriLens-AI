"use client";

import Link from "next/link";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ArrowUp, ScanLine, X } from "lucide-react";
import { apiFetch, toUserMessage } from "@/lib/api";
import { Answer, type ChatResult } from "./Answer";

const topics = new Map([
  ["diep-ca", "Rau diếp cá"],
  ["pho-bo", "Một tô phở bò bao nhiêu calo?"],
  ["uc-ga", "150 g ức gà bao nhiêu đạm?"],
  ["chat-xo", "Chất xơ trên nhãn dinh dưỡng có ý nghĩa gì?"],
]);
const labelQuestions = [
  "Sản phẩm này có bao nhiêu đường?",
  "Nhãn này ghi những chất dinh dưỡng nào?",
  "Sản phẩm này có chất gây dị ứng nào?",
];
type Turn = { asked: string; result: ChatResult };

function GrainMark() {
  return (
    <svg className="grain-mark" viewBox="0 0 48 48" fill="currentColor" aria-hidden="true">
      {Array.from({ length: 10 }, (_, i) => (
        <path key={i} transform={`rotate(${i * 36} 24 24)`} d="M24 19Q15 10 24 1Q32 11 24 19Z" />
      ))}
    </svg>
  );
}

export function ChatPanel({ welcome }: { welcome?: ReactNode }) {
  const [question, setQuestion] = useState("");
  const [barcode, setBarcode] = useState("");
  const [version, setVersion] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [showBarcode, setShowBarcode] = useState(false);
  const initialized = useRef(false);
  const busy = useRef(false);
  const foodContext = useRef<ChatResult["follow_up"]>(null);
  const latest = useRef<HTMLElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const codeInput = useRef<HTMLInputElement>(null);
  const code = barcode.trim();
  const started = !!(pending || turns.length);
  const send = useCallback(async (asked: string, barcode: string, version: string | null) => {
    if (!asked || busy.current) return;
    if (barcode && !/^\d{8,14}$/.test(barcode)) {
      setError("Kiểm tra lại mã vạch trên bao bì. Chỉ nhập dãy số.");
      codeInput.current?.focus();
      return;
    }
    busy.current = true;
    setError("");
    setQuestion("");
    setPending(asked);
    try {
      const result = await apiFetch<ChatResult>("/api/chat/stream", {
        method: "POST",
        body: JSON.stringify({
          question: asked, barcode: barcode || null, version,
          ...(!barcode && foodContext.current ? { follow_up: foodContext.current } : {}),
        }),
      });
      foodContext.current = barcode ? null : result.follow_up;
      setTurns((prev) => [...prev, { asked, result }]);
    } catch (err) {
      setQuestion(asked);
      setError(toUserMessage(err, "Chưa gửi được câu hỏi. Bạn thử gửi lại nhé."));
    } finally {
      busy.current = false;
      setPending("");
    }
  }, []);
  useEffect(() => {
    if (welcome || initialized.current) return;
    initialized.current = true;
    const params = new URLSearchParams(window.location.search);
    const linked = params.get("barcode");
    const food = topics.get(params.get("food") || "");
    if (linked) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setBarcode(linked);
      setVersion(params.get("version"));
      setShowBarcode(true);
    } else if (food) void send(food, "", null);
  }, [send, welcome]);
  useEffect(() => {
    const block = latest.current;
    if (block && (turns.length > 1 || block.getBoundingClientRect().top < 68))
      block.scrollIntoView({ block: "start" });
  }, [turns.length]);
  function toggleCode() {
    foodContext.current = null;
    setError("");
    setShowBarcode(!showBarcode);
    if (showBarcode) {
      setBarcode("");
      setVersion(null);
      input.current?.focus();
    } else requestAnimationFrame(() => codeInput.current?.focus());
  }
  function ask() {
    void send(question.trim(), code, version);
  }
  function reset() {
    foodContext.current = null;
    setTurns([]);
    setQuestion("");
    setError("");
    input.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  return (
    <div className={started ? "page chat-page has-messages" : "page chat-page"}>
      <header className="chat-heading">
        <h1>
          {!started && <GrainMark />}
          {started
            ? "Tra cứu dinh dưỡng"
            : code
              ? "Hỏi về nhãn sản phẩm"
              : welcome
                ? "Hôm nay bạn ăn gì?"
                : "Hỏi về dinh dưỡng"}
        </h1>
        {started && welcome && (
          <button type="button" className="reset-chat" disabled={!!pending} onClick={reset}>
            Tra cứu mới
          </button>
        )}
        {!started && code && <p>Bạn có thể hỏi về từng chất hoặc xem tất cả số liệu trên nhãn.</p>}
      </header>
      <section className="chat-thread" role="log" aria-label="Câu hỏi và kết quả" aria-live="polite">
        {turns.map((turn, i) => (
          <article key={i} ref={i === turns.length - 1 ? latest : undefined} className="assistant">
            <h2>{turn.asked}</h2>
            <Answer result={turn.result} id={`source-${i}`} />
          </article>
        ))}
        {pending && (
          <div role="status">
            <h2>{pending}</h2>
            <p>Đang tra cứu…</p>
          </div>
        )}
      </section>
      <div className="ask-area">
        <form
          className="chat-composer"
          onSubmit={(e) => {
            e.preventDefault();
            ask();
          }}
        >
          {showBarcode && (
            <div className="attached-code">
              <label>
                Mã vạch{version && <small>Bản {version.slice(0, 8)}</small>}
                <input
                  aria-label="Mã vạch"
                  inputMode="numeric"
                  ref={codeInput}
                  value={barcode}
                  disabled={!!pending}
                  placeholder="Nhập số trên bao bì"
                  autoComplete="off"
                  onChange={(e) => {
                    setBarcode(e.target.value);
                    setVersion(null);
                    setError("");
                  }}
                />
              </label>
              <button type="button" aria-label="Bỏ mã vạch" disabled={!!pending} onClick={toggleCode}>
                <X size={18} aria-hidden />
              </button>
            </div>
          )}
          <textarea
            ref={input}
            id="nutrition-question"
            aria-label="Câu hỏi của bạn"
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={!!pending}
            placeholder={
              code
                ? "Sản phẩm này có bao nhiêu đường?"
                : started
                  ? "Nhập câu hỏi mới kèm tên món…"
                  : "Hỏi về món ăn, khẩu phần hoặc thành phần dinh dưỡng…"
            }
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
              if (e.ctrlKey || e.metaKey || window.matchMedia("(pointer: fine)").matches) {
                e.preventDefault();
                ask();
              }
            }}
          />
          <div className="composer-actions">
            {welcome ? (
              <>
                <Link href="/scan">
                  <ScanLine size={18} aria-hidden />
                  Quét mã vạch
                </Link>
                <Link href="/compare">So sánh nhãn</Link>
              </>
            ) : showBarcode ? (
              <Link href="/scan">Quét mã khác</Link>
            ) : (
              <button type="button" className="context-toggle" onClick={toggleCode} disabled={!!pending}>
                <ScanLine size={18} aria-hidden />
                Thêm mã vạch
              </button>
            )}
            <button
              type="submit"
              className="button send-button"
              disabled={!!pending || !question.trim()}
              aria-label="Gửi câu hỏi"
            >
              <ArrowUp size={22} aria-hidden />
            </button>
          </div>
        </form>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {!started && !welcome && !question && (
          <div className="chat-suggestions">
            {(code ? labelQuestions : Array.from(topics.values()).slice(1)).map((q) => (
              <button key={q} onClick={() => void send(q, code, version)}>
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
      {!started && welcome}
    </div>
  );
}

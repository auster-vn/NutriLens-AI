"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Barcode, Sprout, User, Clock, BookOpen, MessageCircle } from "lucide-react";
import { apiFetch, toUserMessage } from "@/lib/api";

type ChatResult = {
  product_evidence?: { barcode: string; version: string; source: string; stale: boolean };
  route: string;
  answer: string;
  citations: Array<{
    source: string;
    title: string;
    source_url?: string | null;
    snippet: string;
    chunk_id?: string | null;
    fused_score?: number | null;
  }>;
  abstained: boolean;
  disclaimer: string;
  retrieval_strategy: string;
  release_version?: string | null;
  retrieval_ms?: number | null;
};

type Message = {
  role: "user" | "assistant";
  evidence?: ChatResult["product_evidence"];
  content: string;
  route?: string;
  abstained?: boolean;
  citations?: ChatResult["citations"];
  retrievalStrategy?: string;
  releaseVersion?: string | null;
  retrievalMs?: number | null;
};

const suggestions = [
  "Ăn trứng có tốt không?",
  "Nên ăn cá bao nhiêu lần mỗi tuần?",
  "Yogurt và yến mạch có phù hợp cho bữa sáng?",
  "Uống cà phê mỗi ngày có sao không?",
];

export function ChatPanel() {
  const [question, setQuestion] = useState("");
  const [barcode, setBarcode] = useState("");
  const [version, setVersion] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [showBarcode, setShowBarcode] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const linked = params.get("barcode");
    if (linked) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setBarcode(linked);
      setVersion(params.get("version"));
      setShowBarcode(true);
      setQuestion("Sản phẩm này có phù hợp với mục tiêu của tôi không?");
    }
  }, []);

  async function ask() {
    setError(null);
    const asked = question.trim();
    if (!asked || loading) return;
    setLoading(true);
    setMessages((cur) => [...cur, { role: "user", content: asked }]);
    try {
      const result = await apiFetch<ChatResult>("/api/chat/stream", {
        method: "POST",
        body: JSON.stringify({ question: asked, barcode: barcode || null, version }),
      });
      setMessages((cur) => [
        ...cur,
        {
          role: "assistant",
          content: result.answer,
          route: result.route,
          abstained: result.abstained,
          evidence: result.product_evidence,
          citations: result.citations,
          retrievalStrategy: result.retrieval_strategy,
          releaseVersion: result.release_version,
          retrievalMs: result.retrieval_ms,
        },
      ]);
      setQuestion("");
    } catch (err) {
      setError(toUserMessage(err, "Không thể gửi câu hỏi. Vui lòng thử lại."));
    } finally {
      setLoading(false);
    }
  }

  function handleKey(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      void ask();
    }
  }

  return (
    <div className="page chat-page">
      <header className="chat-heading">
        <div className="chat-mark"><Sprout size={28} strokeWidth={1.5} /></div>
        <h1>Hỏi về dinh dưỡng</h1>
        <p className="muted">Khám phá thực phẩm và nhãn dinh dưỡng qua câu trả lời có trích dẫn.</p>
      </header>

      <section className="chat-thread" role="log" aria-label="Cuộc trò chuyện" aria-live="polite">
        {messages.map((message, index) => (
          <article
            className={`card message ${message.role}`}
            key={`${message.role}-${index}`}
          >
            {/* Role header */}
            <div className="toolbar" style={{ marginBottom: 10, gap: 8 }}>
              <div className="message-icon">
                {message.role === "user" ? <User size={15} /> : <Sprout size={16} />}
              </div>

              <span className="message-role-badge">
                {message.role === "user" ? "Bạn" : "NutriLens AI"}
              </span>

              {message.route ? (
                <span className="badge">
                  {message.route}{message.abstained ? " · từ chối" : ""}
                </span>
              ) : null}
              {message.retrievalMs != null ? (
                <span className="badge" style={{ background: "var(--bg-2)", color: "var(--muted)" }}>
                  <Clock size={10} style={{ marginRight: 3 }} />
                  {message.retrievalMs} ms
                </span>
              ) : null}
            </div>

            {/* Content */}
            <p style={{ margin: 0, fontSize: 14, lineHeight: 1.7, color: "var(--ink-2)" }}>
              {message.content}
            </p>

            {message.evidence && <p className="muted">Nhãn {message.evidence.barcode} · phiên bản {message.evidence.version.slice(0, 8)}{message.evidence.stale && " · bản lưu cũ"}</p>}
            {/* Citations */}
            {message.citations?.length ? (
              <div style={{ marginTop: 16 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
                  <BookOpen size={13} style={{ color: "var(--accent)" }} />
                  <h3 style={{ margin: 0, fontSize: 12, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.07em", color: "var(--muted)" }}>
                    Nguồn trích dẫn
                  </h3>
                </div>
                <ul className="list">
                  {message.citations.map((citation, index) => (
                    <li key={`${citation.source}-${citation.chunk_id ?? "doc"}`}>
                      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 10 }}>
                        <strong style={{ fontSize: 13, lineHeight: 1.4 }}>
                          <span>[{index + 1}]</span>{" "}<span>{citation.title}</span>
                        </strong>
                        <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
                          {citation.fused_score != null ? (
                            <span className="badge">RRF {citation.fused_score.toFixed(4)}</span>
                          ) : null}
                          {citation.source_url ? (
                            <a
                              className="badge"
                              href={citation.source_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              style={{ textDecoration: "none", cursor: "pointer" }}
                            >
                              Nguồn ↗
                            </a>
                          ) : null}
                        </div>
                      </div>
                      <p className="muted" style={{ marginTop: 4, marginBottom: 0, fontSize: 12.5, lineHeight: 1.6 }}>
                        {citation.snippet}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </article>
        ))}

        {loading ? (
          <div className="card" style={{ padding: "20px", display: "flex", alignItems: "center", gap: 12 }}>
            <div style={{ width: 30, height: 30, borderRadius: "50%", background: "var(--accent-soft)", display: "grid", placeItems: "center", color: "var(--accent)" }}>
              <Sprout size={15} />
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>
              NutriLens AI đang truy xuất kiến thức…
            </p>
          </div>
        ) : null}
      </section>
      <form className="chat-composer" onSubmit={(event) => { event.preventDefault(); void ask(); }}>
        <label className="sr-only" htmlFor="nutrition-question">Câu hỏi của bạn</label>
        <textarea id="nutrition-question" ref={inputRef} value={question} disabled={loading}
          onChange={(event) => setQuestion(event.target.value)} onKeyDown={handleKey}
          placeholder="Bạn muốn hỏi gì về dinh dưỡng?" />
        {showBarcode && <label className="field barcode-field" id="barcode-context">
          <span>Mã vạch sản phẩm (tuỳ chọn)</span>
          <input value={barcode} onChange={(event) => { setBarcode(event.target.value); setVersion(null); }} placeholder="Ví dụ: 737628064502" />
        </label>}
        <div className="composer-actions">
          <button type="button" className="context-toggle" aria-expanded={showBarcode} aria-controls="barcode-context"
            onClick={() => setShowBarcode(!showBarcode)}>
            <Barcode size={17} />{barcode ? `Mã vạch · ${barcode}` : "Mã vạch sản phẩm"}
          </button>
          <button className="button send-button" type="submit" disabled={loading || !question.trim()} aria-label="Gửi câu hỏi" title="Gửi câu hỏi (Ctrl/⌘ + Enter)">
            <ArrowUp size={20} />
          </button>
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </form>
      {messages.length === 0 && (
        <div className="chat-suggestions" aria-label="Câu hỏi gợi ý">
          {suggestions.map((suggestion) => <button key={suggestion} type="button"
            onClick={() => { setQuestion(suggestion); inputRef.current?.focus(); }}>
            <MessageCircle size={15} />{suggestion}
          </button>)}
        </div>
      )}
    </div>
  );
}

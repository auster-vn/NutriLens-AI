"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowUp, Barcode, Sprout, User, ArrowUpRight, BookOpen, MessageCircle } from "lucide-react";
import { apiFetch, toUserMessage } from "@/lib/api";

type ChatResult = {
  product_evidence?: { barcode: string; version: string | null; source: string; stale: boolean };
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
  partial?: boolean;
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
  partial?: boolean;
  citations?: ChatResult["citations"];
  retrievalStrategy?: string;
  releaseVersion?: string | null;
  retrievalMs?: number | null;
};

const suggestions = ["100 g diếp cá có bao nhiêu calo?", "Chất xơ là gì?", "Hộp này có bao nhiêu đường?"];

export function ChatPanel() {
  const [question, setQuestion] = useState("");
  const [barcode, setBarcode] = useState("");
  const [version, setVersion] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [showBarcode, setShowBarcode] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const initialized = useRef(false);
  const busy = useRef(false);
  const latest = useRef<HTMLElement>(null);

  const send = useCallback(async (asked: string, code: string, labelVersion: string | null) => {
    setError(null);
    if (!asked || busy.current) return;
    busy.current = true;
    setLoading(true);
    setMessages((cur) => [...cur, { role: "user", content: asked }]);
    try {
      const result = await apiFetch<ChatResult>("/api/chat/stream", {
        method: "POST",
        body: JSON.stringify({ question: asked, barcode: code || null, version: labelVersion }),
      });
      setMessages((cur) => [
        ...cur,
        {
          role: "assistant",
          content: result.answer,
          route: result.route,
          abstained: result.abstained,
          partial: result.partial,
          evidence: result.product_evidence,
          citations: result.citations,
          retrievalStrategy: result.retrieval_strategy,
          releaseVersion: result.release_version,
          retrievalMs: result.retrieval_ms,
        },
      ]);
      setQuestion("");
    } catch (err) {
      setMessages((cur) => cur.slice(0, -1));
      setQuestion(asked);
      setError(toUserMessage(err, "Không thể gửi câu hỏi. Vui lòng thử lại."));
    } finally {
      busy.current = false;
      setLoading(false);
    }
  }, []);

  function ask() {
    return send(question.trim(), barcode.trim(), version);
  }

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    const params = new URLSearchParams(window.location.search);
    const linked = params.get("barcode");
    if (linked) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setBarcode(linked);
      setVersion(params.get("version"));
      setShowBarcode(true);
      setQuestion("Sản phẩm này có phù hợp với mục tiêu của tôi không?");
    } else if (params.get("food") === "diep-ca") {
      void send("Rau diếp cá", "", null);
    }
  }, [send]);

  useEffect(() => {
    const element = latest.current;
    if (element && element.getBoundingClientRect().top > window.innerHeight / 2) {
      element.scrollIntoView({ block: "start" });
    }
  }, [messages.length]);

  function handleKey(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      void ask();
    }
  }

  return (
    <div className={messages.length ? "page chat-page has-messages" : "page chat-page"}>
      <header className="chat-heading">
        <h1>Hỏi về dinh dưỡng</h1>
        <p className="muted">Tra một thực phẩm, hoặc thêm mã vạch để hỏi về nhãn sản phẩm.</p>
      </header>

      <section className="chat-thread" role="log" aria-label="Cuộc trò chuyện" aria-live="polite">
        {messages.map((message, index) => (
          <article
            ref={index === messages.length - 1 ? latest : undefined}
            className={`message ${message.role}`}
            key={`${message.role}-${index}`}
          >
            {/* Role header */}
            <div className="toolbar" style={{ marginBottom: 10, gap: 8 }}>
              <div className="message-icon">
                {message.role === "user" ? <User size={15} /> : <Sprout size={16} />}
              </div>

              <span className="message-role-badge">{message.role === "user" ? "Bạn" : "NutriLens AI"}</span>

              {message.partial ? (
                <span className="answer-status">Đã trả lời một phần</span>
              ) : message.abstained ? (
                <span className="answer-status">Cần thêm thông tin</span>
              ) : null}
            </div>
            <p className="answer-text">
              {message.content.split(/(\[\d+\])/g).map((part, i) => {
                const n = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
                return message.citations?.[n - 1] ? (
                  <a key={i} href={`#source-${index}-${n}`} aria-label={`Xem nguồn ${n}`}>
                    {part}
                  </a>
                ) : (
                  part
                );
              })}
            </p>
            {message.evidence && (
              <p className="muted">
                Nhãn {message.evidence.barcode}
                {message.evidence.version && ` · phiên bản ${message.evidence.version.slice(0, 8)}`}
                {message.evidence.stale && " · bản lưu cũ"}
              </p>
            )}
            {message.citations?.length ? (
              <section className="answer-sources">
                <h3>
                  <BookOpen size={16} aria-hidden />
                  Nguồn trích dẫn
                </h3>
                <ol>
                  {message.citations.map((source, n) => (
                    <li id={`source-${index}-${n + 1}`} key={source.source} tabIndex={-1}>
                      {source.source_url ? (
                        <a href={source.source_url} target="_blank" rel="noopener noreferrer">
                          <span>{source.title}</span>
                          <ArrowUpRight size={15} aria-hidden />
                        </a>
                      ) : (
                        <strong>{source.title}</strong>
                      )}
                      {source.snippet && (
                        <details>
                          <summary>Đọc đoạn trích</summary>
                          <blockquote>{source.snippet}</blockquote>
                        </details>
                      )}
                    </li>
                  ))}
                </ol>
              </section>
            ) : null}
            {message.retrievalMs != null && (
              <details className="trace">
                <summary>Thông tin truy xuất</summary>
                <p>Thời gian tìm nguồn {message.retrievalMs} ms</p>
                <p>Phương thức {message.retrievalStrategy}</p>
                {message.releaseVersion && <p>Phiên bản {message.releaseVersion}</p>}
              </details>
            )}
          </article>
        ))}

        {loading ? (
          <div className="card" style={{ padding: "20px", display: "flex", alignItems: "center", gap: 12 }}>
            <div
              style={{
                width: 30,
                height: 30,
                borderRadius: "50%",
                background: "var(--accent-soft)",
                display: "grid",
                placeItems: "center",
                color: "var(--accent)",
              }}
            >
              <Sprout size={15} />
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 13 }}>
              Đang tìm nguồn cho câu trả lời…
            </p>
          </div>
        ) : null}
      </section>
      <form
        className="chat-composer"
        onSubmit={(event) => {
          event.preventDefault();
          void ask();
        }}
      >
        <label className="sr-only" htmlFor="nutrition-question">
          Câu hỏi của bạn
        </label>
        <textarea
          id="nutrition-question"
          ref={inputRef}
          value={question}
          disabled={loading}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={handleKey}
          placeholder="Bạn muốn hỏi gì về dinh dưỡng?"
        />
        {showBarcode && (
          <label className="field barcode-field" id="barcode-context">
            <span>Mã vạch sản phẩm (tuỳ chọn)</span>
            <input
              disabled={loading}
              value={barcode}
              onChange={(event) => {
                setBarcode(event.target.value);
                setVersion(null);
              }}
              placeholder="Ví dụ: 737628064502"
            />
          </label>
        )}
        {barcode && showBarcode && (
          <button
            className="clear-code"
            type="button"
            disabled={loading}
            onClick={() => {
              setBarcode("");
              setVersion(null);
              setShowBarcode(false);
              inputRef.current?.focus();
            }}
          >
            Bỏ mã vạch
          </button>
        )}
        <div className="composer-actions">
          <button
            type="button"
            className="context-toggle"
            aria-expanded={showBarcode}
            aria-controls={showBarcode ? "barcode-context" : undefined}
            disabled={loading}
            onClick={() => setShowBarcode(!showBarcode)}
          >
            <Barcode size={17} />
            {barcode ? `Mã vạch · ${barcode}` : "Mã vạch sản phẩm"}
          </button>
          <button
            className="button send-button"
            type="submit"
            disabled={loading || !question.trim()}
            aria-label="Gửi câu hỏi"
            title="Gửi câu hỏi (Ctrl/⌘ + Enter)"
          >
            <ArrowUp size={20} />
          </button>
        </div>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </form>
      {messages.length === 0 && (
        <div className="chat-suggestions" aria-label="Câu hỏi gợi ý">
          {suggestions.map((suggestion) => (
            <button
              key={suggestion}
              type="button"
              onClick={() => {
                setQuestion(suggestion);
                inputRef.current?.focus();
              }}
            >
              <MessageCircle size={15} />
              {suggestion}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

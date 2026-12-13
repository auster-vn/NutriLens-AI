"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "./AuthProvider";
import { toUserMessage } from "@/lib/api";

export function AuthPanel() {
  const router = useRouter();
  const { login, register, enterDemo } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setLoading(true);
    setError(null);
    try {
      if (mode === "login") await login({ email, password });
      else await register({ email, password, display_name: displayName });
      const query = new URLSearchParams(window.location.search);
      const code = query.get("barcode"),
        version = query.get("version");
      const suffix = version && /^[a-f0-9]{64}$/.test(version) ? "?version=" + version : "";
      router.replace(code && /^\d{8,14}$/.test(code) ? "/product/" + code + suffix : "/");
    } catch (err) {
      setError(toUserMessage(err, "Không thể xác thực. Vui lòng thử lại."));
    } finally {
      setLoading(false);
    }
  }

  async function demo() {
    setLoading(true);
    setError(null);
    try {
      await enterDemo();
      router.push("/");
    } catch (err) {
      setError(toUserMessage(err, "Không thể mở phiên demo. Vui lòng thử lại."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-layout">
      <h1>{mode === "login" ? "Đăng nhập" : "Tạo tài khoản"}</h1>
      <p>Lưu nhãn đã quét, theo dõi hạn dùng và xem lại sản phẩm yêu thích.</p>
      <form
        className="auth-form"
        onSubmit={(event) => {
          event.preventDefault();
          if (!loading) void submit();
        }}
      >
        <div className="segmented" role="group" aria-label="Chế độ tài khoản">
          {(["login", "register"] as const).map((choice) => (
            <button
              key={choice}
              type="button"
              className={mode === choice ? "active" : ""}
              aria-pressed={mode === choice}
              disabled={loading}
              onClick={() => {
                setMode(choice);
                setError(null);
              }}
            >
              {choice === "login" ? "Đăng nhập" : "Tạo tài khoản"}
            </button>
          ))}
        </div>
        {mode === "register" ? (
          <label className="field">
            <span>Tên hiển thị</span>
            <input
              required
              autoComplete="name"
              placeholder="Nguyễn Văn A"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </label>
        ) : null}

        <label className="field">
          <span>Email</span>
          <input
            required
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>

        <label className="field">
          <span>Mật khẩu</span>
          <input
            required
            minLength={8}
            type="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            placeholder={mode === "login" ? "••••••••" : "Ít nhất 8 ký tự"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>

        <button className="button" type="submit" disabled={loading || !email || password.length < 8}>
          {loading ? "Đang xử lý…" : mode === "login" ? "Đăng nhập" : "Tạo tài khoản"}
        </button>

        <div className="auth-divider">
          <span>hoặc</span>
        </div>

        <button className="button secondary" type="button" onClick={demo} disabled={loading}>
          Mở tài khoản mẫu
        </button>

        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        <small>Tài khoản mẫu dùng chung. Hãy dùng tài khoản riêng để lưu thông tin cá nhân.</small>
      </form>
    </div>
  );
}

"use client";

import { ResultHeading } from "./ResultHeading";
import { useEffect, useState } from "react";

import { apiFetch, defaultProfile, toUserMessage, type TdeeResult, type UserProfile } from "@/lib/api";

import { goals, diets } from "@/lib/preferences";

const activityOptions = [
  ["sedentary", "Ít vận động - công việc ngồi nhiều"],
  ["light", "Nhẹ - tập 1-3 buổi/tuần"],
  ["moderate", "Vừa - tập 3-5 buổi/tuần"],
  ["very_active", "Cao - tập 6-7 buổi/tuần"],
  ["extra_active", "Rất cao - lao động nặng hoặc tập 2 lần/ngày"],
] as const;

export function ProfilePanel() {
  const [profile, setProfile] = useState<UserProfile>(defaultProfile);
  const [result, setResult] = useState<TdeeResult | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);

  const [customDiet, setCustomDiet] = useState(false);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState<"save" | "calculate" | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    void apiFetch<UserProfile>("/api/profile", { signal: request.signal })
      .then((data) => {
        if (request.signal.aborted) return;
        setProfile(data);
        setCustomDiet(!!data.diet && !Object.hasOwn(diets, data.diet));
        setReady(true);
      })
      .catch((err) => {
        if (!request.signal.aborted) setError(toUserMessage(err, "Không thể tải hồ sơ."));
      });
    return () => request.abort();
  }, [attempt]);

  function payload() {
    const clean = (values: string[]) => values.map((value) => value.trim()).filter(Boolean);
    return {
      ...profile,
      diet: profile.diet?.trim() || null,
      allergies: clean(profile.allergies),
      disliked_ingredients: clean(profile.disliked_ingredients),
    };
  }

  async function save() {
    setError(null);
    setMessage("");
    setBusy("save");
    try {
      const saved = await apiFetch<UserProfile>("/api/profile", {
        method: "PUT",
        body: JSON.stringify(payload()),
      });
      setProfile(saved);
      setMessage("Đã lưu hồ sơ");
    } catch (err) {
      setError(toUserMessage(err, "Không thể lưu hồ sơ."));
    } finally {
      setBusy(null);
    }
  }

  async function calculate() {
    setError(null);
    setMessage("");
    if (
      !profile.biological_sex ||
      !profile.age ||
      !profile.height_cm ||
      !profile.weight_kg ||
      !profile.activity_level
    ) {
      setError("Để tính TDEE, hãy điền giới tính, tuổi, chiều cao, cân nặng và mức vận động.");
      return;
    }
    setBusy("calculate");
    try {
      setResult(
        await apiFetch<TdeeResult>("/api/profile/tdee", { method: "POST", body: JSON.stringify(payload()) }),
      );
    } catch (err) {
      setError(toUserMessage(err, "Không thể tính TDEE."));
    } finally {
      setBusy(null);
    }
  }

  if (!ready)
    return error ? (
      <div className="page">
        <p className="error" role="alert">
          {error}
        </p>
        <button
          className="button secondary"
          onClick={() => {
            setError(null);
            setAttempt((n) => n + 1);
          }}
        >
          Thử lại
        </button>
      </div>
    ) : (
      <p role="status">Đang tải hồ sơ…</p>
    );

  const numeric = (field: keyof UserProfile, value: string) =>
    setProfile({ ...profile, [field]: value === "" ? null : Number(value) });

  return (
    <div className="page settings-page">
      <header>
        <h1>Hồ sơ dinh dưỡng</h1>
        <p>Chọn mục tiêu để đọc nhãn theo nhu cầu. Bạn có thể lưu hồ sơ mà chưa cần tính năng lượng.</p>
      </header>
      <fieldset
        disabled={!!busy}
        className="settings-fields"
        onChange={() => {
          setError(null);
          setMessage("");
          setResult(null);
        }}
      >
        <section>
          <h2>Thói quen ăn uống</h2>
          <div className="grid two">
            <label className="field">
              <span>Mục tiêu dinh dưỡng</span>
              <select value={profile.goal} onChange={(e) => setProfile({ ...profile, goal: e.target.value })}>
                {profile.goal && !Object.hasOwn(goals, profile.goal) && (
                  <option value={profile.goal}>{profile.goal}</option>
                )}
                {Object.entries(goals).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Chế độ ăn</span>
              <select
                value={customDiet ? "other" : profile.diet || "general"}
                onChange={(e) => {
                  const value = e.target.value;
                  setCustomDiet(value === "other");
                  setProfile({ ...profile, diet: value === "general" || value === "other" ? null : value });
                }}
              >
                {Object.entries(diets).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
                <option value="other">Khác</option>
              </select>
            </label>
            {customDiet && (
              <label className="field">
                <span>Chế độ ăn khác</span>
                <input
                  value={profile.diet ?? ""}
                  onChange={(e) => setProfile({ ...profile, diet: e.target.value })}
                />
              </label>
            )}
            <label className="field">
              <span>Dị ứng</span>
              <input
                value={profile.allergies.join(",")}
                placeholder="Ngăn cách bằng dấu phẩy"
                onChange={(e) => setProfile({ ...profile, allergies: e.target.value.split(",") })}
              />
            </label>
            <label className="field">
              <span>Nguyên liệu không thích</span>
              <input
                value={profile.disliked_ingredients.join(",")}
                placeholder="Ngăn cách bằng dấu phẩy"
                onChange={(e) => setProfile({ ...profile, disliked_ingredients: e.target.value.split(",") })}
              />
            </label>
            <label className="field">
              <span>Ngân sách ngày (VND)</span>
              <input
                type="number"
                value={profile.budget_daily ?? ""}
                onChange={(e) => numeric("budget_daily", e.target.value)}
              />
            </label>
          </div>
        </section>
        <section>
          <h2>Nhu cầu năng lượng</h2>
          <p>TDEE là tổng năng lượng tiêu hao ước tính trong một ngày.</p>
          <div className="profile-metrics-grid">
            <label className="field">
              <span>Giới tính sinh học</span>
              <select
                value={profile.biological_sex ?? ""}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    biological_sex: (e.target.value || null) as UserProfile["biological_sex"],
                  })
                }
              >
                <option value="">Chọn</option>
                <option value="male">Nam</option>
                <option value="female">Nữ</option>
              </select>
            </label>
            <label className="field">
              <span>Tuổi</span>
              <input
                type="number"
                min={18}
                max={100}
                value={profile.age ?? ""}
                onChange={(e) => numeric("age", e.target.value)}
              />
            </label>
            <label className="field">
              <span>Chiều cao (cm)</span>
              <input
                type="number"
                min={120}
                max={230}
                value={profile.height_cm ?? ""}
                onChange={(e) => numeric("height_cm", e.target.value)}
              />
            </label>
            <label className="field">
              <span>Cân nặng (kg)</span>
              <input
                type="number"
                min={30}
                max={350}
                step="0.1"
                value={profile.weight_kg ?? ""}
                onChange={(e) => numeric("weight_kg", e.target.value)}
              />
            </label>
            <label className="field">
              <span>Mức vận động</span>
              <select
                value={profile.activity_level ?? ""}
                onChange={(e) =>
                  setProfile({
                    ...profile,
                    activity_level: (e.target.value || null) as UserProfile["activity_level"],
                  })
                }
              >
                <option value="">Chọn mức vận động</option>
                {activityOptions.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Mục tiêu giảm (kg/tuần)</span>
              <input
                type="number"
                min={0}
                max={1.5}
                step="0.1"
                value={profile.target_weight_loss_kg_week ?? ""}
                onChange={(e) => numeric("target_weight_loss_kg_week", e.target.value)}
              />
              <small className="muted">Nhập 0 nếu bạn muốn duy trì cân nặng.</small>
            </label>
          </div>
          <div className="toolbar">
            <button className="button" onClick={() => void save()}>
              {busy === "save" ? "Đang lưu…" : "Lưu vào hồ sơ"}
            </button>
            <button className="button secondary" onClick={() => void calculate()}>
              {busy === "calculate" ? "Đang tính…" : "Tính TDEE và thâm hụt"}
            </button>
            {message ? <span role="status">{message}</span> : null}
          </div>
          {error ? (
            <p role="alert" className="error">
              {error}
            </p>
          ) : null}
        </section>

        {result ? (
          <section className="grid">
            <ResultHeading>Năng lượng ước tính</ResultHeading>
            <div className="metric-grid">
              <article className="metric">
                <span>BMR</span>
                <strong>{result.bmr_kcal}</strong>
                <small>kcal/ngày khi nghỉ</small>
              </article>
              <article className="metric">
                <span>TDEE</span>
                <strong>{result.tdee_kcal}</strong>
                <small>kcal duy trì ước tính</small>
              </article>
              <article className="metric">
                <span>Thâm hụt đề xuất</span>
                <strong>{result.recommended_deficit_kcal}</strong>
                <small>kcal/ngày</small>
              </article>
              <article className="metric">
                <span>Mục tiêu năng lượng</span>
                <strong>{result.target_calories_kcal}</strong>
                <small>kcal/ngày</small>
              </article>
            </div>
            <section className="card tdee-summary">
              <div>
                <span className="muted">Khoảng duy trì</span>
                <strong>
                  {result.maintenance_range_kcal[0]}-{result.maintenance_range_kcal[1]} kcal
                </strong>
              </div>
              <div>
                <span className="muted">Tốc độ giảm được đề xuất</span>
                <strong>{result.recommended_loss_kg_week} kg/tuần</strong>
              </div>
              <div>
                <span className="muted">Thâm hụt bạn yêu cầu</span>
                <strong>{result.requested_deficit_kcal} kcal/ngày</strong>
              </div>
            </section>
            {result.warnings.length > 0 && (
              <section className="notice warning">
                <div>
                  {result.warnings.map((warning) => (
                    <p key={warning}>{warning}</p>
                  ))}
                </div>
              </section>
            )}
          </section>
        ) : null}
      </fieldset>
    </div>
  );
}

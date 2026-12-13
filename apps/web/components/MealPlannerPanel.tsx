"use client";

import { ResultHeading } from "./ResultHeading";
import { useState } from "react";
import { AlertTriangle, PackageSearch, Target } from "lucide-react";
import { apiFetch, toUserMessage, type TdeeResult, type UserProfile } from "@/lib/api";

import { goals, diets } from "@/lib/preferences";

const mealGoals = ["general", "low_sugar", "high_protein", "weight_loss", "vegan"];

type PlannedMeal = {
  type: string;
  label: string;
  name: string;
  calories_kcal: number;
  protein_g: number;
  fiber_g: number;
  estimated_cost_vnd: number;
  reason: string;
  pantry_matches: string[];
};
type PlannedDay = { day: number; meals: PlannedMeal[] };
type MealPlan = {
  days: number;
  budget?: number | null;
  goal: string;
  diet: string;
  meals_per_day: number;
  target_calories?: number | null;
  meals: PlannedDay[];
  shopping_list: Array<{ item: string; quantity: string }>;
  estimated_nutrition: Record<string, number>;
  warnings: string[];
};

const money = new Intl.NumberFormat("vi-VN");

export function MealPlannerPanel() {
  const [days, setDays] = useState(3);
  const [budget, setBudget] = useState(450000);
  const [goal, setGoal] = useState("general");
  const [diet, setDiet] = useState("general");
  const [targetCalories, setTargetCalories] = useState(1800);
  const [excluded, setExcluded] = useState("");
  const [availableItems, setAvailableItems] = useState<string[]>([]);
  const [plan, setPlan] = useState<MealPlan | null>(null);
  const [loading, setLoading] = useState<"generate" | "pantry" | "profile" | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function generate() {
    setLoading("generate");
    setError(null);
    setNotice("");
    setPlan(null);
    try {
      setPlan(
        await apiFetch<MealPlan>("/api/meal-plan/generate", {
          method: "POST",
          body: JSON.stringify({
            days,
            budget: budget || null,
            goal,
            diet,
            meals_per_day: 3,
            target_calories: targetCalories || null,
            excluded_ingredients: excluded
              .split(",")
              .map((item) => item.trim())
              .filter(Boolean),
            available_items: availableItems,
          }),
        }),
      );
    } catch (err) {
      setError(toUserMessage(err, "Không thể tạo kế hoạch bữa ăn."));
    } finally {
      setLoading(null);
    }
  }

  async function importPantry() {
    setError(null);
    setNotice("");
    setLoading("pantry");
    try {
      const rows = await apiFetch<Array<{ product_name?: string | null; barcode: string }>>("/api/pantry");
      const items = Array.from(
        new Set(rows.map((item) => item.product_name?.trim()).filter((name): name is string => !!name)),
      ).slice(0, 12);
      setAvailableItems(items);
      setPlan(null);
      if (!items.length)
        setNotice(rows.length ? "Các sản phẩm trong tủ chưa có tên để đối chiếu." : "Tủ đồ đang trống.");
    } catch (err) {
      setError(toUserMessage(err, "Không thể đọc dữ liệu tủ đồ."));
    } finally {
      setLoading(null);
    }
  }

  async function importTdeeTarget() {
    setError(null);
    setNotice("");
    setLoading("profile");
    try {
      const profile = await apiFetch<UserProfile>("/api/profile");
      if (
        !profile.age ||
        !profile.weight_kg ||
        !profile.height_cm ||
        !profile.activity_level ||
        !profile.biological_sex
      ) {
        setError("Hãy điền thông tin tính TDEE và lưu trong Hồ sơ trước khi dùng mục tiêu này.");
        return;
      }
      const recommendation = await apiFetch<TdeeResult>("/api/profile/tdee", {
        method: "POST",
        body: JSON.stringify(profile),
      });
      setPlan(null);
      setNotice("Đã cập nhật mục tiêu năng lượng từ hồ sơ.");
      setTargetCalories(recommendation.target_calories_kcal);
      if (profile.goal) setGoal(profile.goal);
      if (profile.diet) setDiet(profile.diet);
      if (profile.budget_daily) setBudget(profile.budget_daily * days);
    } catch (err) {
      setError(toUserMessage(err, "Không thể tính TDEE từ hồ sơ."));
    } finally {
      setLoading(null);
    }
  }

  return (
    <div className="page settings-page">
      <header>
        <h1>Thực đơn theo mục tiêu</h1>
        <p>
          Chọn số ngày và ngân sách cho cả thực đơn. Bạn có thể thêm nguyên liệu trong tủ để rút gọn danh sách
          mua sắm.
        </p>
      </header>
      <fieldset
        className="settings-fields"
        disabled={!!loading}
        onChange={() => {
          setPlan(null);
          setError(null);
          setNotice("");
        }}
      >
        <div className="meal-settings">
          <label className="field">
            <span>Số ngày</span>
            <input
              type="number"
              min={1}
              max={14}
              value={days}
              onChange={(e) => setDays(Number(e.target.value))}
            />
          </label>
          <label className="field">
            <span>Ngân sách tổng (VND)</span>
            <input type="number" min={0} value={budget} onChange={(e) => setBudget(Number(e.target.value))} />
          </label>
          <label className="field">
            <span>Mục tiêu (kcal/ngày)</span>
            <input
              type="number"
              min={800}
              max={5000}
              value={targetCalories}
              onChange={(e) => setTargetCalories(Number(e.target.value))}
            />
          </label>
          <label className="field">
            <span>Mục tiêu</span>
            <select value={goal} onChange={(e) => setGoal(e.target.value)}>
              {!mealGoals.includes(goal) && (
                <option value={goal}>{Object.hasOwn(goals, goal) ? goals[goal] : goal}</option>
              )}
              {mealGoals.map((key) => (
                <option key={key} value={key}>
                  {goals[key]}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Chế độ ăn</span>
            <select value={diet} onChange={(e) => setDiet(e.target.value)}>
              {!Object.hasOwn(diets, diet) && <option value={diet}>{diet}</option>}
              {Object.entries(diets).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="field">
          <span>Nguyên liệu cần tránh (phân cách bằng dấu phẩy)</span>
          <input
            value={excluded}
            onChange={(e) => setExcluded(e.target.value)}
            placeholder="Đậu phộng, sữa, tôm"
          />
        </label>
        <div className="toolbar">
          <button className="button secondary" onClick={() => void importTdeeTarget()}>
            <Target size={16} />
            Dùng mục tiêu từ hồ sơ
          </button>
          <button className="button secondary" onClick={() => void importPantry()}>
            <PackageSearch size={16} />
            Dùng nguyên liệu trong tủ
          </button>
          <button className="button" onClick={() => void generate()} disabled={!!loading}>
            {loading === "generate" ? "Đang lập thực đơn…" : "Tạo thực đơn"}
          </button>
        </div>
        {(notice || loading === "pantry" || loading === "profile") && (
          <p role="status">{notice || "Đang tải dữ liệu…"}</p>
        )}
        {availableItems.length > 0 && (
          <div className="pantry-import">
            <p>Đã chọn từ tủ đồ</p>
            <ul>
              {availableItems.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            <button
              className="button secondary"
              onClick={() => {
                setAvailableItems([]);
                setPlan(null);
              }}
            >
              Bỏ nguyên liệu trong tủ
            </button>
          </div>
        )}
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
      </fieldset>

      {plan ? (
        <>
          <ResultHeading>Ước tính cho {plan.days} ngày</ResultHeading>
          <section className="metric-grid">
            <article className="metric">
              <span>Năng lượng</span>
              <strong>{plan.estimated_nutrition.daily_calories_kcal}</strong>
              <small>kcal/ngày</small>
            </article>
            <article className="metric">
              <span>Đạm</span>
              <strong>{money.format(plan.estimated_nutrition.daily_protein_g)} g</strong>
              <small>trung bình/ngày</small>
            </article>
            <article className="metric">
              <span>Chất xơ</span>
              <strong>{money.format(plan.estimated_nutrition.daily_fiber_g)} g</strong>
              <small>trung bình/ngày</small>
            </article>
            <article className="metric">
              <span>Chi phí dự kiến</span>
              <strong>{money.format(plan.estimated_nutrition.estimated_cost_vnd)}đ</strong>
              <small>toàn kế hoạch</small>
            </article>
          </section>
          <section className="meal-plan-layout">
            <div className="meal-days">
              {plan.meals.map((day) => (
                <article className="card meal-day" key={day.day}>
                  <div className="meal-day-heading">
                    <span>Ngày {day.day}</span>
                    <small>{day.meals.reduce((sum, meal) => sum + meal.calories_kcal, 0)} kcal</small>
                  </div>
                  <div className="meal-slot-list">
                    {day.meals.map((meal) => (
                      <div className="meal-slot" key={meal.type}>
                        <div>
                          <span className="eyebrow">{meal.label}</span>
                          <h3>{meal.name}</h3>
                          <p>{meal.reason}</p>
                        </div>
                        <div className="meal-macros">
                          <span>{meal.calories_kcal} kcal</span>
                          <span>{money.format(meal.protein_g)} g đạm</span>
                          <span>{money.format(meal.estimated_cost_vnd)}đ</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </article>
              ))}
            </div>
            <aside className="card shopping-panel">
              <h2>Danh sách mua sắm</h2>
              {availableItems.length > 0 && (
                <p className="muted">Đã trừ các nguyên liệu trùng với danh sách bạn chọn.</p>
              )}
              {!plan.shopping_list.length && <p>Danh sách mua sắm đang trống.</p>}
              <ul className="list">
                {plan.shopping_list.map((item) => (
                  <li key={`${item.item}-${item.quantity}`}>
                    <span>{item.item}</span>
                    <strong>{item.quantity}</strong>
                  </li>
                ))}
              </ul>
            </aside>
          </section>
          {plan.warnings.length ? (
            <section className="notice warning">
              <AlertTriangle size={18} />
              <div>
                <strong>Lưu ý khi áp dụng</strong>
                {plan.warnings.map((warning) => (
                  <p key={warning}>{warning}</p>
                ))}
              </div>
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

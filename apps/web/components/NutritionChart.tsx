"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type NutritionDatum = {
  label: string;
  value?: number | null;
  a?: number | null;
  b?: number | null;
};

const tooltipStyle = { backgroundColor: "var(--panel-solid)", borderColor: "var(--line)", color: "var(--ink)", borderRadius: 8 };

export function NutritionChart({ data, mode = "single" }: { data: NutritionDatum[]; mode?: "single" | "compare" }) {
  const clean = data.map((item) => ({
    ...item,
    value: item.value ?? 0,
    a: item.a ?? 0,
    b: item.b ?? 0
  }));
  return (
    <div className="chart">
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={clean} layout={mode === "single" ? "vertical" : "horizontal"} margin={{ top: 8, right: 20, bottom: 8, left: 16 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
          {mode === "single" ? (
            <>
              <XAxis stroke="var(--muted)" type="number" />
              <YAxis stroke="var(--muted)" dataKey="label" type="category" width={110} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "var(--bg-2)" }} />
              <Bar dataKey="value" fill="var(--accent)" radius={[0, 6, 6, 0]} />
            </>
          ) : (
            <>
              <XAxis stroke="var(--muted)" dataKey="label" />
              <YAxis stroke="var(--muted)" />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "var(--bg-2)" }} />
              <Bar dataKey="a" name="Product A" fill="var(--accent)" radius={[6, 6, 0, 0]} />
              <Bar dataKey="b" name="Product B" fill="var(--accent-2)" radius={[6, 6, 0, 0]} />
            </>
          )}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

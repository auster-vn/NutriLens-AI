"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";
import { applyTheme, themeKey, type Theme } from "@/lib/theme";

const choices = [
  { value: "light", label: "Sáng", icon: Sun },
  { value: "dark", label: "Tối", icon: Moon },
  { value: "system", label: "Theo hệ thống", icon: Monitor },
] as const;

function subscribe(notify: () => void) {
  applyTheme(document.documentElement.dataset.theme ?? "system");
  function onStorage(event: StorageEvent) {
    if (event.key !== themeKey && event.key !== null) return;
    applyTheme(event.newValue);
    notify();
  }
  window.addEventListener("storage", onStorage);
  window.addEventListener("nutrilens-theme-change", notify);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener("nutrilens-theme-change", notify);
  };
}

function selectTheme(value: Theme) {
  applyTheme(value);
  try { localStorage.setItem(themeKey, value); } catch { /* Session-only preference */ }
  window.dispatchEvent(new Event("nutrilens-theme-change"));
}

export function ThemePicker() {
  const theme = useSyncExternalStore(subscribe, () => document.documentElement.dataset.theme ?? "system", () => "system");
  return <div className="theme-picker" role="group" aria-label="Giao diện">
    {choices.map(({ value, label, icon: Icon }) => (
      <button type="button" key={value} title={label} aria-label={label} aria-pressed={theme === value} onClick={() => selectTheme(value)}>
        <Icon size={16} aria-hidden="true" />
      </button>
    ))}
  </div>;
}

export const themeKey = "nutrilens-theme";
export type Theme = "light" | "dark";

export function applyTheme(value: string | null | undefined) {
  const theme = value === "light" || value === "dark"
    ? value
    : window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  for (const meta of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    meta.content = theme === "dark" ? "#242321" : "#faf8f4";
  }
}

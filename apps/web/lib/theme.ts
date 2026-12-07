export const themeKey = "nutrilens-theme";
export type Theme = "system" | "light" | "dark";

export function applyTheme(value: string | null) {
  const theme = value === "light" || value === "dark" ? value : "system";
  document.documentElement.dataset.theme = theme;
  for (const meta of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    const dark = theme === "dark" || (theme === "system" && meta.media.includes("dark"));
    meta.content = dark ? "#242321" : "#faf8f4";
  }
}

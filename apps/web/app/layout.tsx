import type { Metadata, Viewport } from "next";
import { AppShell } from "@/components/AppShell";
import { AuthProvider } from "@/components/AuthProvider";
import { themeKey } from "@/lib/theme";
import "./globals.css";
import "./reading.css";

export const metadata: Metadata = {
  title: "NutriLens AI – Tra cứu món ăn và đọc nhãn",
  description: "Tra cứu món ăn theo khẩu phần, đọc nhãn và so sánh hai sản phẩm.",
  manifest: "/manifest.json",
  appleWebApp: {
    capable: true,
    title: "NutriLens AI",
    statusBarStyle: "default",
  },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#faf9f5" },
    { media: "(prefers-color-scheme: dark)", color: "#262624" },
  ],
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        {/* The hosting proxy can insert a newline before its comment, which React reads as an extra node. */}
        <script dangerouslySetInnerHTML={{ __html: `{
          const gap = document.head.querySelector("meta[charset]")?.nextSibling;
          if (gap?.nodeType === Node.TEXT_NODE && !gap.textContent.trim()) gap.remove();
        }
        try {
          var choice = localStorage.getItem("${themeKey}");
          if (choice === "light" || choice === "dark") document.documentElement.dataset.theme = choice;
        } catch {}` }} />
      </head>
      <body>
        {process.env.NUTRILENS_REVIEW_INSTANCE === "1" && <p role="note" style={{ textAlign: "center", margin: 0, padding: 8 }}>Bản thử riêng · Bản nháp nhãn được lưu trên thiết bị. Lịch sử trên máy chủ có thể được đặt lại.</p>}
        <AuthProvider>
          <AppShell>{children}</AppShell>
        </AuthProvider>
      </body>
    </html>
  );
}

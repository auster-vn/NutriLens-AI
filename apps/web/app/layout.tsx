import type { Metadata, Viewport } from "next";
import { AppShell } from "@/components/AppShell";
import { AuthProvider } from "@/components/AuthProvider";
import { themeKey } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "NutriLens AI – Thông tin dinh dưỡng thông minh",
  description: "Quét mã vạch thực phẩm, phân tích dinh dưỡng và hỏi trợ lý AI về sức khoẻ",
  manifest: "/manifest.json",
  appleWebApp: {
    capable: true,
    title: "NutriLens AI",
    statusBarStyle: "default",
  },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#faf8f4" },
    { media: "(prefers-color-scheme: dark)", color: "#242321" },
  ],
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: `try {
          var choice = localStorage.getItem("${themeKey}");
          if (choice === "light" || choice === "dark") document.documentElement.dataset.theme = choice;
        } catch {}` }} />
      </head>
      <body>
        {process.env.NUTRILENS_REVIEW_INSTANCE === "1" && <p role="note" style={{ textAlign: "center", margin: 0, padding: 8 }}>Bản thử riêng · Dữ liệu có thể được đặt lại khi máy chủ khởi động.</p>}
        <AuthProvider>
          <AppShell>{children}</AppShell>
        </AuthProvider>
      </body>
    </html>
  );
}

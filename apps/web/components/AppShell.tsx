"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment, useRef } from "react";
import { LogOut, X } from "lucide-react";
import { ThemePicker } from "./ThemePicker";
import { useAuth } from "./AuthProvider";

const nav = [
  { href: "/", label: "Tổng quan" },
  { href: "/scan", label: "Quét mã" },
  { href: "/chat", label: "Chat AI" },
  { href: "/compare", label: "So sánh" },
  { href: "/pantry", label: "Tủ đồ" },
  { href: "/favorites", label: "Yêu thích" },
  { href: "/meal-planner", label: "Bữa ăn" },
  { href: "/profile", label: "Hồ sơ" },
];

const protectedRoutes = ["/pantry", "/favorites", "/meal-planner", "/profile"];
const mobileTabs = [
  { href: "/", label: "Tổng quan" },
  { href: "/scan", label: "Quét" },
  { href: "/chat", label: "Chat AI" },
  { href: "/compare", label: "So sánh" },
];
const mobileMore = nav.filter((item) => !mobileTabs.some((tab) => tab.href === item.href));

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, loading, logout } = useAuth();
  const menu = useRef<HTMLDialogElement>(null);
  if (pathname.startsWith("/admin")) {
    return (
      <div className="admin-workspace">
        <header className="admin-topbar">
          <Link href="/admin" className="admin-brand">
            NutriLens Control Plane
          </Link>
          <div className="admin-topbar-actions">
            <span>Knowledge & Data Operations</span>
            <ThemePicker />
            <Link href="/" className="button secondary">
              Về ứng dụng
            </Link>
          </div>
        </header>
        <main className="admin-main">{children}</main>
      </div>
    );
  }
  const protectedRoute = protectedRoutes.some((r) => pathname.startsWith(r));

  const initials = user?.display_name ? user.display_name.slice(0, 2).toUpperCase() : "?";

  return (
    <>
      <aside className="sidebar">
        <Link href="/" className="brand">
          NutriLens
        </Link>

        <nav aria-label="Chức năng">
          {nav.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Fragment key={item.href}>
                {item.href === "/" && <span className="nav-section-label">Tra cứu</span>}
                {item.href === "/pantry" && <span className="nav-section-label">Cá nhân</span>}
                <Link
                  aria-current={active ? "page" : undefined}
                  href={item.href}
                  className={active ? "active" : ""}
                >
                  {item.label}
                </Link>
              </Fragment>
            );
          })}
        </nav>

        <div className="account-block">
          {user ? (
            <>
              <div className="account-avatar">{initials}</div>
              <div className="account-copy">
                <strong>{user.display_name}</strong>
                <span>{user.email}</span>
              </div>
              <button
                className="icon-button"
                aria-label="Đăng xuất"
                title="Đăng xuất"
                onClick={() => void logout()}
              >
                <LogOut size={15} />
              </button>
            </>
          ) : (
            <Link href="/auth" className="account-link">
              <span>Đăng nhập</span>
            </Link>
          )}
        </div>
      </aside>

      <header className="workspace-bar mobile-header">
        <Link href="/" className="mobile-brand" aria-label="NutriLens - Tổng quan">
          <span>NutriLens</span>
        </Link>
        <div className="bar-actions">
          <ThemePicker />
          <div className="mobile-account">
            {user ? (
              <Link href="/profile" className="mobile-avatar" aria-label="Mở hồ sơ">
                {initials}
              </Link>
            ) : (
              <Link href="/auth">Đăng nhập</Link>
            )}
          </div>
        </div>
      </header>

      <main className="shell">
        {loading && protectedRoute ? <WorkspaceSkeleton /> : null}

        {!loading && protectedRoute && !user ? (
          <section className="auth-gate">
            <h1>Đăng nhập để tiếp tục</h1>
            <p className="muted">Dữ liệu dinh dưỡng cá nhân được lưu trữ theo từng tài khoản.</p>
            <Link href="/auth" className="button">
              Tiếp tục
            </Link>
          </section>
        ) : null}

        {!protectedRoute || (!loading && user) ? children : null}
      </main>

      <nav className="mobile-bottom-nav" aria-label="Điều hướng chính">
        {mobileTabs.map((item) => {
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={active ? "active" : ""}
              aria-current={active ? "page" : undefined}
            >
              {item.label}
            </Link>
          );
        })}
        <button
          type="button"
          className={mobileMore.some((item) => item.href === pathname) ? "active" : ""}
          onClick={() => menu.current?.showModal()}
          aria-haspopup="dialog"
          aria-controls="mobile-more-menu"
        >
          Thêm
        </button>
      </nav>
      <dialog
        ref={menu}
        className="mobile-dialog"
        id="mobile-more-menu"
        aria-label="Điều hướng bổ sung"
        onClick={(event) => {
          if (event.target === event.currentTarget) menu.current?.close();
        }}
      >
        <div className="mobile-sheet">
          <div className="mobile-sheet-heading">
            <h2>Thêm chức năng</h2>
            <button className="icon-button" onClick={() => menu.current?.close()} aria-label="Đóng menu">
              <X size={18} />
            </button>
          </div>
          <div className="mobile-menu-grid">
            {mobileMore.map((item) => (
              <Link key={item.href} href={item.href} onClick={() => menu.current?.close()}>
                {item.label}
              </Link>
            ))}
          </div>
          <div className="mobile-account-row">
            {user ? (
              <>
                <div className="mobile-avatar">{initials}</div>
                <div>
                  <strong>{user.display_name}</strong>
                  <small>{user.email}</small>
                </div>
                <button
                  className="button secondary"
                  onClick={() => {
                    menu.current?.close();
                    void logout();
                  }}
                >
                  Đăng xuất
                </button>
              </>
            ) : (
              <Link href="/auth" onClick={() => menu.current?.close()} className="button">
                Đăng nhập
              </Link>
            )}
          </div>
        </div>
      </dialog>
    </>
  );
}

function WorkspaceSkeleton() {
  return (
    <div className="page workspace-skeleton" aria-label="Đang tải dữ liệu tài khoản" aria-busy="true">
      <div className="skeleton-line wide" />
      <div className="skeleton-line medium" />
      <section className="card skeleton-card">
        <div className="skeleton-line short" />
        <div className="skeleton-block" />
      </section>
    </div>
  );
}

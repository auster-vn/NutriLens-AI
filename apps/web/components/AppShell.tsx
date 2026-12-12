"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Fragment, useRef } from "react";
import {
  BarChart3,
  MessagesSquare,
  Columns2,
  Heart,
  LayoutDashboard,
  LogIn,
  LogOut,
  Menu,
  X,
  ChevronRight,
  PackageOpen,
  ScanLine,
  Soup,
  User,
  Sprout,
} from "lucide-react";
import { ThemePicker } from "./ThemePicker";
import { useAuth } from "./AuthProvider";

const nav = [
  { href: "/", label: "Tổng quan", icon: LayoutDashboard },
  { href: "/scan", label: "Quét mã", icon: ScanLine },
  { href: "/chat", label: "Chat AI", icon: MessagesSquare },
  { href: "/compare", label: "So sánh", icon: Columns2 },
  { href: "/pantry", label: "Tủ đồ", icon: PackageOpen },
  { href: "/favorites", label: "Yêu thích", icon: Heart },
  { href: "/meal-planner", label: "Bữa ăn", icon: Soup },
  { href: "/profile", label: "Hồ sơ", icon: User },
];

const protectedRoutes = ["/pantry", "/favorites", "/meal-planner", "/profile"];
const mobileTabs = [
  { href: "/", label: "Tổng quan", icon: LayoutDashboard },
  { href: "/scan", label: "Quét", icon: ScanLine },
  { href: "/chat", label: "Chat AI", icon: MessagesSquare },
  { href: "/compare", label: "So sánh", icon: Columns2 },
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
            <BarChart3 size={18} />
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

  const currentPage =
    nav.find((item) => item.href === pathname)?.label ??
    (pathname.startsWith("/product/") ? "Chi tiết sản phẩm" : "Tài khoản");

  return (
    <>
      <aside className="sidebar">
        <Link href="/" className="brand">
          <span className="brand-icon">
            <Sprout size={21} aria-hidden />
          </span>
          NutriLens
        </Link>

        <nav aria-label="Chức năng">
          {nav.map((item) => {
            const Icon = item.icon;
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Fragment key={item.href}>
                {item.href === "/" && <span className="nav-section-label">Tra cứu</span>}
                {item.href === "/pantry" && <span className="nav-section-label">Cá nhân</span>}
                <Link
                  aria-current={active ? "page" : undefined}
                  href={item.href}
                  title={item.label}
                  className={active ? "active" : ""}
                >
                  <Icon aria-hidden size={18} />
                  <span>{item.label}</span>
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
              <button className="icon-button" title="Đăng xuất" onClick={() => void logout()}>
                <LogOut size={15} />
              </button>
            </>
          ) : (
            <Link href="/auth" className="account-link">
              <span className="guest-avatar">
                <User size={17} />
              </span>
              <span>Đăng nhập</span>
              <ChevronRight className="account-chevron" size={15} />
            </Link>
          )}
        </div>
      </aside>

      <header className="workspace-bar mobile-header">
        <div className="breadcrumb">
          <Link href="/">NutriLens</Link>
          <ChevronRight size={13} />
          <strong>{currentPage}</strong>
        </div>
        <Link href="/" className="mobile-brand" aria-label="NutriLens - Tổng quan">
          <span className="brand-icon">
            <Sprout size={21} aria-hidden />
          </span>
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
              <Link href="/auth" className="icon-button" aria-label="Đăng nhập">
                <LogIn size={17} />
              </Link>
            )}
          </div>
        </div>
      </header>

      <main className="shell">
        {loading && protectedRoute ? <WorkspaceSkeleton /> : null}

        {!loading && protectedRoute && !user ? (
          <section className="auth-gate animate-fade-in">
            <User size={32} strokeWidth={1.5} />
            <h1>Đăng nhập để tiếp tục</h1>
            <p className="muted">Dữ liệu dinh dưỡng cá nhân được lưu trữ theo từng tài khoản.</p>
            <Link href="/auth" className="button">
              <LogIn size={16} />
              Tiếp tục
            </Link>
          </section>
        ) : null}

        {!protectedRoute || (!loading && user) ? children : null}
      </main>

      <nav className="mobile-bottom-nav" aria-label="Điều hướng chính">
        {mobileTabs.map((item) => {
          const Icon = item.icon;
          const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={active ? "active" : ""}
              aria-current={active ? "page" : undefined}
            >
              <Icon size={21} />
              <span>{item.label}</span>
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
          <Menu size={21} />
          <span>Thêm</span>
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
            <div>
              <h2>Thêm chức năng</h2>
            </div>
            <button className="icon-button" onClick={() => menu.current?.close()} aria-label="Đóng menu">
              <X size={18} />
            </button>
          </div>
          <div className="mobile-menu-grid">
            {mobileMore.map((item) => {
              const Icon = item.icon;
              return (
                <Link key={item.href} href={item.href} onClick={() => menu.current?.close()}>
                  <span>
                    <Icon size={20} />
                  </span>
                  <strong>{item.label}</strong>
                </Link>
              );
            })}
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
                  <LogOut size={16} />
                  Đăng xuất
                </button>
              </>
            ) : (
              <Link href="/auth" onClick={() => menu.current?.close()} className="button">
                <LogIn size={16} />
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

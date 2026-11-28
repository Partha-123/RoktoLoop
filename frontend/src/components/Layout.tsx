import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { num } from "../lib/format";
import type { Lang } from "../lib/types";
import { cx, Logo, Shell } from "./ui";

export function LangSwitch({ dark }: { dark?: boolean }) {
  const { i18n, t } = useTranslation();
  const { setLang } = useAuth();
  const cur = i18n.language as Lang;
  return (
    <div role="group" aria-label={t("lang.label")} className={cx("inline-flex rounded-full p-1 text-sm", dark ? "bg-white/10" : "bg-surface")}>
      {(["bn", "en"] as Lang[]).map((l) => (
        <button key={l} onClick={() => setLang(l)} aria-pressed={cur === l} lang={l}
          className={cx("min-h-[36px] rounded-full px-3 font-medium transition",
            cur === l ? (dark ? "bg-white text-ink" : "bg-white text-ink shadow-sm") : dark ? "text-white/70" : "text-ink/60")}>
          {l === "bn" ? "বাংলা" : "English"}
        </button>
      ))}
    </div>
  );
}

function Bell() {
  const { me } = useAuth();
  const { i18n, t } = useTranslation();
  const loc = useLocation();
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!me) return;
    let alive = true;
    const load = () => api.get<{ unread: number }>("/api/notifications").then((r) => alive && setUnread(r.unread)).catch(() => {});
    load();
    const id = setInterval(load, 60000);
    return () => { alive = false; clearInterval(id); };
  }, [me, loc.pathname]);
  if (!me) return null;
  return (
    <Link to="/notifications" className="relative grid h-11 w-11 place-items-center rounded-full hover:bg-surface" aria-label={`${t("nav.notifications")} (${unread})`}>
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 21h4" strokeLinecap="round" /></svg>
      {unread > 0 && <span className="absolute right-1 top-1 grid h-5 min-w-5 place-items-center rounded-full bg-brand-600 px-1 text-[11px] font-semibold text-white">{num(unread > 99 ? 99 : unread, i18n.language as Lang)}</span>}
    </Link>
  );
}

const NAV = [
  ["/requests", "nav.requests"], ["/find-donors", "nav.findDonors"], ["/hospitals", "nav.hospitals"],
  ["/how-it-works", "nav.howItWorks"], ["/donate-info", "nav.donate"],
] as const;

function MenuOverlay({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const { me, logout } = useAuth();
  const nav = useNavigate();
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", k);
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", k); document.body.style.overflow = ""; };
  }, [open, onClose]);
  if (!open) return null;
  const items: [string, string][] = [["/", "nav.home"], ...(NAV as readonly (readonly [string, string])[]).map(([a, b]) => [a, b] as [string, string]), ...(me ? [["/dashboard", "nav.dashboard"], ["/settings", "nav.settings"]] as [string, string][] : [])];
  if (me && (me.role === "admin" || me.role === "volunteer")) items.push(["/admin", "nav.admin"]);
  return (
    <div role="dialog" aria-modal="true" aria-label={t("nav.menu")} className="fixed inset-0 z-50 flex flex-col bg-ink text-white">
      <Shell className="flex items-center justify-between py-4">
        <Logo dark />
        <button onClick={onClose} className="inline-flex min-h-[44px] items-center gap-2 rounded-control border border-white/20 px-4 text-xs font-medium uppercase tracking-wide text-white/80">✕ {t("nav.close")}</button>
      </Shell>
      <Shell className="flex-1 overflow-y-auto py-6">
        <ul className="flex flex-col gap-1">
          {items.map(([to, key], i) => (
            <li key={to}>
              <NavLink to={to} onClick={onClose} className="group flex items-baseline gap-4 py-2 text-3xl font-semibold tracking-tight sm:text-5xl">
                <span className="text-base font-normal text-white/30 group-hover:text-[#FF6B7A]">0{i + 1}</span>
                <span className="text-white/75 group-hover:text-white">{t(key)}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      </Shell>
      <Shell className="flex flex-col gap-4 border-t border-white/10 py-5 sm:flex-row sm:items-center sm:justify-between">
        <LangSwitch dark />
        {me ? <button className="text-sm text-white/70 underline" onClick={async () => { await logout(); onClose(); nav("/"); }}>{t("nav.logout")}</button>
          : <Link to="/login" onClick={onClose} className="text-sm text-white/80 underline">{t("nav.login")}</Link>}
      </Shell>
    </div>
  );
}

function Header() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-40 border-b border-line/80 bg-white/90 backdrop-blur">
      <Shell className="flex h-16 items-center justify-between gap-3">
        <Link to="/" aria-label="RoktoLoop home"><Logo /></Link>
        <nav aria-label="Main" className="hidden xl:block">
          <ul className="flex items-center gap-6 text-sm font-medium">
            {NAV.map(([to, k]) => <li key={to}><NavLink to={to} className={({ isActive }) => cx("whitespace-nowrap py-2 hover:text-brand-600", isActive && "text-brand-600")}>{t(k)}</NavLink></li>)}
          </ul>
        </nav>
        <div className="flex items-center gap-1 sm:gap-2">
          <div className="hidden md:block"><LangSwitch /></div>
          <Bell />
          {me ? (
            <Link to="/dashboard" className="hidden min-h-[44px] items-center whitespace-nowrap rounded-full px-3 text-sm font-medium hover:bg-surface sm:inline-flex">{t("nav.dashboard")}</Link>
          ) : (
            <Link to="/login" className="hidden min-h-[44px] items-center rounded-full px-3 text-sm font-medium hover:bg-surface sm:inline-flex">{t("nav.login")}</Link>
          )}
          <Link to="/requests/new" className="inline-flex min-h-[44px] items-center whitespace-nowrap rounded-full bg-brand-600 px-3 text-sm sm:px-4 font-semibold text-white hover:bg-brand-700">{t("nav.needBlood")}</Link>
          <button onClick={() => setOpen(true)} aria-label={t("nav.menu")} aria-expanded={open}
            className="grid h-11 w-11 place-items-center rounded-full hover:bg-surface xl:hidden">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden><path d="M4 6h16M4 12h16M4 18h16" /></svg>
          </button>
        </div>
      </Shell>
      <MenuOverlay open={open} onClose={() => setOpen(false)} />
    </header>
  );
}

function Footer() {
  const { t } = useTranslation();
  const col = (title: string, links: [string, string][]) => (
    <div>
      <h2 className="mb-3 text-xs uppercase tracking-wide text-white/40">{title}</h2>
      <ul className="flex flex-col gap-2 text-sm">{links.map(([to, k]) => <li key={to}><Link to={to} className="text-white/65 hover:text-white">{t(k)}</Link></li>)}</ul>
    </div>
  );
  return (
    <footer className="relative mt-16 overflow-hidden rounded-t-[2rem] bg-ink text-white">
      <Shell className="relative z-10 pb-10 pt-14">
        <div className="flex flex-col gap-6 border-b border-white/10 pb-10 lg:flex-row lg:items-end lg:justify-between">
          <p className="max-w-[18ch] text-3xl font-semibold tracking-tight sm:text-4xl">{t("home.ctaTitle")}</p>
          <div className="flex flex-wrap gap-3">
            <Link to="/requests/new" className="inline-flex min-h-[44px] items-center rounded-full bg-brand-600 px-5 text-sm font-semibold">{t("nav.needBlood")}</Link>
            <Link to="/register" className="inline-flex min-h-[44px] items-center rounded-full bg-white px-5 text-sm font-semibold text-ink">{t("nav.register")}</Link>
          </div>
        </div>
        <div className="grid gap-10 py-10 sm:grid-cols-2 lg:grid-cols-4">
          <div><Logo dark /><p className="mt-3 max-w-xs text-sm text-white/55">{t("footer.tagline")}</p></div>
          {col(t("footer.platform"), [["/requests", "nav.requests"], ["/find-donors", "nav.findDonors"], ["/hospitals", "nav.hospitals"], ["/how-it-works", "nav.howItWorks"]])}
          {col(t("footer.help"), [["/donate-info", "nav.donate"], ["/faq", "faq.title"], ["/contact", "contact.title"], ["/about", "nav.about"]])}
          {col(t("footer.legal"), [["/privacy", "privacy.title"], ["/terms", "terms.title"]])}
        </div>
        <div className="flex flex-col gap-2 border-t border-white/10 pt-6 text-xs text-white/45 sm:flex-row sm:justify-between">
          <span>{t("footer.rights")}</span><span className="font-medium text-white/70">{t("footer.emergency")}</span>
        </div>
      </Shell>
      <div aria-hidden className="pointer-events-none absolute inset-x-0 -bottom-6 select-none text-center text-[18vw] font-bold leading-none text-white/[0.04]">ROKTOLOOP</div>
    </footer>
  );
}

export function DemoBanner() {
  const { meta } = useAuth();
  const { t } = useTranslation();
  if (!meta?.demo_mode) return null;
  return <div className="bg-hope/20 px-4 py-2 text-center text-xs font-medium text-ink">{t("demoBanner")}</div>;
}

export default function Layout({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  const loc = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [loc.pathname]);
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only z-50 rounded-control bg-ink px-4 py-2 text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4">{t("skip")}</a>
      <DemoBanner />
      <Header />
      <main id="main" className="flex-1">{children ?? <Outlet />}</main>
      <Footer />
    </div>
  );
}

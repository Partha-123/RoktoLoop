import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { num } from "../lib/format";
import type { Lang } from "../lib/types";
import { LangSwitch } from "./LangSwitch";
import { OptionsMenu } from "./OptionsMenu";
import { cx, Logo, Shell } from "./ui";

/** Unread notifications, shared by the bell and the options menu. */
function useUnread() {
  const { me } = useAuth();
  const loc = useLocation();
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!me) { setUnread(0); return; }
    let alive = true;
    const load = () => api.get<{ unread: number }>("/api/notifications").then((r) => alive && setUnread(r.unread)).catch(() => {});
    load();
    const id = setInterval(load, 60000);
    return () => { alive = false; clearInterval(id); };
  }, [me, loc.pathname]);
  return unread;
}

function Bell({ unread }: { unread: number }) {
  const { me } = useAuth();
  const { i18n, t } = useTranslation();
  return (
    <Link to={me ? "/notifications" : "/login?next=%2Fnotifications"} className="relative grid h-11 w-9 shrink-0 sm:w-11 place-items-center rounded-full hover:bg-surface" aria-label={me ? `${t("nav.notifications")} (${unread})` : `${t("nav.notifications")} — ${t("optionsMenu.loginFirst")}`}>
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 21h4" strokeLinecap="round" /></svg>
      {unread > 0 && <span className="absolute right-1 top-1 grid h-5 min-w-5 place-items-center rounded-full bg-brand-600 px-1 text-[11px] font-semibold text-white">{num(unread > 99 ? 99 : unread, i18n.language as Lang)}</span>}
    </Link>
  );
}

const NAV = [
  ["/requests", "nav.requests"], ["/find-donors", "nav.findDonors"], ["/hospitals", "nav.hospitals"],
  ["/how-it-works", "nav.howItWorks"], ["/donate-info", "nav.donate"],
] as const;

function Header() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const unread = useUnread();
  return (
    <header className="sticky top-0 z-40 border-b border-line/80 bg-white/90 backdrop-blur">
      <Shell className="flex h-16 items-center justify-between gap-3">
        <Link to="/" aria-label="RoktoLoop home" className="max-[359px]:[&_span_span]:hidden"><Logo /></Link>
        <nav aria-label="Main" className="hidden xl:block">
          <ul className="flex items-center gap-6 text-sm font-medium">
            {NAV.map(([to, k]) => <li key={to}><NavLink to={to} className={({ isActive }) => cx("whitespace-nowrap py-2 hover:text-brand-600", isActive && "text-brand-600")}>{t(k)}</NavLink></li>)}
          </ul>
        </nav>
        <div className="flex items-center gap-1 sm:gap-2">
          <div className="hidden md:block"><LangSwitch /></div>
          <Bell unread={unread} />
          {me ? (
            <Link to="/dashboard" className="hidden min-h-[44px] items-center whitespace-nowrap rounded-full px-3 text-sm font-medium hover:bg-surface sm:inline-flex">{t("nav.dashboard")}</Link>
          ) : (
            <Link to="/login" className="hidden min-h-[44px] items-center rounded-full px-3 text-sm font-medium hover:bg-surface sm:inline-flex">{t("nav.login")}</Link>
          )}
          <Link to="/requests/new" className="inline-flex min-h-[44px] items-center whitespace-nowrap rounded-full bg-brand-600 px-3 text-sm sm:px-4 font-semibold text-white hover:bg-brand-700">{t("nav.needBlood")}</Link>
          <OptionsMenu unread={unread} />
        </div>
      </Shell>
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
      {/* An SVG scales with the footer, and textLength fits the word to it in any font, so no letter is ever cut off. */}
      <svg aria-hidden viewBox="0 0 1000 112" className="pointer-events-none absolute inset-x-0 bottom-2 z-0 w-full select-none">
        <text x="20" y="110" textLength="960" lengthAdjust="spacingAndGlyphs" fontSize="151" fontWeight="700" fill="currentColor" fillOpacity="0.05">ROKTOLOOP</text>
      </svg>
    </footer>
  );
}

export function DemoBanner() {
  const { meta } = useAuth();
  const { t } = useTranslation();
  if (!meta?.demo_mode) return null;
  return <div className="bg-hope/20 px-4 py-2 text-center text-xs font-medium text-ink">{t("demoBanner")}</div>;
}

/** Scroll to #section links. Pages load data first, so keep aligning for a moment unless the user takes over. */
function useHashScroll() {
  const { hash, key } = useLocation();
  useEffect(() => {
    if (!hash) return;
    const stop = () => { clearInterval(id); for (const e of ["wheel", "touchmove", "keydown"]) window.removeEventListener(e, stop); };
    const go = () => document.getElementById(hash.slice(1))?.scrollIntoView({ block: "start" });
    let n = 0;
    const id = setInterval(() => { go(); if (++n >= 15) stop(); }, 150);
    for (const e of ["wheel", "touchmove", "keydown"]) window.addEventListener(e, stop, { passive: true });
    return stop;
  }, [hash, key]);
}

export default function Layout({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  const loc = useLocation();
  useEffect(() => { if (!loc.hash) window.scrollTo(0, 0); }, [loc.pathname]); // eslint-disable-line react-hooks/exhaustive-deps
  useHashScroll();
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

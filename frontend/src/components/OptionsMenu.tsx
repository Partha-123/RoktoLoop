import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../lib/auth";
import { num } from "../lib/format";
import type { Lang } from "../lib/types";
import { LangSwitch } from "./LangSwitch";
import { cx, errorText } from "./ui";

/* One 24px outline icon set, so every item has the same size and stroke. */
const ICON = {
  home: "M3 11l9-8 9 8M5 9.5V21h14V9.5M10 21v-6h4v6",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16.5 16.5L21 21",
  drop: "M12 3s7 7.5 7 12a7 7 0 0 1-14 0c0-4.5 7-12 7-12z",
  list: "M9 4h6v3H9zM9 5.5H5V21h14V5.5h-4M9 12h6M9 16h6",
  hospital: "M5 21V4h14v17M3 21h18M12 7v6M9 10h6M10 21v-4h4v4",
  user: "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-4 3.5-6 8-6s8 2 8 6",
  edit: "M4 20l1-5L16 4l4 4L9 19zM14 6l4 4",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
  lock: "M6 11h12v10H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
  bell: "M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 21h4",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 3",
  help: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .8-1 1.7M12 17h.01",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v6M12 7.5h.01",
  book: "M4 5h6a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H4zM20 5h-6a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h6z",
  shield: "M12 3l8 3v6c0 5-3.5 7.5-8 9-4.5-1.5-8-4-8-9V6z",
  refresh: "M20 5v5h-5M20 10a8 8 0 1 0 0 5",
  close: "M6 6l12 12M18 6L6 18",
  logout: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
  login: "M14 4h5v16h-5M10 8l4 4-4 4M14 12H4",
} as const;
type IconName = keyof typeof ICON;
const Icon = ({ name }: { name: IconName }) => (
  <svg viewBox="0 0 24 24" className="h-5 w-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d={ICON[name]} />
  </svg>
);

interface Item { to: string; key: string; icon: IconName; auth?: boolean }
const SECTIONS: { title: string; items: Item[] }[] = [
  { title: "optionsMenu.navigation", items: [
    { to: "/", key: "nav.home", icon: "home" },
    { to: "/find-donors", key: "nav.findDonors", icon: "search" },
    { to: "/requests", key: "optionsMenu.bloodRequests", icon: "list" },
    { to: "/hospitals", key: "nav.hospitals", icon: "hospital" },
    { to: "/donor/profile", key: "nav.profile", icon: "drop", auth: true },
  ] },
  { title: "optionsMenu.account", items: [
    { to: "/dashboard", key: "nav.dashboard", icon: "list", auth: true },
    { to: "/profile", key: "optionsMenu.myProfile", icon: "user", auth: true },
    { to: "/profile#edit", key: "optionsMenu.editProfile", icon: "edit", auth: true },
    { to: "/settings", key: "nav.settings", icon: "settings", auth: true },
    { to: "/settings#privacy", key: "optionsMenu.privacyLocation", icon: "lock", auth: true },
  ] },
  { title: "optionsMenu.activity", items: [
    { to: "/notifications", key: "nav.notifications", icon: "bell", auth: true },
    { to: "/dashboard#requests", key: "optionsMenu.myRequests", icon: "list", auth: true },
    { to: "/donor/donations", key: "features:donations.title", icon: "clock", auth: true },
    { to: "/staff", key: "optionsMenu.hospitalStaff", icon: "hospital", auth: true },
  ] },
  { title: "optionsMenu.support", items: [
    { to: "/contact", key: "optionsMenu.help", icon: "help" },
    { to: "/how-it-works", key: "nav.howItWorks", icon: "book" },
    { to: "/donate-info", key: "nav.donate", icon: "drop" },
    { to: "/about", key: "optionsMenu.about", icon: "info" },
  ] },
];
const HASHED = SECTIONS.flatMap((s) => s.items).filter((i) => i.to.includes("#")).map((i) => i.to);

/** Exactly one item is current: a section link wins over the page that contains it. */
export function isCurrent(to: string, pathname: string, hash: string): boolean {
  if (to.includes("#")) return to === pathname + hash;
  if (HASHED.includes(pathname + hash)) return false;
  return to === "/" ? pathname === "/" : pathname === to || pathname.startsWith(`${to}/`);
}

const itemClass = "flex min-h-[44px] sm:[@media(pointer:fine)]:min-h-[36px] w-full items-center gap-3 rounded-control px-3 py-1.5 text-left text-sm font-medium transition-colors";
const isSheet = () => !!window.matchMedia?.("(max-width: 639px)").matches;

export function OptionsMenu({ unread }: { unread: number }) {
  const { t, i18n } = useTranslation();
  const { me, logout } = useAuth();
  const lang = i18n.language as Lang;
  const loc = useLocation();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState({ top: 0, right: 0, sheet: false });
  const [err, setErr] = useState<unknown>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  const close = useCallback((returnFocus = true) => { setOpen(false); if (returnFocus) btn.current?.focus(); }, []);
  const place = useCallback(() => {
    const r = btn.current?.getBoundingClientRect();
    if (r) setPos({ top: Math.max(8, r.bottom + 8), right: Math.max(8, document.documentElement.clientWidth - r.right), sheet: isSheet() });
  }, []);

  // Any navigation (including back/forward) closes the menu.
  useEffect(() => { setOpen(false); }, [loc.key]);

  useLayoutEffect(() => {
    if (!open) return;
    setErr(null);
    place();
    const outside = (e: PointerEvent) => {
      const n = e.target as Node;
      if (!panel.current?.contains(n) && !btn.current?.contains(n)) close(false);
    };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); close(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, { passive: true });
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place);
    };
  }, [open, close, place]);

  // Focus the panel once on opening, so a screen reader announces it and arrow keys work.
  useEffect(() => { if (open) panel.current?.focus({ preventScroll: true }); }, [open]);

  // The phone sheet covers the page, so the page behind it must not scroll.
  useEffect(() => {
    if (!open || !pos.sheet) return;
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = before; };
  }, [open, pos.sheet]);

  function onKey(e: ReactKeyboardEvent) {
    const els = [...(panel.current?.querySelectorAll<HTMLElement>("a[href],button") ?? [])].filter((x) => x.getClientRects().length || !x.closest(".md\\:hidden"));
    if (!els.length) return;
    const i = els.indexOf(document.activeElement as HTMLElement);
    const go = (n: number) => { e.preventDefault(); els[(n + els.length) % els.length].focus(); };
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i <= 0 ? -1 : i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(-1);
    else if (e.key === "Tab" && !e.shiftKey && i === els.length - 1) go(0);
    else if (e.key === "Tab" && e.shiftKey && i <= 0) go(-1);
  }

  const link = (it: Item) => {
    const locked = !!it.auth && !me;
    const on = !locked && isCurrent(it.to, loc.pathname, loc.hash);
    return (
      <li key={it.to}>
        <Link to={locked ? `/login?next=${encodeURIComponent(it.to)}` : it.to} onClick={() => close()} aria-current={on ? "page" : undefined}
          className={cx(itemClass, on ? "bg-brand-50 text-brand-700" : "text-ink hover:bg-surface")}>
          <span className={on ? "text-brand-600" : "text-muted"}><Icon name={it.icon} /></span>
          <span className="min-w-0 flex-1">{t(it.key)}</span>
          {locked && <span className="text-xs font-normal text-muted">{t("optionsMenu.loginFirst")}</span>}
          {it.to === "/notifications" && me && unread > 0 && (
            <span className="grid h-5 min-w-5 place-items-center rounded-full bg-brand-600 px-1 text-[11px] font-semibold text-white" aria-label={t("optionsMenu.unread", { count: unread, replace: { count: num(unread, lang) } })}>
              {num(unread > 99 ? 99 : unread, lang)}
            </span>
          )}
        </Link>
      </li>
    );
  };
  const action = (icon: IconName, label: string, onClick: () => void) => (
    <li><button type="button" onClick={onClick} className={cx(itemClass, "text-ink hover:bg-surface")}><span className="text-muted"><Icon name={icon} /></span>{label}</button></li>
  );

  return (
    <>
      <button ref={btn} type="button" onClick={() => (open ? close() : setOpen(true))} aria-label={t("optionsMenu.label")} aria-haspopup="dialog" aria-expanded={open}
        aria-controls={open ? "options-menu" : undefined}
        className={cx("grid h-11 w-9 shrink-0 place-items-center rounded-full transition-colors hover:bg-surface sm:w-11", open && "bg-surface text-brand-600")}>
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor" aria-hidden><circle cx="12" cy="5" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="12" cy="19" r="2" /></svg>
      </button>
      {/* Rendered in <body>: the header's backdrop-blur would otherwise trap a fixed panel inside its 64px. */}
      {open && createPortal(
        <>
          <div aria-hidden className="fixed inset-0 z-[1090] bg-ink/40 sm:hidden" />
          <div ref={panel} id="options-menu" role="dialog" aria-modal={pos.sheet} aria-label={t("optionsMenu.label")} tabIndex={-1} onKeyDown={onKey}
            style={pos.sheet ? undefined : { top: pos.top, right: pos.right, maxHeight: `calc(100vh - ${pos.top + 12}px)` }}
            className={cx("rl-menu fixed z-[1100] flex flex-col overflow-hidden bg-white text-ink shadow-xl outline-none",
              pos.sheet ? "rl-menu-sheet inset-x-0 bottom-0 max-h-[85vh] rounded-t-card pb-[env(safe-area-inset-bottom)]" : "w-80 max-w-[calc(100vw-1rem)] rounded-card-sm border border-line")}>
            <div className="flex-1 overflow-y-auto overscroll-contain p-2">
              {SECTIONS.map((s, n) => (
                <nav key={s.title} aria-labelledby={`om-${n}`} className={cx(n > 0 && "mt-2 border-t border-line pt-2")}>
                  <h2 id={`om-${n}`} className="px-3 pb-1 pt-1 text-xs font-semibold text-muted">{t(s.title)}</h2>
                  <ul>
                    {s.items.map(link)}
                    {n === 1 && (me?.role === "admin" || me?.role === "volunteer") && link({ to: "/admin", key: "nav.admin", icon: "shield" })}
                    {n === 1 && (me
                      ? action("logout", t("nav.logout"), async () => { try { await logout(); close(); nav("/"); } catch (x) { setErr(x); } })
                      : <>{link({ to: "/login", key: "nav.login", icon: "login" })}{link({ to: "/register", key: "nav.register", icon: "user" })}</>)}
                  </ul>
                  {n === 1 && err ? <p role="alert" className="px-3 py-2 text-sm text-bad">{errorText(t, err)}</p> : null}
                </nav>
              ))}
              <div className="mt-2 flex items-center justify-between gap-3 border-t border-line px-3 pt-3 md:hidden">
                <span className="text-sm font-medium">{t("lang.label")}</span><LangSwitch />
              </div>
            </div>
            <ul className="grid shrink-0 grid-cols-2 gap-1 border-t border-line p-2">
              {action("refresh", t("optionsMenu.refresh"), () => window.location.reload())}
              {action("close", t("optionsMenu.close"), () => close())}
            </ul>
          </div>
        </>, document.body)}
    </>
  );
}

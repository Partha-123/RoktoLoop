import { useEffect, useId, useRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ApiError } from "../lib/api";
import { BLOOD_GROUPS } from "../lib/types";
import { num } from "../lib/format";
import i18n from "../i18n";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
export { cx };

/* ---------------------------------------------------------------- logo */
export function LogoMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true">
      <defs><linearGradient id="rlg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#E23B4E" /><stop offset="1" stopColor="#A3122A" /></linearGradient></defs>
      <path d="M32 3C32 3 11 27.5 11 40.5C11 52.4 20.4 61 32 61C43.6 61 53 52.4 53 40.5C53 27.5 32 3 32 3Z" fill="url(#rlg)" />
      <path d="M40.2 35.6A10 10 0 1 1 33.6 31.1" fill="none" stroke="#fff" strokeWidth="4.2" strokeLinecap="round" />
      <circle cx="40.6" cy="31.4" r="3.1" fill="#fff" />
    </svg>
  );
}
export function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 text-lg font-semibold tracking-tight">
      <LogoMark />
      <span className={dark ? "text-white" : "text-ink"}>Rokto<span className={dark ? "text-[#FF6B7A]" : "text-brand-600"}>Loop</span></span>
    </span>
  );
}

/* ---------------------------------------------------------------- buttons */
type Variant = "primary" | "dark" | "light" | "outline" | "ghost" | "danger";
const VARIANT: Record<Variant, string> = {
  primary: "bg-brand-600 text-white hover:bg-brand-700",
  dark: "bg-ink text-white hover:bg-black",
  light: "bg-surface text-ink hover:bg-surface-2",
  outline: "border border-line bg-white text-ink hover:bg-surface",
  ghost: "text-ink hover:bg-surface",
  danger: "border border-bad/30 bg-white text-bad hover:bg-red-50",
};
export function Button({ variant = "primary", className, arrow, children, loading, ...p }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; arrow?: boolean; loading?: boolean }) {
  return (
    <button {...p} disabled={p.disabled || loading}
      className={cx("inline-flex min-h-[44px] items-center justify-center gap-2 rounded-full px-5 py-2.5 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50", VARIANT[variant], className)}>
      {loading && <Spinner small />}
      {children}
      {arrow && <span aria-hidden className="grid h-7 w-7 place-items-center rounded-full bg-white/20">→</span>}
    </button>
  );
}
export function LinkButton({ to, variant = "primary", className, children, arrow }: { to: string; variant?: Variant; className?: string; children: ReactNode; arrow?: boolean }) {
  return (
    <Link to={to} className={cx("inline-flex min-h-[44px] items-center justify-center gap-2 rounded-full px-5 py-2.5 text-sm font-medium transition-colors", VARIANT[variant], className)}>
      {children}{arrow && <span aria-hidden className={cx("grid h-7 w-7 place-items-center rounded-full", variant === "primary" || variant === "dark" ? "bg-white/20" : "bg-ink text-white")}>→</span>}
    </Link>
  );
}

/* ---------------------------------------------------------------- layout bits */
export function Shell({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("mx-auto w-full max-w-shell px-4 sm:px-8", className)}>{children}</div>;
}
export function Eyebrow({ children, light }: { children: ReactNode; light?: boolean }) {
  return (
    <span className={cx("inline-flex items-center gap-2 text-sm font-medium", light ? "text-white/70" : "text-ink/70")}>
      <span className={cx("h-1.5 w-1.5 rounded-full", light ? "bg-white/60" : "bg-brand-600")} />{children}
    </span>
  );
}
export function PageHeader({ title, lead, children }: { title: string; lead?: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:mb-8 sm:flex-row sm:items-end sm:justify-between">
      <div><h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h1>{lead && <p className="mt-2 max-w-2xl text-muted">{lead}</p>}</div>
      {children}
    </div>
  );
}
export function Card({ children, className, id, as: As = "section" }: { children: ReactNode; className?: string; id?: string; as?: "section" | "div" | "article" | "li" }) {
  return <As id={id} className={cx("rounded-card border border-line bg-white p-5 sm:p-6", className)}>{children}</As>;
}
export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "red" | "green" | "amber" | "teal" | "dark" }) {
  const t = { neutral: "bg-surface text-ink/80", red: "bg-brand-50 text-brand-700", green: "bg-green-50 text-ok", amber: "bg-amber-50 text-warn", teal: "bg-trust-50 text-trust-700", dark: "bg-ink text-white" }[tone];
  return <span className={cx("inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium", t)}>{children}</span>;
}
export function GroupBadge({ group, size = "md" }: { group: string; size?: "md" | "lg" }) {
  return <span className={cx("inline-grid place-items-center rounded-full bg-brand-600 font-bold text-white", size === "lg" ? "h-16 w-16 text-xl" : "h-11 w-11 text-sm")} aria-label={group}>{group}</span>;
}

/* ---------------------------------------------------------------- states */
export function Spinner({ small }: { small?: boolean }) {
  return <span role="status" aria-label="loading" className={cx("inline-block animate-spin rounded-full border-2 border-current border-r-transparent", small ? "h-4 w-4" : "h-6 w-6")} />;
}
export function Loading() {
  const { t } = useTranslation();
  return <div className="flex items-center gap-3 py-10 text-muted"><Spinner />{t("common.loading")}</div>;
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-card border border-dashed border-line px-5 py-8 text-center text-muted">{children}</div>;
}
export function errorText(t: (k: string, o?: Record<string, unknown>) => string, e: unknown): string {
  if (e instanceof ApiError) {
    for (const k of [`contribution:errors.${e.code}`, `features:errors.${e.code}`, `places:errors.${e.code}`, `common:errors.${e.code}`]) {
      if (i18n.exists(k)) return t(k, e.data);
    }
  }
  return t("common:common.error");
}
export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useTranslation();
  if (!error) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-card-sm border border-bad/20 bg-red-50 px-4 py-3 text-sm text-bad">
      <span>{errorText(t, error)}</span>
      {onRetry && <button className="font-medium underline" onClick={onRetry}>{t("common.retry")}</button>}
    </div>
  );
}
export function Notice({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "ok" | "warn" }) {
  const c = { info: "border-trust-600/20 bg-trust-50 text-trust-700", ok: "border-ok/20 bg-green-50 text-ok", warn: "border-warn/20 bg-amber-50 text-warn" }[tone];
  return <div role="status" className={cx("rounded-card-sm border px-4 py-3 text-sm", c)}>{children}</div>;
}

/* ---------------------------------------------------------------- forms */
export function Field({ label, hint, error, required, children, id }: { label: string; hint?: string; error?: string; required?: boolean; children: (id: string) => ReactNode; id?: string }) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={fid} className="text-sm font-medium">{label}{required && <span className="text-brand-600" aria-hidden> *</span>}</label>
      {children(fid)}
      {hint && !error && <p id={`${fid}-hint`} className="text-xs text-muted">{hint}</p>}
      {error && <p id={`${fid}-err`} className="text-xs font-medium text-bad">{error}</p>}
    </div>
  );
}
const control = "w-full rounded-control border border-line bg-surface/50 px-4 py-3 text-base outline-none transition focus:border-ink/40 focus:bg-white aria-[invalid=true]:border-bad";
export const Input = (p: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(control, p.className)} />;
export const Textarea = (p: TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cx(control, "resize-y", p.className)} />;
export const Select = (p: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(control, "appearance-auto", p.className)} />;
export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-4">
      <span className="text-sm">{label}</span>
      <input type="checkbox" role="switch" className="peer sr-only" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span aria-hidden className="relative h-7 w-12 shrink-0 rounded-full bg-surface-2 transition peer-checked:bg-brand-600 peer-focus-visible:ring-2 peer-focus-visible:ring-ink after:absolute after:left-1 after:top-1 after:h-5 after:w-5 after:rounded-full after:bg-white after:transition peer-checked:after:translate-x-5" />
    </label>
  );
}
export function BloodGroupPicker({ value, onChange, label }: { value: string; onChange: (g: string) => void; label: string }) {
  return (
    <fieldset>
      <legend className="mb-1.5 text-sm font-medium">{label} <span className="text-brand-600" aria-hidden>*</span></legend>
      <div className="grid grid-cols-4 gap-2">
        {BLOOD_GROUPS.map((g) => (
          <label key={g} className={cx("grid min-h-[48px] cursor-pointer place-items-center rounded-control border text-base font-semibold transition",
            value === g ? "border-brand-600 bg-brand-600 text-white" : "border-line bg-white hover:border-ink/30")}>
            <input type="radio" name={label} value={g} checked={value === g} onChange={() => onChange(g)} className="sr-only" />{g}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/* ---------------------------------------------------------------- progress */
export function BagProgress({ required, confirmed, pending, lang }: { required: number; confirmed: number; pending: number; lang: "bn" | "en" }) {
  const c = Math.min(100, (confirmed / required) * 100);
  const p = Math.min(100 - c, (pending / required) * 100);
  return (
    <div>
      <div className="flex h-4 w-full overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-valuemin={0} aria-valuemax={required} aria-valuenow={confirmed}
        aria-valuetext={`${confirmed}/${required}`}>
        <div className="h-full bg-brand-600 transition-all" style={{ width: `${c}%` }} />
        <div className="h-full bg-[repeating-linear-gradient(45deg,#F2A541,#F2A541_6px,#F7C27A_6px,#F7C27A_12px)] transition-all" style={{ width: `${p}%` }} />
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-brand-600" />{num(confirmed, lang)} {lang === "bn" ? "নিশ্চিত" : "confirmed"}</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-hope" />{num(pending, lang)} {lang === "bn" ? "অপেক্ষমাণ" : "pending"}</span>
        <span>{num(Math.max(0, required - confirmed), lang)} {lang === "bn" ? "বাকি" : "still needed"}</span>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- dialog */
export function Dialog({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="dlg-title"
      className="w-[min(32rem,calc(100vw-2rem))] rounded-card p-0 backdrop:bg-ink/40 backdrop:backdrop-blur-sm">
      <div className="p-6">
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 id="dlg-title" className="text-lg font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="grid h-9 w-9 place-items-center rounded-full bg-surface text-ink/70 hover:bg-surface-2">✕</button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

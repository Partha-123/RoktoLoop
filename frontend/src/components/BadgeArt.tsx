// Badge artwork. Hospital badges are GENERATED (monogram + colours + pattern
// derived from the hospital id on the server). Real logos are shown only when
// an admin recorded the hospital's permission (logo_url). See docs/BADGES.md.
import { useId } from "react";
import { useTranslation } from "react-i18next";
import { num } from "../lib/format";
import type { Lang } from "../lib/types";

export interface HospitalBadgeT {
  hospital_id: string; name_en: string; name_bn: string; count: number; monogram: string; hue: number;
  accent_hue: number; pattern: string; logo_url: string | null; new?: boolean; district?: string;
}

function Pattern({ kind, color }: { kind: string; color: string }) {
  switch (kind) {
    case "rings": return <g fill="none" stroke={color} strokeWidth="2">{[14, 22, 30].map((r) => <circle key={r} cx="40" cy="40" r={r} />)}</g>;
    case "stripes": return <g stroke={color} strokeWidth="4">{[-20, -4, 12, 28, 44, 60, 76].map((x) => <line key={x} x1={x} y1="80" x2={x + 40} y2="0" />)}</g>;
    case "dots": return <g fill={color}>{[16, 32, 48, 64].flatMap((x) => [16, 32, 48, 64].map((y) => <circle key={`${x}-${y}`} cx={x} cy={y} r="3" />))}</g>;
    case "chevrons": return <g fill="none" stroke={color} strokeWidth="3">{[18, 32, 46, 60].map((y) => <polyline key={y} points={`8,${y + 8} 40,${y - 6} 72,${y + 8}`} />)}</g>;
    case "grid": return <g stroke={color} strokeWidth="1.5">{[20, 40, 60].map((v) => <g key={v}><line x1={v} y1="0" x2={v} y2="80" /><line x1="0" y1={v} x2="80" y2={v} /></g>)}</g>;
    default: return <g fill="none" stroke={color} strokeWidth="2.5">{[24, 40, 56].map((y) => <path key={y} d={`M0 ${y} Q20 ${y - 8} 40 ${y} T80 ${y}`} />)}</g>;
  }
}

/** Hexagonal hospital badge with a count. Readable from 40 px. */
export function HospitalBadge({ b, size = 72 }: { b: HospitalBadgeT; size?: number }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const clip = useId();
  const name = lang === "bn" && b.name_bn ? b.name_bn : b.name_en;
  const base = `hsl(${b.hue} 62% 38%)`, light = `hsl(${b.hue} 70% 92%)`, accent = `hsl(${b.accent_hue} 65% 45%)`;
  const label = t("features:badges.hospitalAria", { name, count: b.count, replace: { name, count: num(b.count, lang) } });
  return (
    <figure className="flex w-[7.5rem] flex-col items-center gap-1 text-center">
      <svg viewBox="0 0 80 88" width={size} height={size * 1.1} role="img" aria-label={label}>
        <title>{label}</title>
        <defs><clipPath id={clip}><path d="M40 2 76 22v44L40 86 4 66V22z" /></clipPath></defs>
        <path d="M40 2 76 22v44L40 86 4 66V22z" fill={light} stroke={base} strokeWidth="3" />
        <g clipPath={`url(#${clip})`} opacity="0.28"><Pattern kind={b.pattern} color={accent} /></g>
        {b.logo_url
          ? <image href={b.logo_url} x="18" y="20" width="44" height="44" preserveAspectRatio="xMidYMid meet" clipPath={`url(#${clip})`} />
          : <text x="40" y="52" textAnchor="middle" fontFamily="system-ui, sans-serif" fontWeight="800" fontSize={b.monogram.length > 2 ? 19 : 24} fill={base}>{b.monogram}</text>}
        <circle cx="64" cy="70" r="12" fill={base} stroke="#fff" strokeWidth="2.5" />
        <text x="64" y="75" textAnchor="middle" fontFamily="system-ui, sans-serif" fontWeight="700" fontSize="13" fill="#fff">{num(b.count, lang)}</text>
      </svg>
      <figcaption className="line-clamp-2 text-xs font-medium leading-tight" aria-hidden>{name}</figcaption>
    </figure>
  );
}

/** Round milestone badge (drop) or regular-donor badge (loop). Locked = greyed. */
export function MilestoneBadge({ name, threshold, earned, icon, size = 64 }: { name: string; threshold: number; earned: boolean; icon: string; size?: number }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const label = t("features:badges.milestoneAria", { name, state: earned ? num(threshold, lang) : t("features:badges.locked") });
  const fill = earned ? "#C81E3A" : "#D6D3D1", ring = earned ? "#7F1D1D" : "#A8A29E";
  return (
    <figure className="flex w-24 flex-col items-center gap-1 text-center">
      <svg viewBox="0 0 64 64" width={size} height={size} role="img" aria-label={label}>
        <title>{label}</title>
        <circle cx="32" cy="32" r="29" fill={earned ? "#FEE2E2" : "#F5F5F4"} stroke={ring} strokeWidth="3" strokeDasharray={earned ? undefined : "4 4"} />
        {icon === "loop"
          ? <path d="M20 32a12 12 0 0 1 22-6m2 6a12 12 0 0 1-22 6M42 20v7h-7M22 44v-7h7" fill="none" stroke={fill} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
          : <path d="M32 14c7 10 12 16 12 23a12 12 0 0 1-24 0c0-7 5-13 12-23z" fill={fill} />}
        <text x="32" y="58" textAnchor="middle" fontFamily="system-ui, sans-serif" fontWeight="700" fontSize="10" fill={ring}>{num(threshold, lang)}</text>
      </svg>
      <figcaption className={earned ? "text-xs font-medium" : "text-xs text-muted"} aria-hidden>{name}</figcaption>
    </figure>
  );
}

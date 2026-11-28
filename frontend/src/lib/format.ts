import type { HospitalT, Lang } from "./types";

const BN = "০১২৩৪৫৬৭৮৯";
export const toBnDigits = (s: string | number) => String(s).replace(/[0-9]/g, (d) => BN[Number(d)]);
export const num = (n: number | string, lang: Lang) => (lang === "bn" ? toBnDigits(n) : String(n));

// All times shown in Bangladesh time regardless of the device's zone.
export function dateTime(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(lang === "bn" ? "bn-BD" : "en-GB", {
    timeZone: "Asia/Dhaka", day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
  }).format(new Date(iso));
}
export function dateOnly(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(lang === "bn" ? "bn-BD" : "en-GB", { timeZone: "Asia/Dhaka", day: "numeric", month: "long", year: "numeric" })
    .format(new Date(iso));
}
export function timeLeft(iso: string, lang: Lang): string {
  const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  if (mins <= 0) return lang === "bn" ? "সময় শেষ" : "deadline passed";
  const h = Math.floor(mins / 60), m = mins % 60;
  if (lang === "bn") return h ? `${toBnDigits(h)} ঘণ্টা ${toBnDigits(m)} মিনিট বাকি` : `${toBnDigits(m)} মিনিট বাকি`;
  return h ? `${h} h ${m} min left` : `${m} min left`;
}
export const hospitalName = (h: Pick<HospitalT, "name_en" | "name_bn">, lang: Lang) =>
  lang === "bn" && h.name_bn ? h.name_bn : h.name_en;

// <input type="datetime-local"> value in Dhaka time <-> UTC ISO
export function dhakaLocalInput(d: Date): string {
  const t = new Date(d.getTime() + 6 * 3600e3);
  return t.toISOString().slice(0, 16);
}
export function dhakaInputToIso(v: string): string {
  return new Date(new Date(v + ":00Z").getTime() - 6 * 3600e3).toISOString();
}

export const bags = (n: number, lang: Lang) => (lang === "bn" ? `${toBnDigits(n)} ব্যাগ` : `${n} ${n === 1 ? "bag" : "bags"}`);

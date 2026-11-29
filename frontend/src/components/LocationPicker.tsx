import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { Lang } from "../lib/types";
import { Badge, Button, cx, Dialog, ErrorBox, Field, Input, Select } from "./ui";

export const SLOTS = ["division", "district", "upazila", "city_corporation", "thana", "municipality", "union", "ward", "village", "area"] as const;
export type Level = (typeof SLOTS)[number];
export interface PlaceRef { id: string; level: string; name_en: string; name_bn: string }
export interface PlaceT extends PlaceRef {
  parent_id: string | null; postcode: string; verification: string; source: string; division_id: string | null; district_id: string | null;
  upazila_id: string | null; city_corporation_id: string | null; path?: PlaceRef[];
}
export type Chosen = Partial<Record<Level, PlaceRef>>;
export interface CustomT { id: string; level: string; name: string; status: string; postcode: string; parent_id: string; parent: PlaceT | null }
export const placeName = (p: PlaceRef, lang: Lang) => (lang === "bn" && p.name_bn ? p.name_bn : p.name_en);
export const slotIds = (c: Chosen) => Object.fromEntries(SLOTS.map((s) => [`${s}_id`, c[s]?.id ?? null]));
/** Deepest first, e.g. "Gala, Tangail Sadar, Tangail, Dhaka". */
export const summary = (c: Chosen, lang: Lang) => [...SLOTS].reverse().filter((s) => c[s]).map((s) => placeName(c[s]!, lang)).join(", ");
export const deepest = (c: Chosen) => [...SLOTS].reverse().map((s) => c[s]).find(Boolean) ?? null;

/** Choosing a place clears everything below it; a home has an upazila or a city, and a union or a municipality. */
export function choose(c: Chosen, slot: Level, p: PlaceRef | null): Chosen {
  const out: Chosen = {};
  for (const s of SLOTS) if (SLOTS.indexOf(s) < SLOTS.indexOf(slot) && c[s]) out[s] = c[s];
  if (slot === "upazila" || slot === "city_corporation") { delete out.upazila; delete out.city_corporation; }
  if (slot === "union" || slot === "municipality") { delete out.union; delete out.municipality; }
  if (slot === "area" && c.village) out.village = c.village;
  if (p) out[slot] = p;
  return out;
}
export function fromPlace(p: PlaceT): Chosen {
  const out: Chosen = {};
  for (const a of p.path ?? []) out[a.level as Level] = a;
  out[p.level as Level] = p;
  return out;
}

/** Searchable dropdown (type in Bangla or English). Asks the server, so it stays light with thousands of places. */
export function PlaceSearch({ label, levels, under, value, onChange, id, hint }:
  { label: string; levels: string; under?: string; value?: PlaceRef | null; onChange: (p: PlaceT | null) => void; id?: string; hint?: string }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const auto = useId();
  const box = id ?? auto;
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<PlaceT[] | null>(null);
  const [more, setMore] = useState(false);
  const [failed, setFailed] = useState(false);
  const [at, setAt] = useState(-1);
  const seq = useRef(0);
  const wrap = useRef<HTMLDivElement>(null);
  const anywhere = !under && levels !== "division";

  useEffect(() => {
    if (!open) return;
    if (anywhere && !q.trim()) { setList(null); return; }
    const my = ++seq.current;
    setFailed(false);
    const h = setTimeout(() => {
      const p = new URLSearchParams({ level: levels, limit: "50" });
      if (under) p.set("under", under);
      if (q.trim()) p.set("q", q.trim());
      api.get<{ items: PlaceT[]; has_more: boolean }>(`/api/locations?${p}`)
        .then((r) => { if (my === seq.current) { setList(r.items); setMore(r.has_more); setAt(-1); } })
        .catch(() => { if (my === seq.current) { setList([]); setFailed(true); } });
    }, q ? 250 : 0);
    return () => clearTimeout(h);
  }, [q, open, under, levels, anywhere]);
  useEffect(() => {
    if (!open) return;
    const out = (e: PointerEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", out);
    return () => document.removeEventListener("pointerdown", out);
  }, [open]);

  const pick = (p: PlaceT) => { onChange(p); setOpen(false); setQ(""); };
  function key(e: KeyboardEvent) {
    if (e.key === "Escape" && open) { e.preventDefault(); e.stopPropagation(); setOpen(false); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setAt((i) => Math.min((list?.length ?? 0) - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setAt((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter" && open) { e.preventDefault(); const p = list?.[at] ?? (list?.length === 1 ? list[0] : undefined); if (p) pick(p); }
  }
  if (value) {
    return (
      <div className="flex flex-col gap-1.5">
        <span className="text-sm font-medium">{label}</span>
        <div className="flex min-h-[50px] items-center justify-between gap-2 rounded-control border border-brand-600/40 bg-brand-50 px-4 py-2">
          <span className="text-base">{placeName(value, lang)}</span>
          <button type="button" className="grid h-9 w-9 shrink-0 place-items-center rounded-full hover:bg-white" aria-label={t("clear", { name: label })} onClick={() => onChange(null)}>✕</button>
        </div>
      </div>
    );
  }
  return (
    <div ref={wrap} className="relative flex flex-col gap-1.5">
      <label htmlFor={box} className="text-sm font-medium">{label}</label>
      <Input id={box} role="combobox" aria-expanded={open} aria-controls={`${box}-list`} aria-autocomplete="list" autoComplete="off"
        aria-activedescendant={open && at >= 0 ? `${box}-${at}` : undefined}
        placeholder={t("typeToSearch")} value={q} onFocus={() => setOpen(true)} onClick={() => setOpen(true)}
        onBlur={(e) => { if (e.relatedTarget && !wrap.current?.contains(e.relatedTarget as Node)) setOpen(false); }}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }} onKeyDown={key} />
      {hint && <p className="text-xs text-muted">{hint}</p>}
      {open && !(anywhere && !q.trim()) && (
        <ul id={`${box}-list`} role="listbox" aria-label={label} className="absolute inset-x-0 top-full z-30 mt-1 max-h-64 overflow-y-auto overscroll-contain rounded-control border border-line bg-white shadow-lg">
          {list === null ? <li className="px-4 py-3 text-sm text-muted">{t("common:common.loading")}</li>
            : list.length === 0 ? <li role="status" className="px-4 py-3 text-sm text-muted">{t(failed ? "common:common.error" : "none")}</li> : null}
          {list?.map((p, i) => (
            <li key={p.id} id={`${box}-${i}`} role="option" aria-selected={i === at} onPointerDown={(e) => e.preventDefault()} onClick={() => pick(p)}
              className={cx("cursor-pointer px-4 py-2.5 text-sm", i === at ? "bg-surface" : "hover:bg-surface")}>
              <span className="font-medium">{placeName(p, lang)}</span>{levels.includes(",") && <span className="text-muted"> · {t(`level.${p.level}`)}</span>}
              {!!p.path?.length && !under && <span className="block text-xs text-muted">{p.path.map((a) => placeName(a, lang)).join(", ")}</span>}
            </li>))}
          {more && <li className="px-4 py-2 text-xs text-muted">{t("narrow")}</li>}
        </ul>
      )}
    </div>
  );
}

/** Progressive address: shows only the levels that exist under what was already chosen. */
export default function LocationPicker({ value, onChange, depth = "all" }: { value: Chosen; onChange: (c: Chosen) => void; depth?: "all" | "area" }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [kids, setKids] = useState<Record<string, Record<string, number>>>({});
  const asked = useRef(new Set<string>());
  const [kind, setKind] = useState<"upazila" | "city_corporation">(value.city_corporation ? "city_corporation" : "upazila");
  useEffect(() => {
    for (const p of [value.district, value.upazila, value.city_corporation]) {
      if (!p || asked.current.has(p.id)) continue;
      asked.current.add(p.id);
      api.get<{ child_levels: Record<string, number> }>(`/api/locations/${p.id}`)
        .then((r) => setKids((k) => ({ ...k, [p.id]: r.child_levels }))).catch(() => asked.current.delete(p.id));
    }
    if (value.city_corporation) setKind("city_corporation");
    else if (value.upazila) setKind("upazila");
  }, [value]);
  const set = (s: Level) => (p: PlaceT | null) => onChange(choose(value, s, p));
  const sel = (s: Level, under?: string) => <PlaceSearch key={s + (under ?? "")} label={t(`level.${s}`)} levels={s} under={under} value={value[s]} onChange={set(s)} />;
  const dk = value.district ? kids[value.district.id] : undefined;
  const base = value.upazila ?? value.city_corporation;
  const bk = base ? kids[base.id] : undefined;
  const hasCity = !!dk?.city_corporation;
  const local: Level[] = base && bk && depth === "all" ? (["thana", "municipality", "union", "ward", "village", "area"] as Level[]).filter((s) => bk[s]
    && !(s === "municipality" && value.union) && !(s === "union" && value.municipality)) : [];
  return (
    <div className="flex flex-col gap-4">
      <PlaceSearch label={t("quick")} hint={t("quickHint")} onChange={(p) => p && onChange(fromPlace(p))}
        levels={depth === "all" ? "district,upazila,city_corporation,thana,municipality,union,village,area" : "district,upazila,city_corporation,thana"} />
      <div className="grid gap-4 sm:grid-cols-2">
        {sel("division")}
        {value.division && sel("district", value.division.id)}
      </div>
      {value.district && hasCity && (
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">{t("where")}</legend>
          <div className="grid grid-cols-2 gap-2">
            {(["upazila", "city_corporation"] as const).map((k) => (
              <button key={k} type="button" aria-pressed={kind === k} onClick={() => { setKind(k); if (kind !== k) onChange(choose(value, "upazila", null)); }}
                className={cx("min-h-[44px] rounded-control border px-3 text-sm font-medium", kind === k ? "border-brand-600 bg-brand-50 text-brand-700" : "border-line hover:bg-surface")}>{t(`whereKind.${k}`)}</button>))}
          </div>
        </fieldset>
      )}
      {value.district && dk && <div className="grid gap-4 sm:grid-cols-2">{sel(hasCity && kind === "city_corporation" ? "city_corporation" : "upazila", value.district.id)}</div>}
      {local.length > 0 && (
        <div>
          <p className="mb-2 text-sm text-muted">{t("optionalLocal")}</p>
          <div className="grid gap-4 sm:grid-cols-2">{local.map((s) => sel(s, base!.id))}</div>
        </div>
      )}
      <p role="status" className="rounded-card-sm bg-surface px-4 py-3 text-sm"><b>{t("selected")}:</b> {summary(value, lang) || t("nothing")}</p>
    </div>
  );
}

/** "Can't find your location? Enter it manually." Stored apart from the official list. */
export function CustomPlace({ value, parent, onChange }: { value: CustomT | null; parent: Chosen; onChange: (c: CustomT | null) => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ level: "village", name: "", postcode: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const under = parent.ward ?? parent.union ?? parent.municipality ?? parent.thana ?? parent.upazila ?? parent.city_corporation ?? parent.district;
  async function save() {
    setBusy(true); setErr(null);
    // A union or a thana cannot sit inside another one: hang it under the upazila, city or district.
    const top = parent.upazila ?? parent.city_corporation ?? parent.district;
    const host = ["village", "area"].includes(f.level) ? under : top;
    const fits = host && !(host.level === "thana" && f.level === "village") ? host : top;
    try { onChange(await api.post<CustomT>("/api/locations/custom", { ...f, parent_id: fits!.id })); setOpen(false); setF({ level: "village", name: "", postcode: "" }); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  }
  if (!me) return null;
  if (value) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-hope/50 bg-amber-50 px-4 py-3 text-sm">
        <span><b>{value.name}</b> · {t(`level.${value.level}`)} <Badge tone="amber">{t("customBadge")}</Badge></span>
        <button type="button" className="font-medium underline" onClick={() => onChange(null)}>{t("remove")}</button>
      </div>
    );
  }
  return (
    <>
      <button type="button" disabled={!parent.district} onClick={() => setOpen(true)} className="self-start text-left text-sm font-medium text-brand-700 underline disabled:text-muted disabled:no-underline">
        {t(parent.district ? "cantFind" : "cantFindFirst")}</button>
      <Dialog open={open} onClose={() => setOpen(false)} title={t("customTitle")}>
        <div className="flex flex-col gap-4">
          <p className="text-sm text-muted">{t("customText")}</p>
          <p className="text-sm">{t("customIn")}: <b>{summary(parent, lang)}</b></p>
          <Field label={t("customKind")}>{(id) => <Select id={id} value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>
            {["village", "area", "ward", ...(parent.city_corporation ? ["thana"] : ["union", "municipality", "thana"])].map((l) => <option key={l} value={l}>{t(`level.${l}`)}</option>)}</Select>}</Field>
          <Field label={t("customName")} required>{(id) => <Input id={id} value={f.name} maxLength={120} onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
          <Field label={t("postcodeOpt")}>{(id) => <Input id={id} value={f.postcode} inputMode="numeric" maxLength={4} onChange={(e) => setF({ ...f, postcode: e.target.value.replace(/\D/g, "") })} />}</Field>
          <ErrorBox error={err} />
          <div className="flex justify-end gap-2"><Button type="button" variant="light" onClick={() => setOpen(false)}>{t("common:common.back")}</Button>
            <Button type="button" loading={busy} disabled={f.name.trim().length < 2 || (f.postcode.length > 0 && f.postcode.length !== 4)} onClick={save}>{t("common:common.save")}</Button></div>
        </div>
      </Dialog>
    </>
  );
}

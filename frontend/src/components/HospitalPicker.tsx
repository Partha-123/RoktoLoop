import { useEffect, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { hospitalName, num } from "../lib/format";
import type { HospitalT, Lang } from "../lib/types";
import { Badge, Button, cx, Dialog, ErrorBox, Field, Input, Select } from "./ui";

/** Nationwide directory search (Bangla or English spelling), district filter,
 *  "near me", recently used, paged "show more", and "my hospital is not listed".
 *  Debounced, small pages: works on slow networks and low-end phones. */
const RECENT_KEY = "rl_recent_hospitals";
const PAGE = 12;

export interface AreaT { division: string; count: number; districts: { district: string; count: number; upazilas: { upazila: string; count: number }[] }[] }

export function recentIds(): string[] {
  try { return JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]").slice(0, 5); } catch { return []; }
}
function remember(id: string) {
  try { localStorage.setItem(RECENT_KEY, JSON.stringify([id, ...recentIds().filter((x) => x !== id)].slice(0, 5))); } catch { /* storage off */ }
}

let areasCache: Promise<AreaT[]> | null = null;
export const loadAreas = () => (areasCache ??= api.get<AreaT[]>("/api/hospitals/areas").catch(() => { areasCache = null; return []; }));

/** `offline`: for people who aren't signed in yet (sign-up). "Not listed" then returns the typed hospital with
 *  id NEW_HOSPITAL instead of saving it; the caller sends it along and the server adds it. */
export const NEW_HOSPITAL = "__new__";
export default function HospitalPicker({ value, onChange, id, invalid, offline }: { value: string; onChange: (h: HospitalT | null) => void; id?: string; invalid?: boolean; offline?: boolean }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const tf = (k: string, o?: Record<string, unknown>) => t(`features:${k}`, o);
  const [q, setQ] = useState("");
  const [district, setDistrict] = useState("");
  const [near, setNear] = useState<[number, number] | null>(null);
  const [locMsg, setLocMsg] = useState("");
  const [list, setList] = useState<HospitalT[]>([]);
  const [more, setMore] = useState(false);
  const [recent, setRecent] = useState<HospitalT[]>([]);
  const [areas, setAreas] = useState<AreaT[]>([]);
  const [selected, setSelected] = useState<HospitalT | null>(null);
  const [suggestOpen, setSuggestOpen] = useState(false);
  const seq = useRef(0);

  useEffect(() => { loadAreas().then(setAreas); }, []);
  useEffect(() => {
    const ids = recentIds();
    if (ids.length) api.get<HospitalT[]>(`/api/hospitals?ids=${ids.join(",")}`).then((r) => setRecent(ids.map((i) => r.find((h) => h.id === i)).filter(Boolean) as HospitalT[])).catch(() => {});
  }, []);
  useEffect(() => {
    if (value && value !== NEW_HOSPITAL && selected?.id !== value) api.get<HospitalT>(`/api/hospitals/${value}`).then(setSelected).catch(() => setSelected(null));
    if (!value) setSelected(null);
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps

  function url(offset: number) {
    const p = new URLSearchParams({ paged: "true", limit: String(PAGE), offset: String(offset) });
    if (q.trim()) p.set("q", q.trim());
    if (district) p.set("district", district);
    if (near) { p.set("near_lat", String(near[0])); p.set("near_lon", String(near[1])); }
    return `/api/hospitals?${p}`;
  }
  useEffect(() => {
    const my = ++seq.current;
    const h = setTimeout(() => api.get<{ items: HospitalT[]; has_more: boolean }>(url(0))
      .then((r) => { if (my === seq.current) { setList(r.items); setMore(r.has_more); } })
      .catch(() => my === seq.current && setList([])), 250);
    return () => clearTimeout(h);
  }, [q, district, near]); // eslint-disable-line react-hooks/exhaustive-deps

  async function loadMore() {
    const r = await api.get<{ items: HospitalT[]; has_more: boolean }>(url(list.length));
    setList((x) => [...x, ...r.items]); setMore(r.has_more);
  }
  function locate() {
    if (!navigator.geolocation) { setLocMsg(tf("dir.locDenied")); return; }
    setLocMsg(tf("dir.locating"));
    navigator.geolocation.getCurrentPosition((p) => { setNear([p.coords.latitude, p.coords.longitude]); setLocMsg(""); },
      () => setLocMsg(tf("dir.locDenied")), { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
  }
  function pick(h: HospitalT) { if (h.id !== NEW_HOSPITAL) remember(h.id); setSelected(h); onChange(h); }

  if (selected) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-control border border-brand-600/40 bg-brand-50 px-4 py-3">
        <div>
          <div className="font-medium">{hospitalName(selected, lang)}</div>
          <div className="text-xs text-muted">{[selected.upazila || selected.area, selected.district].filter(Boolean).join(", ")}</div>
          {selected.verification === "suggested" && <Badge tone="amber">{tf("dir.unverified")}</Badge>}
        </div>
        <button type="button" className="text-sm font-medium underline" onClick={() => { setSelected(null); onChange(null); }}>{t("common.edit")}</button>
      </div>
    );
  }
  const districts = areas.flatMap((a) => a.districts.map((d) => d.district)).filter(Boolean).sort();
  const row = (h: HospitalT) => (
    <li key={h.id}>
      <button type="button" onClick={() => pick(h)}
        aria-label={[hospitalName(h, lang), h.upazila || h.area, h.district].filter(Boolean).join(", ")}
        className={cx("flex w-full items-center justify-between gap-2 border-b border-line px-4 py-3 text-left last:border-0 hover:bg-surface")}>
        <span className="min-w-0"><span className="block text-sm font-medium">{hospitalName(h, lang)}</span>
          <span className="text-xs text-muted">{[h.upazila || h.area, h.district, h.type ? tf(`dir.types.${h.type}`) : ""].filter(Boolean).join(" · ")}</span></span>
        <span className="flex shrink-0 flex-col items-end gap-1">
          {h.distance_km !== undefined && <span className="text-xs text-muted">{tf("dir.km", { km: num(h.distance_km, lang) })}</span>}
          {h.verified ? <Badge tone="teal">{t("common.verified")}</Badge> : h.verification === "suggested" ? <Badge tone="amber">{tf("dir.unverified")}</Badge> : null}
        </span>
      </button>
    </li>
  );
  const showRecent = !q && !district && !near && recent.length > 0;
  return (
    <div>
      <Input id={id} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("create.searchHospital")} aria-invalid={invalid} autoComplete="off" type="search" />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Select aria-label={tf("dir.district")} value={district} onChange={(e) => setDistrict(e.target.value)} className="w-auto min-w-[9rem] py-2 text-sm">
          <option value="">{tf("dir.district")}: {tf("dir.any")}</option>
          {districts.map((d) => <option key={d} value={d}>{d}</option>)}
        </Select>
        <Button type="button" variant={near ? "dark" : "light"} onClick={() => (near ? setNear(null) : locate())} aria-pressed={!!near}>📍 {tf("dir.nearMe")}</Button>
        <span className="text-xs text-muted" aria-live="polite">{locMsg}</span>
      </div>
      {showRecent && <>
        <p className="mt-3 text-xs font-medium text-muted">{tf("dir.recent")}</p>
        <ul className="mt-1 rounded-control border border-line" aria-label={tf("dir.recent")}>{recent.map(row)}</ul>
      </>}
      <ul className="mt-2 max-h-72 overflow-y-auto rounded-control border border-line" aria-label={t("create.hospital")}>
        {list.length === 0 && <li className="px-4 py-3 text-sm text-muted">{t("hospitals.empty")}</li>}
        {list.map(row)}
        {more && <li><button type="button" onClick={loadMore} className="w-full px-4 py-3 text-sm font-medium underline">{tf("dir.loadMore")}</button></li>}
      </ul>
      <button type="button" className="mt-2 text-sm font-medium text-brand-700 underline" onClick={() => setSuggestOpen(true)}>{tf("dir.notListed")}</button>
      <SuggestDialog offline={offline} open={suggestOpen} onClose={() => setSuggestOpen(false)} districts={districts} initialName={q} onAdded={(h) => { setSuggestOpen(false); pick(h); }} />
    </div>
  );
}

function SuggestDialog({ open, onClose, districts, initialName, onAdded, offline }: { open: boolean; onClose: () => void; districts: string[]; initialName: string; onAdded: (h: HospitalT) => void; offline?: boolean }) {
  const { t } = useTranslation();
  const tf = (k: string) => t(`features:${k}`);
  const [f, setF] = useState({ name: "", name_bn: "", district: "" });
  const [pin, setPin] = useState<[number, number] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { if (open) { setF((x) => ({ ...x, name: x.name || initialName })); setErr(null); } }, [open, initialName]);
  async function submit(e: FormEvent) {
    // The picker usually sits inside another form (request, staff): keep this submit to itself.
    e.preventDefault(); e.stopPropagation(); setBusy(true); setErr(null);
    if (offline) {
      onAdded({ id: NEW_HOSPITAL, name_en: f.name.trim(), name_bn: f.name_bn.trim(), district: f.district, area: "", lat: pin?.[0] ?? 0, lon: pin?.[1] ?? 0,
        coords_approx: !pin, verified: false, verification: "suggested" });
      setBusy(false); return;
    }
    try { onAdded(await api.post<HospitalT>("/api/hospitals/suggest", { ...f, lat: pin?.[0] ?? null, lon: pin?.[1] ?? null })); setF({ name: "", name_bn: "", district: "" }); setPin(null); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  }
  // Rendered into <body>: a <form> inside another <form> makes the browser reload the page on submit.
  return createPortal(
    <Dialog open={open} onClose={onClose} title={tf("dir.suggestTitle")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <p className="text-sm text-muted">{tf("dir.suggestText")}</p>
        <Field label={tf("dir.name")} required>{(id) => <Input id={id} value={f.name} minLength={3} maxLength={200} required onChange={(e) => setF({ ...f, name: e.target.value })} />}</Field>
        <Field label={tf("dir.nameBn")}>{(id) => <Input id={id} lang="bn" value={f.name_bn} maxLength={200} onChange={(e) => setF({ ...f, name_bn: e.target.value })} />}</Field>
        <Field label={tf("dir.district")} required>{(id) => (
          <Select id={id} required value={f.district} onChange={(e) => setF({ ...f, district: e.target.value })}>
            <option value="">—</option>{districts.map((d) => <option key={d}>{d}</option>)}
          </Select>)}</Field>
        <div>
          <Button type="button" variant="outline" onClick={() => navigator.geolocation?.getCurrentPosition((p) => setPin([p.coords.latitude, p.coords.longitude]), () => setPin(null), { timeout: 10000 })}>📍 {tf("dir.pin")}</Button>
          <p className="mt-1 text-xs text-muted" aria-live="polite">{pin ? tf("dir.pinSet") : tf("dir.noPin")}</p>
        </div>
        <ErrorBox error={err} />
        <div className="flex justify-end gap-2"><Button type="button" variant="light" onClick={onClose}>{t("common.back")}</Button><Button type="submit" loading={busy}>{tf("dir.submit")}</Button></div>
      </form>
    </Dialog>,
    document.body,
  );
}

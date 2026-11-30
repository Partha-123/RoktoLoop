// Admin: edit an existing hospital. Only changed fields are sent, so the audit log shows exactly what was edited
// and later data imports know which values to leave alone.
import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../lib/api";
import type { HospitalT } from "../../lib/types";
import LocationPicker, { type Chosen, type PlaceT } from "../../components/LocationPicker";
import { Button, ErrorBox, Field, Input, Loading, Notice, Select, Textarea } from "../../components/ui";
import { TYPES } from "./AdminPlaces";

const SLOT = ["division", "district", "upazila", "city_corporation", "thana"] as const;
type Ids = Partial<Record<`${(typeof SLOT)[number]}_id`, string | null>>;
export type EditableHospital = HospitalT & Ids;

const TEXT = ["name_en", "name_bn", "address", "area", "ward", "postcode", "phone", "emergency_phone", "website", "opening_hours", "description"] as const;
const start = (h: EditableHospital) => ({
  ...(Object.fromEntries(TEXT.map((k) => [k, h[k] ?? ""])) as Record<(typeof TEXT)[number], string>),
  facility_type: h.type ?? "hospital", ownership: h.ownership ?? "", aliases: (h.aliases ?? []).join("\n"), lat: String(h.lat), lon: String(h.lon),
  has_blood_bank: h.has_blood_bank ? "yes" : "no", has_emergency: h.has_emergency == null ? "" : h.has_emergency ? "yes" : "no",
});
type Form = ReturnType<typeof start>;
const lines = (s: string) => [...new Set(s.split("\n").map((x) => x.trim()).filter(Boolean))];

/** What the admin really changed, in the API's shape. */
export function changes(h: EditableHospital, f: Form, place: Chosen | null): Record<string, unknown> {
  const was = start(h);
  const out: Record<string, unknown> = {};
  for (const k of [...TEXT, "facility_type", "ownership"] as const) if (f[k].trim() !== was[k].trim()) out[k] = f[k].trim();
  for (const k of ["lat", "lon"] as const) if (Number(f[k]) !== h[k]) out[k] = Number(f[k]);
  if (f.has_blood_bank !== was.has_blood_bank) out.has_blood_bank = f.has_blood_bank === "yes";
  if (f.has_emergency !== was.has_emergency) out.has_emergency = f.has_emergency === "" ? null : f.has_emergency === "yes";
  if (lines(f.aliases).join("\n") !== lines(was.aliases).join("\n")) out.aliases = lines(f.aliases);
  // The places form one chain, so they are always sent together.
  if (place && SLOT.some((s) => (place[s]?.id ?? null) !== (h[`${s}_id`] ?? null))) for (const s of SLOT) out[`${s}_id`] = place[s]?.id ?? null;
  return out;
}

export function problems(f: Form): Record<string, string> {
  const e: Record<string, string> = {};
  const within = (v: string, a: number, b: number) => v.trim() !== "" && Number(v) >= a && Number(v) <= b;
  if (f.name_en.trim().length < 3) e.name_en = "hospEdit.eName";
  if (f.postcode.trim() && !/^\d{4}$/.test(f.postcode.trim())) e.postcode = "hospEdit.ePostcode";
  if (f.website.trim() && !/^https?:\/\/\S+$/.test(f.website.trim())) e.website = "hospEdit.eWebsite";
  if (!within(f.lat, 20.5, 26.7)) e.lat = "hospEdit.eLat";
  if (!within(f.lon, 88, 92.7)) e.lon = "hospEdit.eLon";
  if (lines(f.aliases).length > 20) e.aliases = "hospEdit.eAliases";
  return e;
}

export function HospitalEdit({ h, onSaved, onCancel }: { h: EditableHospital; onSaved: (x: HospitalT) => void; onCancel: () => void }) {
  const { t } = useTranslation("places");
  const [f, setF] = useState(() => start(h));
  const [place, setPlace] = useState<Chosen | null>(null);
  const [placeErr, setPlaceErr] = useState<unknown>(null);
  const [tries, setTries] = useState(0);
  const [bad, setBad] = useState<Record<string, string>>({});
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [same, setSame] = useState(false);
  const ids = SLOT.map((s) => h[`${s}_id`]).filter(Boolean).join(",");

  useEffect(() => {
    let alive = true;
    setPlaceErr(null);
    Promise.all(ids.split(",").filter(Boolean).map((id) => api.get<PlaceT>(`/api/locations/${encodeURIComponent(id)}`)))
      .then((ps) => alive && setPlace(Object.fromEntries(ps.map((p) => [p.level, p])))).catch((x) => alive && setPlaceErr(x));
    return () => { alive = false; };
  }, [ids, tries]);

  const set = (k: keyof Form, v: string) => { setF((x) => ({ ...x, [k]: v })); setBad(({ [k]: _, ...rest }) => rest); setSame(false); };
  async function save(e: FormEvent) {
    e.preventDefault(); setErr(null); setSame(false);
    const p = problems(f);
    if (place && !place.district && (h.district_id || place.division)) p.place = "hospEdit.ePlace";
    setBad(p);
    if (Object.keys(p).length) return;
    const body = changes(h, f, place);
    if (!Object.keys(body).length) { setSame(true); return; }
    setBusy(true);
    try { onSaved(await api.patch<HospitalT>(`/api/admin/hospitals/${encodeURIComponent(h.id)}/details`, body)); }
    catch (x) { setErr(x); setBusy(false); }
  }
  const text = (k: (typeof TEXT)[number] | "lat" | "lon", label: string, max: number, o: { required?: boolean; hint?: string; type?: string; mode?: "decimal" | "numeric"; lang?: string } = {}) => (
    <Field label={label} required={o.required} hint={o.hint} error={bad[k] && t(bad[k])}>{(id) => (
      <Input id={id} value={f[k]} maxLength={max} type={o.type ?? "text"} inputMode={o.mode} lang={o.lang} aria-invalid={!!bad[k]} aria-describedby={bad[k] ? `${id}-err` : o.hint ? `${id}-hint` : undefined} onChange={(e) => set(k, e.target.value)} />)}</Field>);
  const pick = (k: "facility_type" | "ownership" | "has_blood_bank" | "has_emergency", label: string, opts: [string, string][]) => (
    <Field label={label}>{(id) => <Select id={id} value={f[k]} onChange={(e) => set(k, e.target.value)}>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>);
  const yes: [string, string] = ["yes", t("hospEdit.yes")], no: [string, string] = ["no", t("hospEdit.no")];
  const types = TYPES.includes(f.facility_type) ? TYPES : [f.facility_type, ...TYPES];

  return (
    <form onSubmit={save} noValidate aria-label={t("hospEdit.title", { name: h.name_en })} className="mt-4 flex flex-col gap-4 border-t border-line pt-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {text("name_en", t("adm.nameEn"), 200, { required: true })}
        {text("name_bn", t("adm.nameBn"), 200, { lang: "bn" })}
        {pick("facility_type", t("features:dir.type"), types.map((k) => [k, t(`features:dir.types.${k}`)]))}
        {pick("ownership", t("ownership"), [["", t("unknown")], ...["government", "private", "ngo", "other"].map((k): [string, string] => [k, t(`own.${k}`)])])}
        {text("phone", t("common:hospitals.phone"), 40, { type: "tel" })}
        {text("emergency_phone", t("emergencyPhone"), 40, { type: "tel" })}
        {text("website", t("website"), 200, { type: "url", hint: "https://…" })}
        {text("opening_hours", t("hospEdit.hours"), 200)}
        {pick("has_emergency", t("emergency"), [["", t("unknown")], yes, no])}
        {pick("has_blood_bank", t("common:hospitals.bloodBank"), [yes, no])}
        {text("address", t("common:hospitals.address"), 300)}
        {text("area", t("hospEdit.area"), 120)}
        {text("ward", t("hospEdit.ward"), 40)}
        {text("postcode", t("hospEdit.postcode"), 4, { mode: "numeric" })}
        {text("lat", t("adm.lat"), 12, { required: true, mode: "decimal" })}
        {text("lon", t("adm.lon"), 12, { required: true, mode: "decimal" })}
        <Field label={t("otherNames")} hint={t("hospEdit.aliasesHint")} error={bad.aliases && t(bad.aliases)}>{(id) => <Textarea id={id} rows={3} value={f.aliases} onChange={(e) => set("aliases", e.target.value)} />}</Field>
        <Field label={t("hospEdit.description")}>{(id) => <Textarea id={id} rows={3} maxLength={600} value={f.description} onChange={(e) => set("description", e.target.value)} />}</Field>
      </div>
      <fieldset className="rounded-card-sm border border-line p-4">
        <legend className="px-1 text-sm font-medium">{t("hospEdit.place")}</legend>
        {placeErr ? <ErrorBox error={placeErr} onRetry={() => setTries(tries + 1)} /> : !place ? <Loading />
          : <LocationPicker value={place} depth="area" onChange={(c) => { setPlace(c); setBad(({ place: _, ...rest }) => rest); setSame(false); }} />}
        {bad.place && <p role="alert" className="mt-2 text-xs font-medium text-bad">{t(bad.place)}</p>}
      </fieldset>
      <p className="text-xs text-muted">{t("hospEdit.note")}</p>
      <ErrorBox error={err} />
      {Object.keys(bad).length > 0 && <p role="alert" className="text-sm font-medium text-bad">{t("hospEdit.check")}</p>}
      {same && <Notice>{t("hospEdit.nothing")}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={busy}>{t("common:common.save")}</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>{t("common:common.cancel")}</Button>
      </div>
    </form>
  );
}

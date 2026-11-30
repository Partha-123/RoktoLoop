// Admin: location directory, places typed by users, adding facilities, bulk import with preview and rollback.
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../lib/api";
import { useApi } from "../../lib/useApi";
import { dateTime, num } from "../../lib/format";
import type { Lang } from "../../lib/types";
import LocationPicker, { CustomT, PlaceSearch, SLOTS, deepest, placeName, type Chosen, type PlaceRef, type PlaceT } from "../../components/LocationPicker";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Loading, Notice, Select, Textarea } from "../../components/ui";

const CHILD: Record<string, string[]> = { district: ["upazila", "city_corporation", "thana"], upazila: ["municipality", "union", "thana", "ward", "village", "area"], city_corporation: ["thana", "ward", "area", "village"], thana: ["ward", "area"], municipality: ["ward", "area", "village"], union: ["ward", "village", "area"], ward: ["area", "village"], village: ["area"] };
interface Cov { total: number; by_level: Record<string, number>; detail: { level: string; source: string; verification: string; count: number }[]; pending_custom: number; sources: { code: string; name: string; licence: string; url: string }[] }
interface AdminPlace extends PlaceT { is_active: boolean; locked: boolean }
interface Preview { rows: number; valid: number; duplicates: number; invalid: number; problems: { row: number; name: string; errors: string[]; duplicate_of: string | null }[] }
interface Batch { id: string; kind: string; source: string; summary: { rows: number; imported: number; duplicates: number }; created_at: string; rolled_back_at: string | null }

export function AdminPlaces() {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const cov = useApi<Cov>("/api/admin/locations-coverage");
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <h2 className="mb-3 font-semibold">{t("adm.coverage")}</h2>
        {!cov.data ? cov.error ? <ErrorBox error={cov.error} onRetry={cov.reload} /> : <Loading /> : <>
          <ul className="flex flex-wrap gap-2">{Object.entries(cov.data.by_level).map(([k, v]) => <li key={k}><Badge>{t(`level.${k}`)}: {num(v, lang)}</Badge></li>)}</ul>
          <div className="mt-4 overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr className="text-muted"><th className="py-1 pr-4 font-medium">{t("adm.level")}</th><th className="pr-4 font-medium">{t("source")}</th><th className="pr-4 font-medium">{t("adm.verification")}</th><th className="font-medium">{t("adm.count")}</th></tr></thead>
            <tbody>{cov.data.detail.map((d) => <tr key={d.level + d.source + d.verification} className="border-t border-line"><td className="py-1 pr-4">{t(`level.${d.level}`)}</td><td className="pr-4">{t(`src.${d.source}`)}</td><td className="pr-4">{t(`ver.${d.verification}`)}</td><td>{num(d.count, lang)}</td></tr>)}</tbody></table></div>
          <ul className="mt-3 text-xs text-muted">{cov.data.sources.map((s) => <li key={s.code}><a className="underline" href={s.url} target="_blank" rel="noopener noreferrer">{s.name}</a> · {s.licence}</li>)}</ul>
        </>}
      </Card>
      <CustomQueue onDone={cov.reload} />
      <Browse onDone={cov.reload} />
      <AddFacility />
      <Importer />
    </div>
  );
}

function CustomQueue({ onDone }: { onDone: () => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const { data, loading, reload } = useApi<(CustomT & { similar: PlaceT[]; parent_choices?: PlaceRef[] })[]>("/api/admin/custom-locations");
  const [f, setF] = useState<Record<string, { parent_id?: string; name_bn?: string; link?: string }>>({});
  const [err, setErr] = useState<unknown>(null);
  const upd = (id: string, x: object) => setF({ ...f, [id]: { ...f[id], ...x } });
  async function act(id: string, body: object) { setErr(null); try { await api.post(`/api/admin/custom-locations/${id}`, body); reload(); onDone(); } catch (x) { setErr(x); } }
  return (
    <Card>
      <h2 className="mb-3 font-semibold">{t("adm.queue")}</h2>
      <ErrorBox error={err} />
      {loading ? <Loading /> : !data?.length ? <Empty>{t("adm.queueEmpty")}</Empty> : <ul className="flex flex-col gap-3">{data.map((c) => (
        <li key={c.id} className="rounded-card-sm border border-line p-3 text-sm">
          <div className="font-medium">{c.name} <Badge tone="amber">{t(`level.${c.level}`)}</Badge></div>
          <div className="text-muted">{c.parent && [c.parent, ...(c.parent.path ?? [])].map((p) => placeName(p, lang)).join(", ")} {c.postcode}</div>
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <Field label={t("adm.nameBn")}>{(id) => <Input id={id} value={f[c.id]?.name_bn ?? ""} maxLength={120} onChange={(e) => upd(c.id, { name_bn: e.target.value })} />}</Field>
            {c.parent_choices && <Field label={t("adm.parent")}>{(id) => <Select id={id} value={f[c.id]?.parent_id ?? ""} onChange={(e) => upd(c.id, { parent_id: e.target.value })}><option value="">—</option>{c.parent_choices!.map((p) => <option key={p.id} value={p.id}>{placeName(p, lang)}</option>)}</Select>}</Field>}
            <Button variant="outline" disabled={!!c.parent_choices && !f[c.id]?.parent_id} onClick={() => act(c.id, { action: "approve", name_bn: f[c.id]?.name_bn ?? "", parent_id: f[c.id]?.parent_id ?? "" })}>{t("adm.approve")}</Button>
            {c.similar.length > 0 && <><Field label={t("adm.same")}>{(id) => <Select id={id} value={f[c.id]?.link ?? ""} onChange={(e) => upd(c.id, { link: e.target.value })}><option value="">—</option>{c.similar.map((p) => <option key={p.id} value={p.id}>{placeName(p, lang)}{p.path?.[0] ? ` (${placeName(p.path[0], lang)})` : ""}</option>)}</Select>}</Field>
              <Button variant="light" disabled={!f[c.id]?.link} onClick={() => act(c.id, { action: "link", location_id: f[c.id]!.link })}>{t("adm.link")}</Button></>}
            <Button variant="ghost" onClick={() => act(c.id, { action: "reject" })}>{t("adm.reject")}</Button>
          </div>
        </li>))}</ul>}
    </Card>
  );
}

function Browse({ onDone }: { onDone: () => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [q, setQ] = useState("");
  const [level, setLevel] = useState("");
  const [inactive, setInactive] = useState(false);
  const list = useApi<{ items: AdminPlace[]; has_more: boolean }>(q.trim() || level || inactive ? `/api/admin/locations?q=${encodeURIComponent(q)}&level=${level}&inactive=${inactive}` : null);
  const [edit, setEdit] = useState<{ id: string; name_en: string; name_bn: string } | null>(null);
  const [parent, setParent] = useState<PlaceT | null>(null);
  const [f, setF] = useState({ level: "", name_en: "", name_bn: "", source_ref: "" });
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  const kinds = parent ? CHILD[parent.level] ?? [] : [];
  async function patch(id: string, body: object) { setErr(null); try { await api.patch(`/api/admin/locations/${encodeURIComponent(id)}`, body); setEdit(null); list.reload(); onDone(); } catch (x) { setErr(x); } }
  async function add(e: FormEvent) {
    e.preventDefault(); setErr(null); setOk(false);
    try { await api.post("/api/admin/locations", { ...f, level: f.level || kinds[0], parent_id: parent!.id }); setOk(true); setF({ level: "", name_en: "", name_bn: "", source_ref: "" }); onDone(); if (list.data) list.reload(); } catch (x) { setErr(x); }
  }
  return (
    <Card>
      <h2 className="mb-3 font-semibold">{t("adm.places")}</h2>
      <ErrorBox error={err} />
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <Field label={t("adm.search")}>{(id) => <Input id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} />}</Field>
        <Field label={t("adm.level")}>{(id) => <Select id={id} value={level} onChange={(e) => setLevel(e.target.value)}><option value="">{t("features:dir.any")}</option>{[...SLOTS, "post_office"].map((l) => <option key={l} value={l}>{t(`level.${l}`)}</option>)}</Select>}</Field>
        <label className="flex min-h-[44px] items-center gap-2 text-sm"><input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} />{t("adm.hidden")}</label>
      </div>
      {list.loading && <Loading />}
      {list.data && (list.data.items.length === 0 ? <Empty>{t("none")}</Empty> : <ul className="max-h-96 overflow-y-auto">{list.data.items.map((p) => (
        <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-2 text-sm">
          {edit?.id === p.id ? <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); patch(p.id, { name_en: edit.name_en, name_bn: edit.name_bn }); }}>
            <Input aria-label={t("adm.nameEn")} className="w-auto py-2" value={edit.name_en} onChange={(e) => setEdit({ ...edit, name_en: e.target.value })} />
            <Input aria-label={t("adm.nameBn")} className="w-auto py-2" value={edit.name_bn} onChange={(e) => setEdit({ ...edit, name_bn: e.target.value })} />
            <Button type="submit" variant="outline">{t("common:common.save")}</Button><Button type="button" variant="ghost" onClick={() => setEdit(null)}>{t("common:common.cancel")}</Button></form>
            : <><span><b>{p.name_en}</b> {p.name_bn} <span className="text-muted">· {t(`level.${p.level}`)} · {p.path?.map((a) => placeName(a, lang)).join(", ")} · {t(`src.${p.source}`)} · {t(`ver.${p.verification}`)}{p.locked ? ` · ${t("adm.edited")}` : ""}</span></span>
              <span className="flex gap-1"><Button variant="ghost" onClick={() => setEdit({ id: p.id, name_en: p.name_en, name_bn: p.name_bn })}>{t("common:common.edit")}</Button>
                {!["division", "district", "upazila", "city_corporation"].includes(p.level) && <Button variant="ghost" onClick={() => patch(p.id, { is_active: !p.is_active })}>{t(p.is_active ? "adm.hide" : "adm.show")}</Button>}</span></>}
        </li>))}</ul>)}
      <h3 className="mb-2 mt-6 font-semibold">{t("adm.add")}</h3>
      <form onSubmit={add} className="grid gap-3 sm:grid-cols-2">
        <PlaceSearch label={t("adm.parent")} levels="district,upazila,city_corporation,thana,municipality,union,ward,village" value={parent} onChange={setParent} />
        <Field label={t("adm.level")}>{(id) => <Select id={id} value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}>{kinds.map((k) => <option key={k} value={k}>{t(`level.${k}`)}</option>)}</Select>}</Field>
        <Field label={t("adm.nameEn")} required>{(id) => <Input id={id} value={f.name_en} maxLength={120} onChange={(e) => setF({ ...f, name_en: e.target.value })} />}</Field>
        <Field label={t("adm.nameBn")}>{(id) => <Input id={id} value={f.name_bn} maxLength={120} onChange={(e) => setF({ ...f, name_bn: e.target.value })} />}</Field>
        <Field label={t("adm.ref")} hint={t("adm.refHint")} required>{(id) => <Input id={id} value={f.source_ref} maxLength={80} onChange={(e) => setF({ ...f, source_ref: e.target.value })} />}</Field>
        <div className="self-end"><Button type="submit" disabled={!parent || f.name_en.trim().length < 2 || f.source_ref.trim().length < 3}>{t("adm.add")}</Button></div>
        {ok && <div className="sm:col-span-2"><Notice tone="ok">{t("common:common.saved")}</Notice></div>}
      </form>
    </Card>
  );
}

export const TYPES = ["govt_medical_college", "medical_college", "district_hospital", "general_hospital", "upazila_health_complex", "specialized", "private_hospital", "hospital", "clinic", "specialized_clinic", "community_clinic", "diagnostic", "blood_bank", "emergency_center"];

function AddFacility() {
  const { t } = useTranslation("places");
  const blank = { name_en: "", name_bn: "", facility_type: "hospital", ownership: "", address: "", phone: "", lat: "", lon: "" };
  const [f, setF] = useState(blank);
  const [place, setPlace] = useState<Chosen>({});
  const [force, setForce] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  const set = (k: string, v: string) => setF({ ...f, [k]: v });
  async function add(e: FormEvent) {
    e.preventDefault(); setErr(null); setOk(false);
    try {
      await api.post("/api/admin/facilities", { ...f, lat: Number(f.lat), lon: Number(f.lon), district_id: place.district!.id, upazila_id: place.upazila?.id ?? null, city_corporation_id: place.city_corporation?.id ?? null, force });
      setOk(true); setF(blank); setForce(false);
    } catch (x) { setErr(x); }
  }
  return (
    <Card>
      <h2 className="mb-3 font-semibold">{t("adm.facility")}</h2>
      <form onSubmit={add} className="flex flex-col gap-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t("adm.nameEn")} required>{(id) => <Input id={id} value={f.name_en} onChange={(e) => set("name_en", e.target.value)} />}</Field>
          <Field label={t("adm.nameBn")}>{(id) => <Input id={id} value={f.name_bn} onChange={(e) => set("name_bn", e.target.value)} />}</Field>
          <Field label={t("features:dir.type")}>{(id) => <Select id={id} value={f.facility_type} onChange={(e) => set("facility_type", e.target.value)}>{TYPES.map((k) => <option key={k} value={k}>{t(`features:dir.types.${k}`)}</option>)}</Select>}</Field>
          <Field label={t("ownership")}>{(id) => <Select id={id} value={f.ownership} onChange={(e) => set("ownership", e.target.value)}><option value="">{t("unknown")}</option>{["government", "private", "ngo", "other"].map((k) => <option key={k} value={k}>{t(`own.${k}`)}</option>)}</Select>}</Field>
          <Field label={t("common:hospitals.address")}>{(id) => <Input id={id} value={f.address} onChange={(e) => set("address", e.target.value)} />}</Field>
          <Field label={t("common:hospitals.phone")}>{(id) => <Input id={id} value={f.phone} onChange={(e) => set("phone", e.target.value)} />}</Field>
          <Field label={t("adm.lat")} required>{(id) => <Input id={id} inputMode="decimal" value={f.lat} onChange={(e) => set("lat", e.target.value)} />}</Field>
          <Field label={t("adm.lon")} required>{(id) => <Input id={id} inputMode="decimal" value={f.lon} onChange={(e) => set("lon", e.target.value)} />}</Field>
        </div>
        <LocationPicker value={place} onChange={setPlace} depth="area" />
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />{t("adm.force")}</label>
        <ErrorBox error={err} />{ok && <Notice tone="ok">{t("common:common.saved")}</Notice>}
        <Button type="submit" className="self-start" disabled={!deepest(place) || !place.district || f.name_en.trim().length < 3 || !f.lat || !f.lon}>{t("adm.facility")}</Button>
      </form>
    </Card>
  );
}

function Importer() {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [kind, setKind] = useState("hospitals");
  const [content, setContent] = useState("");
  const [source, setSource] = useState("");
  const [prev, setPrev] = useState<Preview | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const cols = useApi<Record<string, string[]>>("/api/admin/imports/columns");
  const past = useApi<Batch[]>("/api/admin/imports");
  const format = /^\s*[[{]/.test(content) ? "json" : "csv";
  const reset = () => { setPrev(null); setMsg(""); setErr(null); };
  async function run(apply: boolean) {
    setBusy(true); setErr(null); setMsg("");
    try {
      if (apply) { const r = await api.post<{ summary: Batch["summary"] }>(`/api/admin/imports/${kind}`, { format, content, source }); setMsg(t("imp.done", { n: num(r.summary.imported, lang) })); setPrev(null); setContent(""); past.reload(); }
      else setPrev(await api.post<Preview>(`/api/admin/imports/${kind}/preview`, { format, content }));
    } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  async function undo(id: string) {
    if (!window.confirm(t("imp.confirm"))) return;
    setErr(null);
    try { const r = await api.post<{ hidden: number; kept_in_use: number }>(`/api/admin/imports/${id}/rollback`); setMsg(t("imp.undone", { n: num(r.hidden, lang), k: num(r.kept_in_use, lang) })); past.reload(); } catch (x) { setErr(x); }
  }
  return (
    <Card>
      <h2 className="mb-1 font-semibold">{t("imp.title")}</h2>
      <p className="mb-4 text-sm text-muted">{t("imp.lead")}</p>
      <div className="flex flex-col gap-4">
        <Field label={t("imp.kind")}>{(id) => <Select id={id} value={kind} onChange={(e) => { setKind(e.target.value); reset(); }}><option value="hospitals">{t("imp.hospitals")}</option><option value="locations">{t("imp.locations")}</option></Select>}</Field>
        {cols.data && <p className="break-words text-xs text-muted">{t("imp.columns")}: <code>{cols.data[kind]?.join(", ")}</code></p>}
        <Field label={t("imp.file")}>{(id) => <input id={id} type="file" accept=".csv,.json,text/csv,application/json" onChange={async (e) => { const x = e.target.files?.[0]; reset(); if (x) setContent(await x.text()); }} />}</Field>
        <Field label={t("imp.content")}>{(id) => <Textarea id={id} rows={6} className="font-mono text-xs" value={content} onChange={(e) => { setContent(e.target.value); reset(); }} />}</Field>
        <Field label={t("imp.source")} hint={t("imp.sourceHint")} required>{(id) => <Input id={id} value={source} maxLength={200} onChange={(e) => setSource(e.target.value)} />}</Field>
        <ErrorBox error={err} />{msg && <Notice tone="ok">{msg}</Notice>}
        {prev && <div role="status" className="rounded-card-sm bg-surface p-4 text-sm">
          <p className="font-medium">{t("imp.summary", { rows: num(prev.rows, lang), valid: num(prev.valid, lang), dup: num(prev.duplicates, lang), bad: num(prev.invalid, lang) })}</p>
          <ul className="mt-2 max-h-60 overflow-y-auto">{prev.problems.map((x) => <li key={x.row} className="border-t border-line py-1">{t("imp.row", { n: num(x.row, lang) })} · {x.name || "—"}: {x.errors.length ? x.errors.map((c) => t(`imp.err.${c.split(":")[0]}`) + (c.includes(":") ? ` (${c.split(":")[1]})` : "")).join("; ") : t("imp.dupOf", { name: x.duplicate_of })}</li>)}</ul>
        </div>}
        <div className="flex flex-wrap gap-2"><Button variant="outline" loading={busy} disabled={content.trim().length < 2} onClick={() => run(false)}>{t("imp.preview")}</Button>
          <Button disabled={busy || !prev || prev.invalid > 0 || prev.valid === 0 || source.trim().length < 3} onClick={() => run(true)}>{t("imp.run")}</Button></div>
      </div>
      {!!past.data?.length && <><h3 className="mb-2 mt-6 font-semibold">{t("imp.past")}</h3><ul className="text-sm">{past.data.map((b) => <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line py-2"><span>{dateTime(b.created_at, lang)} · {t(`imp.${b.kind}`)} · {b.source} · {t("imp.done", { n: num(b.summary.imported, lang) })}</span>
        {b.rolled_back_at ? <Badge>{t("imp.rolledBack")}</Badge> : <Button variant="ghost" onClick={() => undo(b.id)}>{t("imp.rollback")}</Button>}</li>)}</ul></>}
    </Card>
  );
}

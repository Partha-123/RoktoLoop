import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useApi } from "../lib/useApi";
import { api } from "../lib/api";
import { dateOnly, hospitalName, num } from "../lib/format";
import type { HospitalT, Lang } from "../lib/types";
import HospitalPicker from "../components/HospitalPicker";
import LocationPicker, { deepest, summary, type Chosen, type PlaceT } from "../components/LocationPicker";
import { Badge, BloodGroupPicker, Button, Card, cx, Empty, ErrorBox, Field, Input, LinkButton, Loading, Notice, PageHeader, Select, Shell, Toggle } from "../components/ui";

const MapView = lazy(() => import("../components/MapView"));
const MapFallback = () => <div className="h-72 animate-pulse rounded-card-sm bg-surface" />;
const HOSPITAL_TYPES = ["govt_medical_college", "medical_college", "district_hospital", "general_hospital", "upazila_health_complex", "specialized", "private_hospital", "hospital"];
const OTHER_TYPES = ["clinic", "specialized_clinic", "community_clinic", "diagnostic", "blood_bank", "emergency_center"];
const directions = (h: HospitalT) => `https://www.google.com/maps/dir/?api=1&destination=${h.lat},${h.lon}`;

/** Only what the source states: an unknown value shows nothing. */
function Facts({ h }: { h: HospitalT }) {
  const { t } = useTranslation("places");
  return (
    <div className="flex flex-wrap gap-1.5">
      <Badge>{t(`features:dir.types.${h.type}`)}</Badge>
      {h.ownership && <Badge>{t(`own.${h.ownership}`)}</Badge>}
      {h.has_emergency === true && <Badge tone="red">{t("emergency")}</Badge>}
      {h.has_blood_bank && <Badge tone="red">{t("common:hospitals.bloodBank")}</Badge>}
      {h.verified ? <Badge tone="teal">{t("common:common.verified")}</Badge> : <Badge tone="amber">{t("notChecked")}</Badge>}
    </div>
  );
}

export function Hospitals() {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [q, setQ] = useState("");
  const [place, setPlace] = useState<Chosen>({});
  const [type, setType] = useState("");
  const [own, setOwn] = useState("");
  const [only, setOnly] = useState({ blood_bank: false, emergency: false, verified: false });
  const [sort, setSort] = useState("");
  const [list, setList] = useState<HospitalT[]>([]);
  const [meta, setMeta] = useState<{ total: number; more: boolean } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [showFilters, setShowFilters] = useState(false);
  const seq = useRef(0);
  const cov = useApi<{ total: number }>("/api/hospitals/coverage");
  const where = deepest(place);
  async function load(offset: number) {
    const my = ++seq.current;
    setLoading(true); setError(null);
    const p = new URLSearchParams({ paged: "true", limit: "24", offset: String(offset) });
    if (q.trim()) p.set("q", q.trim());
    if (where) p.set("location", where.id);
    if (type.startsWith("kind:")) p.set("kind", type.slice(5)); else if (type) p.set("type", type);
    if (own) p.set("ownership", own);
    if (sort) p.set("sort", sort);
    for (const [k, v] of Object.entries(only)) if (v) p.set(k, "true");
    try {
      const r = await api.get<{ items: HospitalT[]; has_more: boolean; total: number }>(`/api/hospitals?${p}`);
      if (my !== seq.current) return;
      setList((x) => (offset ? [...x, ...r.items] : r.items)); setMeta({ total: r.total, more: r.has_more });
    } catch (e) { if (my === seq.current) setError(e); } finally { if (my === seq.current) setLoading(false); }
  }
  useEffect(() => { const h = setTimeout(() => load(0), 250); return () => clearTimeout(h); }, [q, where?.id, type, own, sort, only]); // eslint-disable-line react-hooks/exhaustive-deps
  const active = [where, type, own, only.blood_bank, only.emergency, only.verified].filter(Boolean).length;
  return (
    <Shell className="py-10">
      <PageHeader title={t("common:hospitals.title")} lead={t("common:hospitals.lead")} />
      {cov.data && <Notice>{t("features:dir.count", { count: cov.data.total, replace: { count: num(cov.data.total, lang) } })}. {t("features:dir.honest")}</Notice>}
      <div className="my-4 flex flex-wrap items-end gap-3">
        <div className="min-w-[14rem] flex-1"><Field label={t("common:hospitals.search")}>{(id) => <Input id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} />}</Field></div>
        <Field label={t("sort")}>{(id) => <Select id={id} value={sort} onChange={(e) => setSort(e.target.value)} className="w-auto"><option value="">{t("sorts.best")}</option><option value="name">{t("sorts.name")}</option><option value="updated">{t("sorts.updated")}</option></Select>}</Field>
        <Button variant={showFilters || active ? "dark" : "outline"} aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}>{t("filters")}{active > 0 && ` (${num(active, lang)})`}</Button>
      </div>
      {showFilters && (
        <Card className="mb-4 grid gap-6 lg:grid-cols-2">
          <LocationPicker value={place} onChange={setPlace} depth="area" />
          <div className="flex flex-col gap-4">
            <Field label={t("features:dir.type")}>{(id) => <Select id={id} value={type} onChange={(e) => setType(e.target.value)}><option value="">{t("features:dir.any")}</option>
              <optgroup label={t("kindHospital")}><option value="kind:hospital">{t("allHospitals")}</option>{HOSPITAL_TYPES.map((k) => <option key={k} value={k}>{t(`features:dir.types.${k}`)}</option>)}</optgroup>
              <optgroup label={t("kindOther")}><option value="kind:other">{t("allOther")}</option>{OTHER_TYPES.map((k) => <option key={k} value={k}>{t(`features:dir.types.${k}`)}</option>)}</optgroup></Select>}</Field>
            <Field label={t("ownership")} hint={t("ownershipHint")}>{(id) => <Select id={id} value={own} onChange={(e) => setOwn(e.target.value)}><option value="">{t("features:dir.any")}</option>{["government", "private", "ngo", "other"].map((k) => <option key={k} value={k}>{t(`own.${k}`)}</option>)}</Select>}</Field>
            <div>
              <Toggle checked={only.blood_bank} onChange={(v) => setOnly({ ...only, blood_bank: v })} label={t("onlyBloodBank")} />
              <Toggle checked={only.emergency} onChange={(v) => setOnly({ ...only, emergency: v })} label={t("onlyEmergency")} />
              <Toggle checked={only.verified} onChange={(v) => setOnly({ ...only, verified: v })} label={t("onlyVerified")} />
            </div>
            {active > 0 && <Button variant="light" className="self-start" onClick={() => { setPlace({}); setType(""); setOwn(""); setOnly({ blood_bank: false, emergency: false, verified: false }); }}>{t("clearFilters")}</Button>}
          </div>
        </Card>
      )}
      <ErrorBox error={error} onRetry={() => load(0)} />
      <p role="status" className="mb-3 text-sm font-medium">{meta && !error && t("found", { count: meta.total, replace: { count: num(meta.total, lang) } })}{where && ` · ${summary(place, lang)}`}</p>
      {list.length > 0 && (
        <Suspense fallback={<MapFallback />}>
          <MapView pins={list.map((h) => ({ lat: h.lat, lon: h.lon, label: hospitalName(h, lang), href: `/hospitals/${h.id}`, color: h.verified ? "#0F766E" : "#C81E3A" }))} />
        </Suspense>
      )}
      <p className="mt-2 text-xs text-muted">{t("features:dir.attribution")}</p>
      {!loading && !error && list.length === 0 && <div className="mt-4"><Empty>{t("common:hospitals.empty")}</Empty></div>}
      <ul className="mt-6 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        {list.map((h) => (
          <li key={h.id} className="flex flex-col gap-2 rounded-card-sm border border-line p-4">
            <h2 className="font-medium">{hospitalName(h, lang)}</h2>
            <Facts h={h} />
            <p className="text-sm text-muted">{[h.address, h.upazila || h.area, h.district].filter(Boolean).join(", ")}</p>
            {h.phone && <p className="text-sm">{t("common:hospitals.phone")}: <a className="underline" href={`tel:${h.phone.split(/[;,]/)[0].replace(/\s/g, "")}`}>{h.phone}</a>{!h.verified && <span className="text-xs text-muted"> ({t("notChecked")})</span>}</p>}
            <div className="mt-auto flex flex-wrap gap-2 pt-2">
              <LinkButton to={`/hospitals/${h.id}`} variant="light">{t("details")}</LinkButton>
              {!h.coords_approx && <a href={directions(h)} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-[44px] items-center rounded-full border border-line px-5 text-sm font-medium hover:bg-surface">{t("directions")}</a>}
            </div>
          </li>
        ))}
      </ul>
      {loading && <Loading />}
      {meta?.more && !loading && <div className="mt-6 text-center"><Button variant="outline" onClick={() => load(list.length)}>{t("features:dir.loadMore")}</Button></div>}
    </Shell>
  );
}

export function HospitalDetail() {
  const { id = "" } = useParams();
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const { data: h, loading, error, reload } = useApi<HospitalT>(`/api/hospitals/${id}`);
  if (loading) return <Shell className="py-10"><Loading /></Shell>;
  if (!h) return <Shell className="py-10"><ErrorBox error={error} onRetry={reload} /></Shell>;
  const row = (k: string, v: React.ReactNode) => <div className="border-b border-line py-2 last:border-0 sm:grid sm:grid-cols-[10rem_1fr]"><dt className="text-muted">{k}</dt><dd className="break-words">{v || <span className="text-muted">{t("unknown")}</span>}</dd></div>;
  const tel = (p?: string) => p && <a className="underline" href={`tel:${p.split(/[;,]/)[0].replace(/\s/g, "")}`}>{p}</a>;
  return (
    <Shell className="py-10">
      <PageHeader title={hospitalName(h, lang)} lead={[h.upazila || h.area, h.district, h.division].filter(Boolean).join(", ")}>
        <LinkButton to={`/requests/new?hospital=${h.id}`} arrow>{t("common:hospitals.requestHere")}</LinkButton>
      </PageHeader>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-3">
          <Suspense fallback={<MapFallback />}><MapView className="h-80" zoom={15} pins={[{ lat: h.lat, lon: h.lon, label: hospitalName(h, lang) }]} /></Suspense>
          {h.coords_approx ? <p className="text-sm text-muted">{t("features:dir.approx")}</p>
            : <a href={directions(h)} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-[44px] items-center self-start rounded-full border border-line px-5 text-sm font-medium hover:bg-surface">{t("directions")}</a>}
        </div>
        <Card>
          <Facts h={h} />
          {h.description && <p className="mt-3 text-sm">{h.description}</p>}
          <dl className="mt-3 text-sm">
            {h.name_bn && lang === "en" && row("বাংলা", <span lang="bn">{h.name_bn}</span>)}
            {!!h.aliases?.length && row(t("otherNames"), h.aliases.join(", "))}
            {row(t("ownership"), h.ownership && t(`own.${h.ownership}`))}
            {row(t("common:hospitals.address"), [h.address, h.ward, h.postcode].filter(Boolean).join(", "))}
            {row(t("common:hospitals.phone"), tel(h.phone))}
            {row(t("emergencyPhone"), tel(h.emergency_phone))}
            {row(t("website"), h.website && /^https?:\/\//.test(h.website) && <a className="underline" href={h.website} target="_blank" rel="noopener noreferrer">{h.website}</a>)}
            {row(t("hours"), h.opening_hours)}
            {row(t("emergency"), h.has_emergency === true ? t("common:common.yes") : h.has_emergency === false ? t("common:common.no") : "")}
            {row(t("common:hospitals.bloodBank"), h.has_blood_bank && t("common:common.yes"))}
            {row(t("source"), h.source && t(`src.${h.source}`))}
            {row(t("updated"), h.updated_at && dateOnly(h.updated_at, lang))}
            {row(t("common:requests.title"), t("common:hospitals.openRequests", { count: h.open_requests ?? 0, replace: { count: num(h.open_requests ?? 0, lang) } }))}
          </dl>
          <p className="mt-4 text-xs text-muted">{h.verified ? t("common:hospitals.source") : t("notCheckedLong")}</p>
        </Card>
      </div>
    </Shell>
  );
}

interface Avail { total: number; exact_group: number; bands: Record<string, number>; compatible_groups: string[] }
interface CountT { count: number | null; fewer_than: number | null }
interface AreaRes { location: PlaceT; total: CountT; exact_group: CountT; breakdown: { id: string; name_en: string; name_bn: string; count: number }[]; expanded: (CountT & { km: number }) | null; compatible_groups: string[] }

export function FindDonors() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const [mode, setMode] = useState<"hospital" | "area">("hospital");
  const [hospital, setHospital] = useState<HospitalT | null>(null);
  const [place, setPlace] = useState<Chosen>({});
  const [km, setKm] = useState(0);
  const [group, setGroup] = useState("");
  const [res, setRes] = useState<Avail | null>(null);
  const [area, setArea] = useState<AreaRes | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const where = deepest(place);
  const reset = () => { setRes(null); setArea(null); };
  async function check() {
    if (!group || (mode === "hospital" ? !hospital : !where)) return;
    setBusy(true); setErr(null); reset();
    const g = encodeURIComponent(group);
    try {
      if (mode === "hospital") setRes(await api.get<Avail>(`/api/donors/availability?hospital_id=${hospital!.id}&blood_group=${g}`));
      else setArea(await api.get<AreaRes>(`/api/donors/by-area?location_id=${encodeURIComponent(where!.id)}&blood_group=${g}&expand_km=${km}`));
    } catch (e) { setErr(e); } finally { setBusy(false); }
  }
  const max = res ? Math.max(1, ...Object.values(res.bands)) : 1;
  const count = (c: CountT) => (c.count === null ? t("places:fewerThan", { n: num(c.fewer_than ?? 5, lang) }) : num(c.count, lang));
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t("find.title")} lead={t("find.lead")} />
      <Card className="flex flex-col gap-5">
        <div role="group" aria-label={t("places:searchBy")} className="grid grid-cols-2 gap-2">
          {(["hospital", "area"] as const).map((m) => <button key={m} type="button" aria-pressed={mode === m} onClick={() => { setMode(m); reset(); setErr(null); }}
            className={cx("min-h-[44px] rounded-control border px-3 text-sm font-medium", mode === m ? "border-brand-600 bg-brand-50 text-brand-700" : "border-line hover:bg-surface")}>{t(`places:by.${m}`)}</button>)}
        </div>
        {mode === "hospital"
          ? <Field label={t("find.hospital")} required>{(id) => <HospitalPicker id={id} value={hospital?.id ?? ""} onChange={(h) => { setHospital(h); reset(); }} />}</Field>
          : <><LocationPicker value={place} onChange={(c) => { setPlace(c); reset(); }} />
            <Field label={t("places:expand")} hint={t("places:expandHint")}>{(id) => <Select id={id} value={km} onChange={(e) => { setKm(Number(e.target.value)); reset(); }}>
              <option value={0}>{t("places:onlyHere")}</option>{[10, 20, 50].map((n) => <option key={n} value={n}>{t("places:within", { km: num(n, lang) })}</option>)}</Select>}</Field></>}
        <BloodGroupPicker value={group} onChange={(g) => { setGroup(g); reset(); }} label={t("find.group")} />
        <ErrorBox error={err} />
        <Button onClick={check} loading={busy} disabled={!group || (mode === "hospital" ? !hospital : !where)} className="self-start">{t("find.check")}</Button>
      </Card>
      {area && (
        <Card className="mt-6" as="section">
          <h2 className="text-xl font-semibold">{t("places:areaTotal", { place: summary(place, lang), n: count(area.total) })}</h2>
          <p className="text-sm text-muted">{t("places:areaExact", { group, n: count(area.exact_group) })}</p>
          {area.breakdown.length > 0 && <ul className="mt-4 flex flex-col gap-1 text-sm">{area.breakdown.map((b) => <li key={b.id} className="flex justify-between border-b border-line py-1.5"><span>{lang === "bn" ? b.name_bn : b.name_en}</span><b>{num(b.count, lang)}</b></li>)}</ul>}
          {area.expanded && <p className="mt-4 rounded-card-sm bg-surface px-4 py-3 text-sm">{t("places:expandedTotal", { km: num(area.expanded.km, lang), n: count(area.expanded) })}</p>}
          <p className="mt-4 text-xs text-muted">{t("places:areaPrivacy")}</p>
          <p className="mt-4 text-sm"><Link to="/requests/new" className="font-medium text-brand-700 underline">{t("find.postRequest")}</Link></p>
        </Card>
      )}
      {res && (
        <Card className="mt-6" as="section">
          <h2 className="text-xl font-semibold">{t("find.total", { count: res.total, replace: { count: num(res.total, lang) } })}</h2>
          <p className="text-sm text-muted">{t("find.exact", { count: res.exact_group, replace: { count: num(res.exact_group, lang), group } })}</p>
          <h3 className="mb-3 mt-5 text-sm font-medium">{t("find.bands")}</h3>
          <ul className="flex flex-col gap-2">
            {Object.entries(res.bands).map(([band, n]) => (
              <li key={band} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3 text-sm">
                <span>{lang === "bn" ? band.replace("km", "কি.মি.").replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[+d]) : band}</span>
                <span className="h-3 rounded-full bg-surface-2"><span className="block h-3 rounded-full bg-brand-600" style={{ width: `${(n / max) * 100}%` }} /></span>
                <span className="text-right font-medium">{num(n, lang)}</span>
              </li>
            ))}
          </ul>
          {res.total === 0 && <p className="mt-4 text-sm text-muted">{t("find.none")}</p>}
          <div className="mt-6"><LinkButton to={`/requests/new?hospital=${hospital?.id}`} arrow>{t("find.postRequest")}</LinkButton></div>
        </Card>
      )}
    </Shell>
  );
}

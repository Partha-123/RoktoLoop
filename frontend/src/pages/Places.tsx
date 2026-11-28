import { lazy, Suspense, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useApi } from "../lib/useApi";
import { api } from "../lib/api";
import { hospitalName, num } from "../lib/format";
import type { HospitalT, Lang } from "../lib/types";
import HospitalPicker, { loadAreas, type AreaT } from "../components/HospitalPicker";
import { Badge, BloodGroupPicker, Button, Card, Empty, ErrorBox, Field, Input, LinkButton, Loading, Notice, PageHeader, Select, Shell } from "../components/ui";

const MapView = lazy(() => import("../components/MapView"));
const MapFallback = () => <div className="h-72 animate-pulse rounded-card-sm bg-surface" />;

export function Hospitals() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const [q, setQ] = useState("");
  const [district, setDistrict] = useState("");
  const [type, setType] = useState("");
  const [areas, setAreas] = useState<AreaT[]>([]);
  useEffect(() => { loadAreas().then(setAreas); }, []);
  const cov = useApi<{ total: number }>("/api/hospitals/coverage");
  const { data, loading, error, reload } = useApi<HospitalT[]>(`/api/hospitals?limit=50&q=${encodeURIComponent(q)}&district=${encodeURIComponent(district)}&type=${type}`);
  const districts = areas.flatMap((a) => a.districts.map((d) => d.district)).filter(Boolean).sort();
  return (
    <Shell className="py-10">
      <PageHeader title={t("hospitals.title")} lead={t("hospitals.lead")} />
      {cov.data && <Notice>{t("features:dir.count", { count: cov.data.total, replace: { count: num(cov.data.total, lang) } })}. {t("features:dir.honest")}</Notice>}
      <div className="my-4 grid gap-3 sm:grid-cols-3">
        <Field label={t("hospitals.search")}>{(id) => <Input id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} />}</Field>
        <Field label={t("features:dir.district")}>{(id) => <Select id={id} value={district} onChange={(e) => setDistrict(e.target.value)}><option value="">{t("features:dir.any")}</option>{districts.map((d) => <option key={d}>{d}</option>)}</Select>}</Field>
        <Field label={t("features:dir.type")}>{(id) => <Select id={id} value={type} onChange={(e) => setType(e.target.value)}><option value="">{t("features:dir.any")}</option>
          {["govt_medical_college", "district_hospital", "upazila_health_complex", "specialized", "private_hospital", "hospital", "clinic", "diagnostic", "blood_bank"].map((k) => <option key={k} value={k}>{t(`features:dir.types.${k}`)}</option>)}</Select>}</Field>
      </div>
      <ErrorBox error={error} onRetry={reload} />
      {data && data.length > 0 && (
        <Suspense fallback={<MapFallback />}>
          <MapView pins={data.map((h) => ({ lat: h.lat, lon: h.lon, label: hospitalName(h, lang), href: `/hospitals/${h.id}`, color: h.verified ? "#0F766E" : "#C81E3A" }))} />
        </Suspense>
      )}
      <p className="mt-2 text-xs text-muted">{t("features:dir.attribution")}</p>
      {loading ? <Loading /> : data?.length === 0 ? <div className="mt-4"><Empty>{t("hospitals.empty")}</Empty></div> : (
        <ul className="mt-6 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {data?.map((h) => (
            <li key={h.id}><Link to={`/hospitals/${h.id}`} className="block h-full rounded-card-sm border border-line p-4 hover:border-ink/20">
              <div className="flex items-start justify-between gap-2"><span className="font-medium">{hospitalName(h, lang)}</span>{h.verified && <Badge tone="teal">{t("common.verified")}</Badge>}</div>
              <div className="mt-1 text-sm text-muted">{[h.upazila || h.area, h.district].filter(Boolean).join(", ")}{h.type ? ` · ${t(`features:dir.types.${h.type}`)}` : ""}</div>
            </Link></li>
          ))}
        </ul>
      )}
    </Shell>
  );
}

export function HospitalDetail() {
  const { id = "" } = useParams();
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { data: h, loading, error, reload } = useApi<HospitalT>(`/api/hospitals/${id}`);
  if (loading) return <Shell className="py-10"><Loading /></Shell>;
  if (!h) return <Shell className="py-10"><ErrorBox error={error} onRetry={reload} /></Shell>;
  return (
    <Shell className="py-10">
      <PageHeader title={hospitalName(h, lang)} lead={[h.area, h.district].filter(Boolean).join(", ")}>
        <LinkButton to={`/requests/new?hospital=${h.id}`} arrow>{t("hospitals.requestHere")}</LinkButton>
      </PageHeader>
      <div className="grid gap-6 lg:grid-cols-2">
        <Suspense fallback={<MapFallback />}><MapView className="h-80" zoom={15} pins={[{ lat: h.lat, lon: h.lon, label: hospitalName(h, lang) }]} /></Suspense>
        <Card>
          <dl className="flex flex-col gap-3 text-sm">
            {h.name_bn && lang === "en" && <div><dt className="text-muted">বাংলা</dt><dd lang="bn">{h.name_bn}</dd></div>}
            {h.address && <div><dt className="text-muted">{t("hospitals.address")}</dt><dd>{h.address}</dd></div>}
            {h.phone && <div><dt className="text-muted">{t("hospitals.phone")}</dt><dd><a className="underline" href={`tel:${h.phone}`}>{h.phone}</a></dd></div>}
            <div><dt className="text-muted">{t("requests.title")}</dt><dd>{t("hospitals.openRequests", { count: h.open_requests ?? 0, replace: { count: num(h.open_requests ?? 0, lang) } })}</dd></div>
            <div className="flex flex-wrap gap-2">{h.verified ? <Badge tone="teal">{t("common.verified")}</Badge> : <Badge>{t("common.unverified")}</Badge>}{h.has_blood_bank && <Badge tone="red">{t("hospitals.bloodBank")}</Badge>}</div>
          </dl>
          <p className="mt-4 text-xs text-muted">{t("hospitals.source")}</p>
        </Card>
      </div>
    </Shell>
  );
}

interface Avail { total: number; exact_group: number; bands: Record<string, number>; compatible_groups: string[] }

export function FindDonors() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const [hospital, setHospital] = useState<HospitalT | null>(null);
  const [group, setGroup] = useState("");
  const [res, setRes] = useState<Avail | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function check() {
    if (!hospital || !group) return;
    setBusy(true); setErr(null);
    try { setRes(await api.get<Avail>(`/api/donors/availability?hospital_id=${hospital.id}&blood_group=${encodeURIComponent(group)}`)); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  }
  const max = res ? Math.max(1, ...Object.values(res.bands)) : 1;
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t("find.title")} lead={t("find.lead")} />
      <Card className="flex flex-col gap-5">
        <Field label={t("find.hospital")} required>{(id) => <HospitalPicker id={id} value={hospital?.id ?? ""} onChange={(h) => { setHospital(h); setRes(null); }} />}</Field>
        <BloodGroupPicker value={group} onChange={(g) => { setGroup(g); setRes(null); }} label={t("find.group")} />
        <ErrorBox error={err} />
        <Button onClick={check} loading={busy} disabled={!hospital || !group} className="self-start">{t("find.check")}</Button>
      </Card>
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

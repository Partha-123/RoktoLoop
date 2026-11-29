// Donor & requester screens for: eligibility per donation type, achievements
// (badges), public donor profile, donation history, rare donor registry,
// recurring-patient plans and donor pools.
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { bags, dateOnly, hospitalName, num } from "../lib/format";
import type { HospitalT, Lang } from "../lib/types";
import HospitalPicker from "../components/HospitalPicker";
import { HospitalBadge, MilestoneBadge, type HospitalBadgeT } from "../components/BadgeArt";
import {
  BagProgress, Badge, BloodGroupPicker, Button, Card, Dialog, Empty, ErrorBox, Field, GroupBadge, Input, LinkButton, Loading,
  Notice, PageHeader, Select, Shell, Textarea, Toggle,
} from "../components/ui";

function useTf() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const tf = (k: string, o?: Record<string, unknown>) => t(`features:${k}`, o);
  const pick = (en: string, bn: string) => (lang === "bn" && bn ? bn : en);
  return { t, tf, lang, pick };
}
const isoDay = (d: string) => `${d}T06:00:00Z`; // a Dhaka calendar date shown via dateOnly

/* ================================================================ eligibility */
interface ProductStatus { product: string; name_en: string; name_bn: string; opted_in: boolean; eligible: boolean; next_eligible: string | null; days_left: number; receiving_alerts: boolean }
interface EligT { products: ProductStatus[]; remind_when_eligible: boolean }

export function EligibilityPanel() {
  const { tf, lang, pick } = useTf();
  const { data, loading, error, reload, setData } = useApi<EligT>("/api/donor/eligibility");
  const [err, setErr] = useState<unknown>(null);
  if (loading && !data) return <Card><Loading /></Card>;
  if (!data) return <Card><ErrorBox error={error} onRetry={reload} /></Card>;
  async function save(body: Record<string, unknown>) {
    setErr(null);
    try { await api.patch("/api/donor/preferences", body); reload(); } catch (x) { setErr(x); }
  }
  const opted = data.products.filter((p) => p.opted_in).map((p) => p.product);
  return (
    <Card>
      <h2 className="mb-3 text-lg font-semibold">{tf("elig.title")}</h2>
      <ul className="flex flex-col gap-3">{data.products.map((p) => (
        <li key={p.product} className="rounded-card-sm border border-line p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">{pick(p.name_en, p.name_bn)}</span>
            {!p.opted_in ? <Badge>{tf("elig.off")}</Badge> : p.eligible ? <Badge tone="green">{tf("elig.eligible")}</Badge>
              : <Badge tone="amber">{tf("elig.wait", { date: dateOnly(isoDay(p.next_eligible!), lang), days: num(p.days_left, lang) })}</Badge>}
          </div>
          {p.opted_in && !p.eligible && <p className="mt-2 text-sm text-muted">{tf("elig.paused", { product: pick(p.name_en, p.name_bn) })}</p>}
        </li>))}
      </ul>
      <fieldset className="mt-4">
        <legend className="mb-2 text-sm font-medium">{tf("elig.products")}</legend>
        <div className="flex flex-col gap-1">{data.products.map((p) => (
          <Toggle key={p.product} label={pick(p.name_en, p.name_bn)} checked={p.opted_in} onChange={(v) => {
            const next = v ? [...opted, p.product] : opted.filter((x) => x !== p.product);
            if (next.length) save({ products: next });
          }} />))}
        </div>
      </fieldset>
      <div className="mt-2"><Toggle label={tf("elig.remind")} checked={data.remind_when_eligible} onChange={(v) => { setData({ ...data, remind_when_eligible: v }); save({ remind_when_eligible: v }); }} /></div>
      <ErrorBox error={err} />
      <p className="mt-3 text-xs text-muted">{tf("elig.review")} <Link className="underline" to="/donor/donations">{tf("donations.title")}</Link></p>
    </Card>
  );
}

/* ================================================================ achievements */
interface MilestoneT { code: string; kind: string; threshold: number; name_en: string; name_bn: string; icon: string; earned: boolean; new: boolean }
interface BadgesT { verified_donations: number; milestones: MilestoneT[]; hospitals?: (HospitalBadgeT & { new: boolean })[]; next: { code: string; missing: number } | null; visibility?: string; public_id?: string | null; donor_since?: string }

export function Achievements() {
  const { t, tf, lang, pick } = useTf();
  const { data, loading, error, reload } = useApi<BadgesT>("/api/me/badges");
  const [celebrate, setCelebrate] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!data) return;
    const fresh = [...data.milestones.filter((m) => m.new).map((m) => pick(m.name_en, m.name_bn)),
      ...(data.hospitals ?? []).filter((h) => h.new).map((h) => pick(h.name_en, h.name_bn))];
    if (fresh.length) setCelebrate(fresh.join(", "));
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  if (loading && !data) return <Card><Loading /></Card>;
  if (!data) return <Card><ErrorBox error={error} onRetry={reload} /></Card>;
  const nextDef = data.next ? data.milestones.find((m) => m.code === data.next!.code) : null;
  const link = data.public_id ? `${location.origin}/donors/${data.public_id}` : "";
  return (
    <Card className="lg:col-span-2">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">{tf("badges.title")}</h2>
        <span className="text-sm font-medium">{tf("badges.verified", { count: data.verified_donations, replace: { count: num(data.verified_donations, lang) } })}</span>
      </div>
      <p className="mb-4 text-sm text-muted">{tf("badges.lead")}</p>
      <ul className="flex flex-wrap gap-3" aria-label={tf("badges.title")}>
        {data.milestones.map((m) => <li key={m.code}><MilestoneBadge name={pick(m.name_en, m.name_bn)} threshold={m.threshold} earned={m.earned} icon={m.icon} /></li>)}
      </ul>
      <p className="mt-3 text-sm">{nextDef ? tf("badges.next", { n: num(data.next!.missing, lang), name: pick(nextDef.name_en, nextDef.name_bn) }) : tf("badges.allEarned")}</p>
      {nextDef && <div className="mt-2 h-2 rounded-full bg-surface-2" role="progressbar" aria-valuemin={0} aria-valuemax={nextDef.threshold} aria-valuenow={data.verified_donations}>
        <div className="h-2 rounded-full bg-brand-600" style={{ width: `${Math.min(100, (data.verified_donations / nextDef.threshold) * 100)}%` }} /></div>}
      <h3 className="mb-3 mt-6 font-semibold">{tf("badges.hospitals")}</h3>
      {!data.hospitals?.length ? <Empty>{tf("badges.hospitalsEmpty")}</Empty> : (
        <ul className="flex flex-wrap gap-3">{data.hospitals.map((h) => <li key={h.hospital_id}><HospitalBadge b={h} /></li>)}</ul>
      )}
      <div className="mt-6 grid gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
        <Field label={tf("badges.visibility")}>{(id) => (
          <Select id={id} value={data.visibility} onChange={async (e) => { await api.patch("/api/donor/preferences", { badge_visibility: e.target.value }); reload(); }}>
            {["milestones", "all", "hidden"].map((v) => <option key={v} value={v}>{tf(`badges.vis_${v}`)}</option>)}
          </Select>)}</Field>
        {data.public_id && data.visibility !== "hidden" && (
          <div className="flex gap-2">
            <LinkButton to={`/donors/${data.public_id}`} variant="outline">{tf("badges.publicLink")}</LinkButton>
            <Button variant="light" onClick={() => navigator.clipboard?.writeText(link).then(() => setCopied(true))}>{copied ? tf("badges.copied") : tf("badges.share")}</Button>
          </div>)}
      </div>
      <Dialog open={!!celebrate} onClose={() => { setCelebrate(null); api.post("/api/me/badges/seen").catch(() => {}); }} title={tf("badges.newTitle")}>
        <div className="flex flex-col items-center gap-4 text-center">
          <div className="text-5xl motion-safe:animate-bounce" aria-hidden>🩸</div>
          <p>{tf("badges.newText", { name: celebrate })}</p>
          <Button onClick={() => { setCelebrate(null); api.post("/api/me/badges/seen").catch(() => {}); }}>{tf("badges.close")}</Button>
        </div>
      </Dialog>
      <span className="sr-only">{t("common.saved")}</span>
    </Card>
  );
}

/* ================================================================ public profile */
interface PublicProfileT { display_name: string; donor_since: string; verified_donations: number; milestones: MilestoneT[]; hospitals: HospitalBadgeT[] | null; visibility: string; is_me: boolean; has_photo: boolean; bio: string; district: { name_en: string; name_bn: string } | null }

export function PublicProfile() {
  const { id = "" } = useParams();
  const { tf, lang, pick } = useTf();
  const { me, loading: authLoading } = useAuth();
  const { data, loading, error, reload } = useApi<PublicProfileT>(me ? `/api/donors/${id}/profile` : null);
  useEffect(() => { // donor profiles are never indexed by search engines
    const m = document.createElement("meta"); m.name = "robots"; m.content = "noindex, nofollow";
    document.head.appendChild(m);
    return () => { document.head.removeChild(m); };
  }, []);
  if (!authLoading && !me) return <Shell className="py-10"><Notice>{tf("errors.PROFILE_NOT_AVAILABLE")} <Link className="underline" to={`/login?next=/donors/${id}`}>→</Link></Notice></Shell>;
  if (loading || authLoading) return <Shell className="py-10"><Loading /></Shell>;
  if (!data) return <Shell className="py-10"><ErrorBox error={error} onRetry={reload} /></Shell>;
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={tf("profile.title", { name: data.display_name })} lead={tf("profile.since", { date: dateOnly(data.donor_since, lang) })} />
      {(data.has_photo || data.district || data.bio) && <Card className="mb-6 flex items-center gap-4">
        {data.has_photo && <img src={`/api/donors/${id}/photo`} alt={data.display_name} className="h-20 w-20 shrink-0 rounded-full object-cover" />}
        <div className="min-w-0">{data.district && <p className="text-sm text-muted">{pick(data.district.name_en, data.district.name_bn)}</p>}{data.bio && <p className="whitespace-pre-line break-words">{data.bio}</p>}</div>
      </Card>}
      <Card>
        <p className="mb-4 text-lg font-semibold">{tf("badges.verified", { count: data.verified_donations, replace: { count: num(data.verified_donations, lang) } })}</p>
        {data.milestones.length === 0 ? <Empty>{tf("badges.hospitalsEmpty")}</Empty> : (
          <ul className="flex flex-wrap gap-3">{data.milestones.map((m) => <li key={m.code}><MilestoneBadge name={pick(m.name_en, m.name_bn)} threshold={m.threshold} earned icon={m.icon} /></li>)}</ul>)}
        {data.hospitals ? (
          <><h2 className="mb-3 mt-6 font-semibold">{tf("badges.hospitals")}</h2>
            <ul className="flex flex-wrap gap-3">{data.hospitals.map((h) => <li key={h.hospital_id}><HospitalBadge b={h} /></li>)}</ul></>
        ) : <p className="mt-4 text-sm text-muted">{tf("profile.milestonesOnly")}</p>}
      </Card>
    </Shell>
  );
}

/* ================================================================ donation history */
interface RecordT { id: string; donation_type: string; type_en: string; type_bn: string; date: string; verification: string; hospital: Pick<HospitalT, "id" | "name_en" | "name_bn"> | null; editable: boolean; counts_for_badges: boolean }

export function MyDonations() {
  const { t, tf, lang, pick } = useTf();
  const { meta } = useAuth();
  const { data, loading, error, reload } = useApi<RecordT[]>("/api/donor/donations");
  const today = new Date(Date.now() + 6 * 3600e3).toISOString().slice(0, 10);
  const [f, setF] = useState({ donation_type: "whole_blood", date: "", note: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function add(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null);
    try { await api.post("/api/donor/donations", f); setF({ ...f, date: "", note: "" }); reload(); } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <Shell className="max-w-2xl py-10">
      <PageHeader title={tf("donations.title")} lead={tf("donations.lead")} />
      <Card className="mb-6">
        <form onSubmit={add} className="grid gap-4 sm:grid-cols-3">
          <Field label={tf("donations.type")}>{(id) => (
            <Select id={id} value={f.donation_type} onChange={(e) => setF({ ...f, donation_type: e.target.value })}>
              {(meta?.products ?? [{ code: "whole_blood", name_en: "Whole blood", name_bn: "সম্পূর্ণ রক্ত" }]).map((p) => <option key={p.code} value={p.code}>{pick(p.name_en, p.name_bn)}</option>)}
            </Select>)}</Field>
          <Field label={tf("donations.date")} required>{(id) => <Input id={id} type="date" required max={today} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} />}</Field>
          <Field label={tf("donations.note")}>{(id) => <Input id={id} maxLength={200} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />}</Field>
          <div className="sm:col-span-3"><ErrorBox error={err} /><Button type="submit" loading={busy} disabled={!f.date}>{tf("donations.add")}</Button></div>
        </form>
      </Card>
      {loading ? <Loading /> : !data ? <ErrorBox error={error} onRetry={reload} /> : data.length === 0 ? <Empty>{tf("donations.empty")}</Empty> : (
        <ul className="flex flex-col gap-2">{data.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-card-sm border border-line p-3">
            <div><div className="font-medium">{pick(r.type_en, r.type_bn)} · {dateOnly(isoDay(r.date), lang)}</div>
              <div className="text-sm text-muted">{r.hospital ? hospitalName(r.hospital, lang) : "—"}</div></div>
            <div className="flex items-center gap-2">
              <Badge tone={r.verification === "verified" ? "green" : r.verification === "revoked" ? "neutral" : "amber"}>{tf(`donations.status.${r.verification}`)}</Badge>
              {r.editable && <Button variant="light" onClick={async () => { await api.del(`/api/donor/donations/${r.id}`).catch(setErr); reload(); }}>{tf("donations.delete")}</Button>}
            </div>
          </li>))}
        </ul>)}
      <p className="mt-6 text-sm"><Link className="underline" to="/dashboard">{t("common.back")}</Link></p>
    </Shell>
  );
}

/* ================================================================ rare registry */
interface RegistryT { eligible_group: boolean; blood_group: string; member: boolean; since: string | null; radius_km: number; emergency_only: boolean; contact_channel: string; group_verified: boolean }

export function RegistryCard() {
  const { tf, lang } = useTf();
  const { data, reload } = useApi<RegistryT>("/api/donor/registry");
  const [f, setF] = useState({ consent: false, radius_km: 40, emergency_only: false, contact_channel: "app" });
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { if (data) setF({ consent: data.member, radius_km: data.radius_km, emergency_only: data.emergency_only, contact_channel: data.contact_channel }); }, [data]);
  if (!data || !data.eligible_group) return null; // only shown to donors with a rare group
  async function save() { setErr(null); try { await api.put("/api/donor/registry", f); reload(); } catch (x) { setErr(x); } }
  return (
    <Card>
      <h2 className="mb-2 text-lg font-semibold">{tf("registry.title")}</h2>
      <p className="mb-3 text-sm">{tf("registry.lead", { group: data.blood_group })}</p>
      {data.member && <Notice tone="ok">{tf("registry.member", { date: dateOnly(data.since!, lang) })}</Notice>}
      {data.member && !data.group_verified && <p className="mt-2 text-sm text-muted">{tf("registry.unverified")}</p>}
      <div className="mt-3 flex flex-col gap-3">
        {!data.member && <label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-1 h-5 w-5" checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} />{tf("registry.consent")}</label>}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tf("registry.radius")}>{(id) => <Select id={id} value={f.radius_km} onChange={(e) => setF({ ...f, radius_km: Number(e.target.value) })}>{[20, 40, 60, 100, 200].map((k) => <option key={k} value={k}>{num(k, lang)}</option>)}</Select>}</Field>
          <Field label={tf("registry.channel")}>{(id) => <Select id={id} value={f.contact_channel} onChange={(e) => setF({ ...f, contact_channel: e.target.value })}>{["app", "push", "email"].map((c) => <option key={c} value={c}>{tf(`registry.channel_${c}`)}</option>)}</Select>}</Field>
        </div>
        <Toggle label={tf("registry.emergencyOnly")} checked={f.emergency_only} onChange={(v) => setF({ ...f, emergency_only: v })} />
        <ErrorBox error={err} />
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => save()} disabled={!data.member && !f.consent}>{data.member ? tf("registry.save") : tf("registry.join")}</Button>
          {data.member && <Button variant="danger" onClick={async () => { await api.del("/api/donor/registry"); reload(); }}>{tf("registry.leave")}</Button>}
        </div>
        <p className="text-xs text-muted">{tf("registry.privacy")}</p>
      </div>
    </Card>
  );
}

/* ================================================================ pools (donor side) */
interface PoolT { plan_id: string; patient: string; blood_group: string; units: number; product_en: string; product_bn: string; hospital: Pick<HospitalT, "id" | "name_en" | "name_bn">; my_status: string; paused_until: string | null; next_due: string[]; current_cycle: { request_id: string; due: string; alert_id: string | null; alert_state: string | null; remaining: number } | null }

export function PoolsCard() {
  const { tf, lang, pick } = useTf();
  const { data, loading, reload } = useApi<PoolT[]>("/api/me/pools");
  const [err, setErr] = useState<unknown>(null);
  const [note, setNote] = useState("");
  if (loading || !data?.length) return null;
  async function act(planId: string, action: string) { setErr(null); try { await api.post(`/api/me/pools/${planId}`, { action, days: 14 }); reload(); } catch (x) { setErr(x); } }
  return (
    <Card className="lg:col-span-2">
      <h2 className="mb-4 text-lg font-semibold">{tf("pools.title")}</h2>
      <ErrorBox error={err} />{note && <Notice tone="ok">{note}</Notice>}
      <ul className="grid gap-3 md:grid-cols-2">{data.map((p) => (
        <li key={p.plan_id} className="rounded-card-sm border border-line p-4">
          <div className="flex items-center gap-3"><GroupBadge group={p.blood_group} />
            <div className="min-w-0"><div className="font-semibold">{p.patient || "—"} · {bags(p.units, lang)} {pick(p.product_en, p.product_bn)}</div>
              <div className="truncate text-sm text-muted">{hospitalName(p.hospital, lang)}</div></div></div>
          {p.next_due.length > 0 && <p className="mt-2 text-sm">{tf("pools.nextDue", { dates: p.next_due.map((d) => dateOnly(isoDay(d), lang)).join(", ") })}</p>}
          {p.my_status === "paused" && p.paused_until && <Badge>{tf("pools.pausedUntil", { date: dateOnly(p.paused_until, lang) })}</Badge>}
          {p.current_cycle && p.current_cycle.remaining > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-sm font-medium">{tf("pools.openNow", { remaining: bags(p.current_cycle.remaining, lang) })}</span>
              <LinkButton to={`/requests/${p.current_cycle.request_id}`}>{tf("pools.canDonate")}</LinkButton>
              {p.current_cycle.alert_id && p.current_cycle.alert_state !== "unavailable" && (
                <Button variant="light" onClick={async () => { await api.post(`/api/alerts/${p.current_cycle!.alert_id}/respond`, { response: "unavailable" }).catch(setErr); setNote(tf("pools.answered")); reload(); }}>{tf("pools.cant")}</Button>)}
            </div>)}
          <div className="mt-3 flex flex-wrap gap-2">
            {p.my_status === "active" ? <Button variant="light" onClick={() => act(p.plan_id, "pause")}>{tf("pools.pause")}</Button>
              : <Button variant="light" onClick={() => act(p.plan_id, "resume")}>{tf("pools.resume")}</Button>}
            <Button variant="ghost" onClick={() => act(p.plan_id, "leave")}>{tf("pools.leave")}</Button>
          </div>
        </li>))}
      </ul>
    </Card>
  );
}

/* ================================================================ plans (requester side) */
interface PlanT {
  id: string; patient_alias: string; blood_group: string; units: number; product: string; product_en: string; product_bn: string; interval_days: number;
  start_date: string; end_date: string | null; lead_days: number; status: string; instructions: string; hospital: Pick<HospitalT, "id" | "name_en" | "name_bn" | "district">;
  condition_label?: string; invite_code?: string;
  health?: { active_members: number; min_pool: number; recommended_pool: number; cooldown_days: number; too_small: boolean; forecast: { cycle: number; due: string; eligible: number; needed: number; short: boolean }[] };
  cycles?: { cycle: number; due: string; state: string; request_id: string | null; request_status: string | null; progress: { required: number; confirmed: number; pending: number } | null }[];
  members?: { member_id: string; name: string; status: string; verified_donations: number }[];
}

export function Plans() {
  const { t, tf, lang, pick } = useTf();
  const { me, meta } = useAuth();
  const nav = useNavigate();
  const { data, loading, error, reload } = useApi<PlanT[]>("/api/plans");
  const today = new Date(Date.now() + 6 * 3600e3).toISOString().slice(0, 10);
  const [f, setF] = useState({ blood_group: "", units: 1, product: "whole_blood", hospital_id: "", interval_days: 21, start_date: today, end_date: "", lead_days: 5,
    patient_alias: "", condition_label: "", instructions: "", contact_phone: me?.phone ?? "" });
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  async function create(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null);
    try { const p = await api.post<PlanT>("/api/plans", { ...f, end_date: f.end_date || null }); nav(`/plans/${p.id}`); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={tf("plans.title")} lead={tf("plans.lead")}><Button onClick={() => setOpen(!open)}>{tf("plans.new")}</Button></PageHeader>
      {open && (
        <form onSubmit={create} className="mb-8 flex flex-col gap-5">
          <Card className="flex flex-col gap-5">
            <Field label={tf("plans.alias")} hint={tf("plans.aliasHint")}>{(id) => <Input id={id} maxLength={40} value={f.patient_alias} onChange={(e) => setF({ ...f, patient_alias: e.target.value })} />}</Field>
            <Field label={tf("plans.condition")} hint={tf("plans.conditionHint")}>{(id) => <Input id={id} maxLength={60} value={f.condition_label} onChange={(e) => setF({ ...f, condition_label: e.target.value })} />}</Field>
            <BloodGroupPicker value={f.blood_group} onChange={(g) => setF({ ...f, blood_group: g })} label={t("bloodGroup")} />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={tf("products.label")}>{(id) => <Select id={id} value={f.product} onChange={(e) => setF({ ...f, product: e.target.value })}>{(meta?.products ?? []).map((p) => <option key={p.code} value={p.code}>{pick(p.name_en, p.name_bn)}</option>)}</Select>}</Field>
              <Field label={tf("plans.units")}>{(id) => <Select id={id} value={f.units} onChange={(e) => setF({ ...f, units: Number(e.target.value) })}>{[1, 2, 3, 4].map((n) => <option key={n} value={n}>{num(n, lang)}</option>)}</Select>}</Field>
            </div>
            <Field label={t("create.hospital")} required>{(id) => <HospitalPicker id={id} value={f.hospital_id} onChange={(h) => setF({ ...f, hospital_id: h?.id ?? "" })} />}</Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={tf("plans.interval")} hint={tf("plans.intervalHint")} required>{(id) => <Input id={id} type="number" min={7} max={180} value={f.interval_days} onChange={(e) => setF({ ...f, interval_days: Number(e.target.value) })} />}</Field>
              <Field label={tf("plans.leadDays")}>{(id) => <Input id={id} type="number" min={1} max={10} value={f.lead_days} onChange={(e) => setF({ ...f, lead_days: Number(e.target.value) })} />}</Field>
              <Field label={tf("plans.start")} required>{(id) => <Input id={id} type="date" min={today} value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} />}</Field>
              <Field label={tf("plans.end")}>{(id) => <Input id={id} type="date" min={f.start_date} value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} />}</Field>
            </div>
            <Field label={tf("plans.instructions")}>{(id) => <Textarea id={id} rows={2} maxLength={300} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} />}</Field>
            <Field label={tf("plans.phone")} required>{(id) => <Input id={id} type="tel" value={f.contact_phone} onChange={(e) => setF({ ...f, contact_phone: e.target.value })} />}</Field>
          </Card>
          <ErrorBox error={err} />
          <Button type="submit" loading={busy} disabled={!f.blood_group || !f.hospital_id} className="self-start">{tf("plans.create")}</Button>
        </form>
      )}
      <h2 className="mb-3 font-semibold">{tf("plans.mine")}</h2>
      {loading ? <Loading /> : !data ? <ErrorBox error={error} onRetry={reload} /> : data.length === 0 ? <Empty>{tf("plans.empty")}</Empty> : (
        <ul className="flex flex-col gap-3">{data.map((p) => (
          <li key={p.id}><Link to={`/plans/${p.id}`} className="flex items-center gap-3 rounded-card-sm border border-line p-4 hover:border-ink/20">
            <GroupBadge group={p.blood_group} />
            <div className="min-w-0 flex-1"><div className="font-medium">{p.patient_alias || "—"} · {bags(p.units, lang)} {pick(p.product_en, p.product_bn)}</div>
              <div className="truncate text-sm text-muted">{hospitalName(p.hospital, lang)} · {num(p.interval_days, lang)} {lang === "bn" ? "দিন পরপর" : "day interval"}</div></div>
            <Badge tone={p.status === "active" ? "green" : "neutral"}>{tf(`plans.status.${p.status}`)}</Badge>
          </Link></li>))}
        </ul>)}
    </Shell>
  );
}

export function PlanDetail() {
  const { id = "" } = useParams();
  const { t, tf, lang, pick } = useTf();
  const { data: p, loading, error, reload } = useApi<PlanT>(`/api/plans/${id}`);
  const [err, setErr] = useState<unknown>(null);
  const [copied, setCopied] = useState(false);
  const [endOpen, setEndOpen] = useState(false);
  if (loading && !p) return <Shell className="py-10"><Loading /></Shell>;
  if (!p) return <Shell className="py-10"><ErrorBox error={error} onRetry={reload} /></Shell>;
  const link = `${location.origin}/join/${p.invite_code}`;
  async function patch(body: Record<string, unknown>) { setErr(null); try { await api.patch(`/api/plans/${id}`, body); reload(); } catch (x) { setErr(x); } }
  const h = p.health!;
  return (
    <Shell className="py-8">
      <PageHeader title={`${p.patient_alias || "—"} · ${p.blood_group}`} lead={`${bags(p.units, lang)} ${pick(p.product_en, p.product_bn)} · ${hospitalName(p.hospital, lang)} · ${num(p.interval_days, lang)} ${lang === "bn" ? "দিন পরপর" : "days"}`}>
        <Badge tone={p.status === "active" ? "green" : "neutral"}>{tf(`plans.status.${p.status}`)}</Badge>
      </PageHeader>
      <ErrorBox error={err} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-2 text-lg font-semibold">{tf("plans.health")}</h2>
          <p className="font-medium">{tf("plans.members", { count: h.active_members, replace: { count: num(h.active_members, lang) } })}</p>
          <p className="mt-2 text-sm">{tf("plans.minPool", { min: num(h.min_pool, lang), rec: num(h.recommended_pool, lang), cooldown: num(h.cooldown_days, lang) })}</p>
          <div className="mt-3">{h.too_small ? <Notice tone="warn">{tf("plans.tooSmall")}</Notice> : <Notice tone="ok">{tf("plans.okSize")}</Notice>}</div>
          <h3 className="mb-2 mt-4 text-sm font-medium">{tf("plans.forecast")}</h3>
          <ul className="flex flex-col gap-1 text-sm">{h.forecast.map((c) => (
            <li key={c.cycle} className="flex justify-between gap-2"><span>{dateOnly(isoDay(c.due), lang)}</span>
              <Badge tone={c.short ? "amber" : "green"}>{tf("plans.eligibleOf", { eligible: num(c.eligible, lang), needed: num(c.needed, lang) })}</Badge></li>))}
          </ul>
        </Card>
        <Card>
          <h2 className="mb-2 text-lg font-semibold">{tf("plans.invite")}</h2>
          <p className="mb-3 text-sm text-muted">{tf("plans.inviteText")}</p>
          <code className="block break-all rounded-card-sm bg-surface p-3 text-sm">{link}</code>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => navigator.clipboard?.writeText(link).then(() => setCopied(true))}>{copied ? tf("badges.copied") : tf("plans.copy")}</Button>
            <Button variant="ghost" onClick={async () => { await api.post(`/api/plans/${id}/invite-code`).catch(setErr); reload(); }}>{tf("plans.newCode")}</Button>
          </div>
          <h3 className="mb-2 mt-5 font-semibold">{tf("plans.members")}</h3>
          {!p.members?.length ? <Empty>{tf("plans.noMembers")}</Empty> : (
            <ul className="flex flex-col gap-2">{p.members.map((m) => (
              <li key={m.member_id} className="flex items-center justify-between gap-2 text-sm"><span>{m.name} · {tf(`donations.status.verified`)}: {num(m.verified_donations, lang)}</span>
                <span className="flex items-center gap-2"><Badge>{m.status}</Badge>
                  <Button variant="ghost" onClick={async () => { await api.post(`/api/plans/${id}/members/${m.member_id}/remove`).catch(setErr); reload(); }}>{tf("plans.remove")}</Button></span></li>))}
            </ul>)}
        </Card>
        <Card className="lg:col-span-2">
          <h2 className="mb-3 text-lg font-semibold">{tf("plans.cycles")}</h2>
          {!p.cycles?.length ? <Empty>—</Empty> : (
            <ul className="grid gap-3 md:grid-cols-2">{p.cycles.map((c) => (
              <li key={c.cycle} className="rounded-card-sm border border-line p-3">
                <div className="mb-2 flex items-center justify-between gap-2"><span className="font-medium">#{num(c.cycle, lang)} · {dateOnly(isoDay(c.due), lang)}</span>
                  <Badge tone={c.state === "missed" ? "amber" : "neutral"}>{c.request_status ? t(`reqStatus.${c.request_status}`) : tf(`plans.cycleState.${c.state}`)}</Badge></div>
                {c.progress && <BagProgress required={c.progress.required} confirmed={c.progress.confirmed} pending={c.progress.pending} lang={lang} />}
                {c.request_id && <Link className="mt-2 inline-block text-sm underline" to={`/requests/${c.request_id}`}>→</Link>}
              </li>))}
            </ul>)}
        </Card>
      </div>
      {p.status !== "ended" && p.status !== "suspended" && (
        <div className="mt-6 flex flex-wrap gap-2">
          {p.status === "active" ? <Button variant="light" onClick={() => patch({ status: "paused" })}>{tf("plans.pauseBtn")}</Button>
            : <Button variant="light" onClick={() => patch({ status: "active" })}>{tf("plans.resumeBtn")}</Button>}
          <Button variant="danger" onClick={() => setEndOpen(true)}>{tf("plans.endBtn")}</Button>
        </div>)}
      <Dialog open={endOpen} onClose={() => setEndOpen(false)} title={tf("plans.endBtn")}>
        <p className="mb-5 text-sm text-muted">{tf("plans.endConfirm")}</p>
        <div className="flex justify-end gap-2"><Button variant="light" onClick={() => setEndOpen(false)}>{t("common.back")}</Button>
          <Button variant="danger" onClick={() => { setEndOpen(false); patch({ status: "ended" }); }}>{tf("plans.endBtn")}</Button></div>
      </Dialog>
    </Shell>
  );
}

interface JoinT { patient: string; blood_group: string; units: number; product_en: string; product_bn: string; interval_days: number; hospital: { name_en: string; name_bn: string; district: string }; already_member: boolean; is_requester: boolean }

export function JoinPool() {
  const { code = "" } = useParams();
  const { tf, lang, pick } = useTf();
  const { me, loading: authLoading } = useAuth();
  const { data, loading, error, reload } = useApi<JoinT>(me ? `/api/pools/join/${code}` : null);
  const [done, setDone] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  if (!authLoading && !me) return <Shell className="max-w-xl py-10"><Card><p className="mb-3">{tf("join.title")}</p><LinkButton to={`/login?next=/join/${code}`}>→</LinkButton></Card></Shell>;
  if (loading || authLoading) return <Shell className="py-10"><Loading /></Shell>;
  if (!data) return <Shell className="max-w-xl py-10"><ErrorBox error={error} onRetry={reload} /></Shell>;
  return (
    <Shell className="max-w-xl py-10">
      <PageHeader title={tf("join.title")} />
      <Card className="flex flex-col gap-4">
        <div className="flex items-center gap-3"><GroupBadge group={data.blood_group} />
          <p>{tf("join.text", { patient: data.patient || "—", units: bags(data.units, lang), group: data.blood_group, product: pick(data.product_en, data.product_bn), days: num(data.interval_days, lang), hospital: hospitalName(data.hospital, lang) })}</p></div>
        <p className="text-sm text-muted">{tf("join.consent")}</p>
        <ErrorBox error={err} />
        {data.is_requester ? <Notice>{tf("join.own")}</Notice> : done || data.already_member ? <Notice tone="ok">{done ? tf("join.joined") : tf("join.already")}</Notice> : (
          <Button onClick={async () => { setErr(null); try { await api.post(`/api/pools/join/${code}`); setDone(true); } catch (x) { setErr(x); } }}>{tf("join.btn")}</Button>)}
      </Card>
    </Shell>
  );
}

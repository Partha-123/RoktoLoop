import { lazy, Suspense, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { bags, dateOnly, dateTime, hospitalName, num } from "../lib/format";
import type { Funnel, HospitalT, Lang, Progress, RequestT } from "../lib/types";
import HospitalPicker, { NEW_HOSPITAL } from "../components/HospitalPicker";
import { IdCardPicker, ProfessionInput } from "./Staff";
import { LangSwitch } from "../components/LangSwitch";
import { Achievements, EligibilityPanel, PoolsCard, RegistryCard } from "./Features";
import {
  BagProgress, Badge, BloodGroupPicker, Button, Card, Dialog, Empty, ErrorBox, errorText, Field, GroupBadge, Input,
  LinkButton, Loading, LogoMark, Notice, PageHeader, Select, Shell, Toggle,
} from "../components/ui";

const MapView = lazy(() => import("../components/MapView"));

/* ================================================================ auth */
function AuthCard({ title, lead, children }: { title: string; lead?: string; children: React.ReactNode }) {
  return (
    <Shell className="flex max-w-md flex-col items-center py-12">
      <LogoMark className="mb-4 h-12 w-12" />
      <h1 className="text-center text-2xl font-semibold">{title}</h1>
      {lead && <p className="mt-2 text-center text-sm text-muted">{lead}</p>}
      <Card className="mt-6 w-full">{children}</Card>
    </Shell>
  );
}
const safeNext = (n: string | null) => (n && n.startsWith("/") && !n.startsWith("//") ? n : "/dashboard");

export function Login() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const [f, setF] = useState({ email: "", password: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null);
    try { await api.post("/api/auth/login", f); await refresh(); nav(safeNext(sp.get("next"))); } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <AuthCard title={t("auth.loginTitle")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label={t("auth.email")} required>{(id) => <Input id={id} type="email" autoComplete="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}</Field>
        <Field label={t("auth.password")} required>{(id) => <Input id={id} type="password" autoComplete="current-password" required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />}</Field>
        <ErrorBox error={err} />
        <Button type="submit" loading={busy}>{t("auth.login")}</Button>
        <div className="flex flex-wrap justify-between gap-2 text-sm">
          <Link to="/forgot-password" className="underline">{t("auth.forgot")}</Link>
          <span>{t("auth.noAccount")} <Link to={`/register?next=${encodeURIComponent(sp.get("next") ?? "")}`} className="font-medium text-brand-700 underline">{t("auth.register")}</Link></span>
        </div>
      </form>
    </AuthCard>
  );
}

export function Register() {
  const { t, i18n } = useTranslation();
  const { refresh } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const [f, setF] = useState({ full_name: "", email: "", phone: "", password: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // "I am hospital staff or a doctor": hospital, profession and the ID card photo are then required.
  const [isStaff, setIsStaff] = useState(false);
  const [hospital, setHospital] = useState<HospitalT | null>(null);
  const [job, setJob] = useState("");
  const [card, setCard] = useState("");
  const staffReady = !!hospital && job.trim().length >= 2 && !!card;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (isStaff && !staffReady) return;
    setBusy(true); setErr(null);
    try {
      const staff = !isStaff || !hospital ? undefined : {
        job_title: job.trim(), id_card: card,
        ...(hospital.id === NEW_HOSPITAL
          ? { new_hospital: { name: hospital.name_en, name_bn: hospital.name_bn, district: hospital.district, ...(hospital.coords_approx ? {} : { lat: hospital.lat, lon: hospital.lon }) } }
          : { hospital_id: hospital.id }) };
      await api.post("/api/auth/register", { ...f, preferred_language: i18n.language, ...(staff ? { staff } : {}) });
      await refresh();
      nav(isStaff ? "/staff" : sp.get("next") ? safeNext(sp.get("next")) : "/donor/profile?welcome=1");
    } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  const fieldErr = (name: string) => err instanceof ApiError && err.code === "VALIDATION_ERROR" &&
    (err.data.fields as { field: string }[] | undefined)?.some((x) => x.field === name) ? t("errors.VALIDATION_ERROR") : undefined;
  return (
    <AuthCard title={t("auth.registerTitle")} lead={t("auth.registerLead")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label={t("auth.name")} required error={fieldErr("full_name")}>{(id) => <Input id={id} autoComplete="name" required minLength={2} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />}</Field>
        <Field label={t("auth.email")} required error={fieldErr("email")}>{(id) => <Input id={id} type="email" autoComplete="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />}</Field>
        <Field label={t("auth.phone")} required>{(id) => <Input id={id} type="tel" inputMode="tel" autoComplete="tel" placeholder="01XXXXXXXXX" required value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />}</Field>
        <Field label={t("auth.password")} hint={t("auth.passwordHint")} required error={fieldErr("password")}>{(id) => <Input id={id} type="password" autoComplete="new-password" required minLength={8} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />}</Field>
        <Toggle checked={isStaff} onChange={setIsStaff} label={t("places:staff.signupToggle")} />
        {isStaff && <div className="flex flex-col gap-4 rounded-control border border-line p-4">
          <p className="text-sm text-muted">{t("places:staff.signupLead")}</p>
          <Field label={t("places:staff.hospital")} hint={t("places:staff.hospitalHint")} required>{(id) => <HospitalPicker id={id} offline value={hospital?.id ?? ""} onChange={setHospital} />}</Field>
          <Field label={t("places:staff.jobTitle")} hint={t("places:staff.jobHintDoctor")} required>{(id) => <ProfessionInput id={id} value={job} onChange={setJob} />}</Field>
          <Field label={t("places:staff.idCard")} hint={t("places:staff.idCardHint")} required>{(id) => <IdCardPicker id={id} value={card} onChange={setCard} />}</Field>
          {!staffReady && <p className="text-xs font-medium text-bad">{t("places:staff.signupMissing")}</p>}
        </div>}
        <ErrorBox error={err instanceof ApiError && err.code === "VALIDATION_ERROR" ? null : err} />
        <p className="text-xs text-muted">{t("auth.consent")} <Link className="underline" to="/terms">{t("terms.title")}</Link> · <Link className="underline" to="/privacy">{t("privacy.title")}</Link></p>
        <Button type="submit" loading={busy} disabled={isStaff && !staffReady}>{t("auth.register")}</Button>
        <p className="text-sm">{t("auth.haveAccount")} <Link to="/login" className="font-medium text-brand-700 underline">{t("auth.login")}</Link></p>
      </form>
    </AuthCard>
  );
}

export function Forgot() {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  return (
    <AuthCard title={t("auth.forgotTitle")} lead={t("auth.forgotLead")}>
      {sent ? <Notice tone="ok">{t("auth.linkSent")}</Notice> : (
        <form className="flex flex-col gap-4" onSubmit={async (e) => { e.preventDefault(); try { await api.post("/api/auth/forgot", { email }); setSent(true); } catch (x) { setErr(x); } }}>
          <Field label={t("auth.email")} required>{(id) => <Input id={id} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
          <ErrorBox error={err} />
          <Button type="submit">{t("auth.sendLink")}</Button>
        </form>
      )}
    </AuthCard>
  );
}

export function Reset() {
  const { t } = useTranslation();
  const [sp] = useSearchParams();
  const [pw, setPw] = useState("");
  const [done, setDone] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  return (
    <AuthCard title={t("auth.resetTitle")}>
      {done ? <><Notice tone="ok">{t("auth.resetDone")}</Notice><div className="mt-4"><LinkButton to="/login">{t("auth.login")}</LinkButton></div></> : (
        <form className="flex flex-col gap-4" onSubmit={async (e) => { e.preventDefault(); try { await api.post("/api/auth/reset", { token: sp.get("token") ?? "", password: pw }); setDone(true); } catch (x) { setErr(x); } }}>
          <Field label={t("auth.newPassword")} hint={t("auth.passwordHint")} required>{(id) => <Input id={id} type="password" autoComplete="new-password" minLength={8} required value={pw} onChange={(e) => setPw(e.target.value)} />}</Field>
          <ErrorBox error={err} />
          <Button type="submit">{t("common.save")}</Button>
        </form>
      )}
    </AuthCard>
  );
}

/* ================================================================ dashboard */
interface Profile {
  blood_group: string; area_label: string; lat: number; lon: number; last_donation: string | null; available: boolean;
  alerts_enabled: boolean; allow_critical_at_night: boolean; max_alerts_24h: number | null; max_alerts_30d: number | null;
  paused_until: string | null; eligible: boolean; next_eligible_date: string | null; verified: boolean;
}
interface AlertRow { id: string; state: string; sent_at: string; distance_band: string; request: RequestT }
interface MyContribution { contribution_id: string; units: number; status: string; responded_at: string; actions: string[]; progress: Progress; request: RequestT }
interface MyRequest extends RequestT { progress: Progress; funnel: Funnel }

export function Dashboard() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { me } = useAuth();
  const profile = useApi<Profile | null>("/api/donor/profile");
  const alerts = useApi<AlertRow[]>(me?.is_donor ? "/api/donor/alerts" : null);
  const contribs = useApi<MyContribution[]>("/api/me/contributions");
  const mine = useApi<MyRequest[]>("/api/me/requests");
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const p = profile.data;
  const tc = (k: string) => t(`contribution:${k}`);

  return (
    <Shell className="py-8">
      <PageHeader title={t("dash.hello", { name: me?.full_name.split(" ")[0] })}>
        <LinkButton to="/requests/new" arrow>{t("nav.needBlood")}</LinkButton>
      </PageHeader>

      {profile.loading ? <Loading /> : !p ? (
        <Card className="mb-6 flex flex-col gap-3 border-brand-600/30 bg-brand-50 sm:flex-row sm:items-center sm:justify-between">
          <div><h2 className="font-semibold">{t("dash.becomeDonor")}</h2><p className="text-sm text-muted">{t("dash.becomeDonorText")}</p></div>
          <LinkButton to="/donor/profile">{t("dash.becomeDonor")}</LinkButton>
        </Card>
      ) : (
        <Card className="mb-6 flex flex-wrap items-center gap-4">
          <GroupBadge group={p.blood_group} />
          <div className="flex-1">
            <div className="flex flex-wrap gap-2">
              {p.eligible ? <Badge tone="green">{t("dash.eligible")}</Badge> : <Badge tone="amber">{t("dash.notEligible", { date: p.next_eligible_date ? dateOnly(p.next_eligible_date, lang) : "" })}</Badge>}
              {p.paused_until ? <Badge>{t("dash.paused")}</Badge> : p.available && p.alerts_enabled ? <Badge tone="teal">{t("dash.availability")}</Badge> : <Badge>{t("dash.paused")}</Badge>}
            </div>
            <p className="mt-1 text-sm text-muted">{p.area_label}</p>
          </div>
          <LinkButton to="/donor/profile" variant="outline">{t("common.edit")}</LinkButton>
        </Card>
      )}

      {(me?.role === "volunteer" || me?.role === "admin") && (
        <Card className="mb-6 flex items-center justify-between gap-3"><h2 className="font-semibold">{t("dash.volunteerTitle")}</h2><LinkButton to="/admin/requests" variant="dark">{t("dash.openAdmin")}</LinkButton></Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {p && <EligibilityPanel />}
        {p && <RegistryCard />}
        {p && <Achievements />}
        {p && <PoolsCard />}
        <Card className="flex flex-wrap items-center justify-between gap-3 lg:col-span-2">
          <div><h2 className="font-semibold">{t("features:plans.title")}</h2><p className="text-sm text-muted">{t("features:plans.lead")}</p></div>
          <LinkButton to="/plans" variant="outline">{t("features:plans.mine")}</LinkButton>
        </Card>
        {me?.is_donor && (
          <Card>
            <h2 className="mb-4 text-lg font-semibold">{t("dash.alertsTitle")}</h2>
            {alerts.loading ? <Loading /> : !alerts.data?.length ? <Empty>{t("dash.noAlerts")}</Empty> : (
              <ul className="flex flex-col gap-2">{alerts.data.map((a) => (
                <li key={a.id}><Link to={`/requests/${a.request.id}`} className="flex items-center gap-3 rounded-card-sm border border-line p-3 hover:border-ink/20">
                  <GroupBadge group={a.request.blood_group} />
                  <div className="min-w-0 flex-1"><div className="truncate font-medium">{hospitalName(a.request.hospital, lang)}</div>
                    <div className="text-xs text-muted">{dateTime(a.sent_at, lang)} · {a.distance_band}</div></div>
                  <Badge tone={a.state === "withdrawn" ? "neutral" : a.state === "can_donate" ? "green" : "amber"}>{a.state === "withdrawn" ? t(`reqStatus.${a.request.status}`) : t(`detail.${a.state === "interested" ? "interested" : a.state === "unavailable" ? "unavailable" : "help"}`)}</Badge>
                </Link></li>))}
              </ul>
            )}
          </Card>
        )}

        <Card>
          <h2 className="mb-4 text-lg font-semibold">{tc("myContributions")}</h2>
          <ErrorBox error={err} />
          {contribs.loading ? <Loading /> : !contribs.data?.length ? <Empty>{t("dash.noContrib")}</Empty> : (
            <ul className="flex flex-col gap-3">{contribs.data.map((c) => (
              <li key={c.contribution_id} className="rounded-card-sm border border-line p-3">
                <Link to={`/requests/${c.request.id}`} className="flex items-center justify-between gap-2">
                  <span className="font-medium">{c.request.blood_group} · {hospitalName(c.request.hospital, lang)}</span>
                  <Badge tone={c.status === "confirmed" || c.status === "completed" ? "green" : c.status === "pending" ? "amber" : "neutral"}>{tc(`status.${c.status}`)}</Badge>
                </Link>
                <p className="my-2 text-sm">{t("detail.yourContribution")}: <b>{bags(c.units, lang)}</b> · {t("dash.responded")} {dateTime(c.responded_at, lang)}</p>
                <BagProgress required={c.progress.required} confirmed={c.progress.confirmed} pending={c.progress.pending} lang={lang} />
                {c.actions.includes("cancelled") && <Button variant="danger" className="mt-3" onClick={() => setCancelId(c.contribution_id)}>{t("dash.cancelCommit")}</Button>}
              </li>))}
            </ul>
          )}
        </Card>

        <Card id="requests" className="lg:col-span-2">
          <h2 className="mb-4 text-lg font-semibold">{t("dash.myRequestsTitle")}</h2>
          {mine.loading ? <Loading /> : !mine.data?.length ? <Empty>{t("dash.noRequests")}</Empty> : (
            <ul className="grid gap-3 md:grid-cols-2">{mine.data.map((r) => (
              <li key={r.id}><Link to={`/requests/${r.id}`} className="block rounded-card-sm border border-line p-4 hover:border-ink/20">
                <div className="mb-2 flex items-center justify-between gap-2"><span className="font-semibold">{bags(r.required_units, lang)} {r.blood_group} · {hospitalName(r.hospital, lang)}</span><Badge tone="dark">{t(`reqStatus.${r.status}`)}</Badge></div>
                <ul className="mb-3 text-sm">
                  <li>{num(r.progress.confirmed, lang)} {lang === "bn" ? "ব্যাগ নিশ্চিত" : "confirmed"} · {num(r.progress.pending, lang)} {lang === "bn" ? "অপেক্ষমাণ" : "pending"} · <b>{num(r.progress.remaining, lang)} {lang === "bn" ? "বাকি" : "still needed"}</b></li>
                  <li className="text-muted">{t("detail.alerted")}: {num(r.funnel.alerted, lang)} · {t("detail.viewed")}: {num(r.funnel.viewed, lang)} · {t("detail.waves")}: {num(r.funnel.waves, lang)}</li>
                </ul>
                <BagProgress required={r.progress.required} confirmed={r.progress.confirmed} pending={r.progress.pending} lang={lang} />
              </Link></li>))}
            </ul>
          )}
        </Card>
      </div>

      <Dialog open={!!cancelId} onClose={() => setCancelId(null)} title={t("dash.cancelCommit")}>
        <p className="mb-5 text-sm text-muted">{t("dash.cancelCommitConfirm")}</p>
        <div className="flex justify-end gap-2">
          <Button variant="light" onClick={() => setCancelId(null)}>{t("common.back")}</Button>
          <Button variant="danger" onClick={async () => {
            try { await api.post(`/api/contributions/${cancelId}/status`, { to: "cancelled", as_role: "donor" }); contribs.reload(); } catch (x) { setErr(x); }
            setCancelId(null);
          }}>{t("dash.cancelCommit")}</Button>
        </div>
      </Dialog>
    </Shell>
  );
}

/* ================================================================ donor profile */
export function DonorProfile() {
  const { t } = useTranslation();
  const { refresh, meta } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const { data, loading } = useApi<Profile | null>("/api/donor/profile");
  const [f, setF] = useState({ blood_group: "", lat: 0, lon: 0, area_label: "", last_donation: "", available: true, alerts_enabled: true,
    allow_critical_at_night: false, max_alerts_24h: "" as string | number, max_alerts_30d: "" as string | number, pause_days: 0 });
  const [locMsg, setLocMsg] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [removeOpen, setRemoveOpen] = useState(false);

  useEffect(() => {
    if (data) setF({ blood_group: data.blood_group, lat: data.lat, lon: data.lon, area_label: data.area_label, last_donation: data.last_donation ?? "",
      available: data.available, alerts_enabled: data.alerts_enabled, allow_critical_at_night: data.allow_critical_at_night,
      max_alerts_24h: data.max_alerts_24h ?? "", max_alerts_30d: data.max_alerts_30d ?? "", pause_days: 0 });
  }, [data]);

  function locate() {
    if (!navigator.geolocation) { setLocMsg(t("donor.locDenied")); return; }
    setLocMsg(t("donor.locating"));
    navigator.geolocation.getCurrentPosition((p) => { setF((x) => ({ ...x, lat: p.coords.latitude, lon: p.coords.longitude })); setLocMsg(""); },
      () => setLocMsg(t("donor.locDenied")), { enableHighAccuracy: false, timeout: 10000 });
  }
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null); setSaved(false);
    try {
      await api.put("/api/donor/profile", { ...f, last_donation: f.last_donation || null,
        max_alerts_24h: f.max_alerts_24h === "" ? null : Number(f.max_alerts_24h), max_alerts_30d: f.max_alerts_30d === "" ? null : Number(f.max_alerts_30d),
        pause_days: f.pause_days });
      await refresh(); setSaved(true);
      if (sp.get("welcome")) nav("/dashboard");
    } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  if (loading) return <Shell className="py-10"><Loading /></Shell>;
  const hasLoc = f.lat !== 0 && f.lon !== 0;
  return (
    <Shell className="max-w-2xl py-10">
      <PageHeader title={t("donor.title")} lead={t("donor.lead")} />
      <form onSubmit={save} className="flex flex-col gap-6">
        <Card className="flex flex-col gap-5">
          <BloodGroupPicker value={f.blood_group} onChange={(g) => setF({ ...f, blood_group: g })} label={t("donor.group")} />
          <Field label={t("donor.lastDonation")} hint={t("donor.never")}>{(id) => <Input id={id} type="date" max={new Date().toISOString().slice(0, 10)} value={f.last_donation} onChange={(e) => setF({ ...f, last_donation: e.target.value })} />}</Field>
        </Card>
        <Card className="flex flex-col gap-4">
          <h2 className="font-semibold">{t("donor.location")} <span className="text-brand-600">*</span></h2>
          <div className="flex flex-wrap items-center gap-3"><Button type="button" variant="outline" onClick={locate}>📍 {t("donor.useMyLocation")}</Button><span className="text-sm text-muted" aria-live="polite">{locMsg || t("donor.tapMap")}</span></div>
          <Suspense fallback={<div className="h-64 animate-pulse rounded-card-sm bg-surface" />}>
            <MapView className="h-64" center={hasLoc ? [f.lat, f.lon] : undefined} zoom={13} picked={hasLoc ? [f.lat, f.lon] : null} onPick={(lat, lon) => setF((x) => ({ ...x, lat, lon }))} />
          </Suspense>
          <Field label={t("donor.areaLabel")}>{(id) => <Input id={id} value={f.area_label} maxLength={120} onChange={(e) => setF({ ...f, area_label: e.target.value })} />}</Field>
        </Card>
        <Card className="flex flex-col gap-2">
          <h2 className="mb-2 font-semibold">{t("donor.alertsTitle")}</h2>
          <Toggle checked={f.available} onChange={(v) => setF({ ...f, available: v })} label={t("donor.available")} />
          <Toggle checked={f.alerts_enabled} onChange={(v) => setF({ ...f, alerts_enabled: v })} label={t("donor.alertsEnabled")} />
          <Toggle checked={f.allow_critical_at_night} onChange={(v) => setF({ ...f, allow_critical_at_night: v })} label={t("donor.night")} />
          <div className="mt-2 grid gap-4 sm:grid-cols-3">
            <Field label={t("donor.max24")}>{(id) => <Select id={id} value={f.max_alerts_24h} onChange={(e) => setF({ ...f, max_alerts_24h: e.target.value })}><option value="">{t("donor.systemDefault")}</option>{[1, 2].map((n) => <option key={n}>{n}</option>)}</Select>}</Field>
            <Field label={t("donor.max30")}>{(id) => <Select id={id} value={f.max_alerts_30d} onChange={(e) => setF({ ...f, max_alerts_30d: e.target.value })}><option value="">{t("donor.systemDefault")}</option>{[2, 4, 6].map((n) => <option key={n}>{n}</option>)}</Select>}</Field>
            <Field label={t("donor.pauseDays")}>{(id) => <Select id={id} value={f.pause_days} onChange={(e) => setF({ ...f, pause_days: Number(e.target.value) })}><option value={0}>{t("donor.noPause")}</option>{[3, 7, 30].map((n) => <option key={n} value={n}>{t("donor.days", { count: n })}</option>)}</Select>}</Field>
          </div>
        </Card>
        <PushCard vapid={meta?.vapid_public_key ?? null} />
        <ErrorBox error={err} />
        {saved && <Notice tone="ok">{t("common.saved")}</Notice>}
        <div className="flex flex-wrap justify-between gap-3">
          <Button type="submit" loading={busy} disabled={!f.blood_group || !hasLoc}>{t("donor.save")}</Button>
          {data && <Button type="button" variant="danger" onClick={() => setRemoveOpen(true)}>{t("donor.remove")}</Button>}
        </div>
      </form>
      <Dialog open={removeOpen} onClose={() => setRemoveOpen(false)} title={t("donor.remove")}>
        <p className="mb-5 text-sm text-muted">{t("donor.removeConfirm")}</p>
        <div className="flex justify-end gap-2"><Button variant="light" onClick={() => setRemoveOpen(false)}>{t("common.back")}</Button>
          <Button variant="danger" onClick={async () => { await api.del("/api/donor/profile"); await refresh(); nav("/dashboard"); }}>{t("donor.remove")}</Button></div>
      </Dialog>
    </Shell>
  );
}

function urlB64ToUint8(b64: string) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}

function PushCard({ vapid }: { vapid: string | null }) {
  const { t } = useTranslation();
  const [state, setState] = useState<"idle" | "on" | "unsupported" | "denied" | "nokey">("idle");
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) setState("unsupported");
    else if (!vapid) setState("nokey");
    else if (Notification.permission === "denied") setState("denied");
    else navigator.serviceWorker.getRegistration().then((r) => r?.pushManager.getSubscription()).then((s) => s && setState("on")).catch(() => {});
  }, [vapid]);
  async function enable() {
    try {
      const reg = await navigator.serviceWorker.register("/sw.js");
      const perm = await Notification.requestPermission();
      if (perm !== "granted") { setState("denied"); return; }
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlB64ToUint8(vapid!) });
      const j = sub.toJSON();
      await api.post("/api/push/subscribe", { endpoint: j.endpoint, p256dh: j.keys?.p256dh, auth: j.keys?.auth });
      setState("on");
    } catch (x) { setErr(x); }
  }
  const msg = { unsupported: "donor.pushUnsupported", denied: "donor.pushDenied", nokey: "donor.pushNotConfigured", on: "donor.pushOn", idle: "donor.pushText" }[state];
  return (
    <Card>
      <h2 className="mb-1 font-semibold">{t("donor.pushTitle")}</h2>
      <p className="mb-3 text-sm text-muted">{t(msg)}</p>
      {err ? <p className="mb-2 text-sm text-bad">{errorText(t, err)}</p> : null}
      {state === "idle" && <Button type="button" variant="outline" onClick={enable}>🔔 {t("donor.pushEnable")}</Button>}
    </Card>
  );
}

/* ================================================================ notifications & settings */
interface NotifRow { id: string; kind: string; request_id: string | null; title: string; body: string; created_at: string; read: boolean; channels: Record<string, string> }

export function Notifications() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { data, loading, error, reload } = useApi<{ unread: number; items: NotifRow[] }>("/api/notifications");
  return (
    <Shell className="max-w-2xl py-10">
      <PageHeader title={t("notif.title")}>
        {!!data?.unread && <Button variant="outline" onClick={async () => { await api.post("/api/notifications/read-all"); reload(); }}>{t("notif.markAll")}</Button>}
      </PageHeader>
      <ErrorBox error={error} onRetry={reload} />
      {loading ? <Loading /> : !data?.items.length ? <Empty>{t("notif.empty")}</Empty> : (
        <ul className="flex flex-col gap-2">{data.items.map((n) => {
          const body = <div className={`rounded-card-sm border p-4 ${n.read ? "border-line bg-white" : "border-brand-600/30 bg-brand-50"}`}>
            <div className="flex justify-between gap-3"><span className="font-medium">{n.title}</span><span className="shrink-0 text-xs text-muted">{dateTime(n.created_at, lang)}</span></div>
            <p className="mt-1 text-sm">{n.body}</p>
          </div>;
          return <li key={n.id}>{n.request_id ? <Link to={`/requests/${n.request_id}`}>{body}</Link> : body}</li>;
        })}</ul>
      )}
    </Shell>
  );
}

export function Settings() {
  const { t } = useTranslation();
  const { me, refresh, logout } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ full_name: me?.full_name ?? "", phone: me?.phone ?? "" });
  const [saved, setSaved] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  return (
    <Shell className="max-w-xl py-10">
      <PageHeader title={t("settings.title")} />
      <Card className="mb-6">
        <h2 className="mb-1 font-semibold">{t("settings.language")}</h2>
        <p className="mb-3 text-sm text-muted">{t("settings.languageHint")}</p>
        <LangSwitch />
      </Card>
      <Card id="account">
        <h2 className="mb-4 font-semibold">{t("settings.account")}</h2>
        <form className="flex flex-col gap-4" onSubmit={async (e) => { e.preventDefault(); setSaved(false); setErr(null); try { await api.patch("/api/auth/me", f); await refresh(); setSaved(true); } catch (x) { setErr(x); } }}>
          <Field label={t("auth.name")}>{(id) => <Input id={id} value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />}</Field>
          <Field label={t("auth.phone")}>{(id) => <Input id={id} type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />}</Field>
          <Field label={t("auth.email")}>{(id) => <Input id={id} value={me?.email ?? ""} disabled />}</Field>
          <ErrorBox error={err} />
          {saved && <Notice tone="ok">{t("settings.saved")}</Notice>}
          <div className="flex flex-wrap items-center justify-between gap-2"><Button type="submit">{t("common.save")}</Button>
            <Button type="button" variant="ghost" onClick={async () => { await logout(); nav("/"); }}>{t("nav.logout")}</Button>
            <Button type="button" variant="ghost" onClick={async () => { await api.post("/api/auth/logout-all"); await refresh(); nav("/login"); }}>{t("nav.logoutAll")}</Button></div>
        </form>
      </Card>
      <Card id="privacy" className="mt-6">
        <h2 className="mb-3 font-semibold">{t("optionsMenu.privacyLocation")}</h2>
        <p className="mb-2 text-sm text-muted">{t("settings.phonePrivacy")}</p>
        <p className="mb-4 text-sm text-muted">{t(me?.is_donor ? "settings.locationDonor" : "settings.locationNone")}</p>
        <div className="flex flex-wrap gap-2">
          <LinkButton to="/profile#edit" variant="outline">{t("settings.editLocation")}</LinkButton>
          <LinkButton to="/privacy" variant="ghost">{t("privacy.title")}</LinkButton>
        </div>
      </Card>
    </Shell>
  );
}

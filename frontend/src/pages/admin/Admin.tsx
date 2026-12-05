import { AdminStaffRequests, PickStaffHospital } from "../Staff";
import { useEffect, useState, type FormEvent } from "react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useApi } from "../../lib/useApi";
import { bags, dateTime, hospitalName, num } from "../../lib/format";
import type { Funnel, HospitalT, Lang, Progress, RequestT } from "../../lib/types";
import { BagProgress, Badge, Button, Card, cx, Empty, ErrorBox, Field, Input, Loading, Notice, PageHeader, Select, Shell } from "../../components/ui";

export function AdminLayout() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const tabs: [string, string][] = [["/admin", "admin.overview"], ["/admin/requests", "admin.requests"]];
  if (me?.role === "admin") tabs.push(["/admin/users", "admin.users"], ["/admin/hospitals", "features:admin.directory"], ["/admin/places", "places:adm.tab"], ["/admin/donations", "features:admin.donations"],
    ["/admin/rules", "features:admin.rules"], ["/admin/plans", "features:admin.plans"], ["/admin/policy", "admin.policy"], ["/admin/audit", "admin.audit"]);
  else tabs.push(["/admin/rules", "features:admin.rules"], ["/admin/plans", "features:admin.plans"], ["/admin/policy", "admin.policy"]);
  return (
    <Shell className="py-8">
      <PageHeader title={t("admin.title")} />
      <nav aria-label={t("admin.title")} className="-mx-4 mb-6 overflow-x-auto px-4">
        <ul className="flex gap-2">{tabs.map(([to, k]) => (
          <li key={to}><NavLink end to={to} className={({ isActive }) => cx("inline-flex min-h-[40px] items-center whitespace-nowrap rounded-full px-4 text-sm font-medium", isActive ? "bg-ink text-white" : "bg-surface")}>{t(k)}</NavLink></li>))}
        </ul>
      </nav>
      <Outlet />
    </Shell>
  );
}

interface Overview { users: number; donors: number; hospitals: number; needs_review: number; alerts_30d: number; bags_confirmed_30d: number; notifications_undelivered: number; requests_by_status: Record<string, number> }

export function AdminOverview() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { data, loading, error, reload } = useApi<Overview>("/api/admin/overview");
  if (loading) return <Loading />;
  if (!data) return <ErrorBox error={error} onRetry={reload} />;
  const k: [string, number][] = [["kUsers", data.users], ["kDonors", data.donors], ["kHospitals", data.hospitals], ["kReview", data.needs_review], ["kAlerts", data.alerts_30d], ["kBags", data.bags_confirmed_30d], ["kUndelivered", data.notifications_undelivered]];
  return (
    <div className="flex flex-col gap-6">
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">{k.map(([key, v]) => <Card key={key} as="div"><dd className="text-3xl font-semibold">{num(v, lang)}</dd><dt className="text-sm text-muted">{t(`admin.${key}`)}</dt></Card>)}</dl>
      <Card><h2 className="mb-3 font-semibold">{t("admin.requests")}</h2>
        <ul className="flex flex-wrap gap-2">{Object.entries(data.requests_by_status).map(([s, n]) => <li key={s}><Badge>{t(`reqStatus.${s}`)}: {num(n, lang)}</Badge></li>)}</ul></Card>
    </div>
  );
}

interface AdminReq extends RequestT { risk_level: string; risk_reasons: string[]; duplicate_of: string[]; review_state: string; qdpa_reason: string; waves_sent: number; requester: string; phone: string }

export function AdminRequests() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { me } = useAuth();
  const [review, setReview] = useState("needs_review");
  const { data, loading, error, reload } = useApi<AdminReq[]>(`/api/admin/requests?review=${review}`);
  const [err, setErr] = useState<unknown>(null);
  async function act(id: string, action: string) {
    setErr(null);
    try { await api.post(`/api/admin/requests/${id}/review`, { action }); reload(); } catch (e) { setErr(e); }
  }
  return (
    <div>
      <div className="mb-4 flex gap-2">{[["needs_review", "admin.needsReview"], ["", "admin.allRequests"]].map(([v, k]) =>
        <button key={v} onClick={() => setReview(v)} aria-pressed={review === v} className={cx("min-h-[40px] rounded-full px-4 text-sm", review === v ? "bg-brand-600 text-white" : "bg-surface")}>{t(k)}</button>)}</div>
      <ErrorBox error={error || err} onRetry={reload} />
      {loading ? <Loading /> : !data?.length ? <Empty>{t("common.empty")}</Empty> : (
        <ul className="flex flex-col gap-3">{data.map((r) => (
          <li key={r.id}><Card>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <Link to={`/requests/${r.id}`} className="font-semibold underline">{bags(r.required_units, lang)} {r.blood_group} · {hospitalName(r.hospital, lang)}</Link>
                <p className="text-sm text-muted">{r.requester} · {r.phone} · {dateTime(r.created_at, lang)}</p>
              </div>
              <div className="flex flex-wrap gap-2"><Badge tone={r.risk_level === "high" ? "red" : r.risk_level === "medium" ? "amber" : "neutral"}>{t("admin.risk")}: {r.risk_level}</Badge><Badge tone="dark">{t(`reqStatus.${r.status}`)}</Badge></div>
            </div>
            {r.risk_reasons.length > 0 && <p className="mt-2 text-sm">{t("admin.reasons")}: {r.risk_reasons.map((x) => t(`reasons:${x}`, { defaultValue: x })).join(" · ")}</p>}
            {r.duplicate_of.length > 0 && <p className="mt-1 text-sm">↳ {r.duplicate_of.map((d) => <Link key={d} className="mr-2 underline" to={`/requests/${d}`}>{d.slice(0, 8)}</Link>)}</p>}
            <p className="mt-1 text-xs text-muted">QDPA: {r.qdpa_reason ? t(`reasons:${r.qdpa_reason}`, { defaultValue: r.qdpa_reason }) : "—"} · {t("detail.waves")}: {num(r.waves_sent, lang)}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {r.review_state === "needs_review" && <><Button variant="outline" onClick={() => act(r.id, "clear")}>{t("admin.clear")}</Button><Button variant="outline" onClick={() => act(r.id, "verify")}>{t("admin.verify")}</Button></>}
              <Link to={`/admin/requests/${r.id}`} className="inline-flex min-h-[44px] items-center rounded-full bg-surface px-4 text-sm font-medium">{t("admin.fulfilment")}</Link>
              {me?.role === "admin" && !["cancelled", "expired", "completed"].includes(r.status) && <Button variant="danger" onClick={() => act(r.id, "cancel")}>{t("admin.cancelReq")}</Button>}
            </div>
          </Card></li>))}
        </ul>
      )}
    </div>
  );
}

interface Fulfil { request: RequestT; request_status: string; progress: Progress; funnel: Funnel; counter_drift: boolean; donors: number; cancelled_units: number;
  contributions: { id: string; donor: string; phone: string; units: number; status: string; reason: string | null; created_at: string }[];
  history: { action: string; actor_role: string; from: string | null; to: string | null; units_before: number | null; units_after: number | null; note: string | null; at: string }[] }

export function AdminFulfilment() {
  const { id = "" } = useParams();
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { me } = useAuth();
  const { data, loading, error, reload } = useApi<Fulfil>(`/api/admin/requests/${id}/fulfilment`);
  if (loading) return <Loading />;
  if (!data) return <ErrorBox error={error} onRetry={reload} />;
  const p = data.progress;
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <h2 className="mb-1 text-lg font-semibold">{bags(p.required, lang)} {data.request.blood_group} · {hospitalName(data.request.hospital, lang)}</h2>
        <p className="mb-4 text-sm text-muted">{t(`reqStatus.${data.request_status}`)} · {t(`contribution:fulfillment.${p.status}`)} · {num(data.donors, lang)} donors · {num(data.cancelled_units, lang)} cancelled/expired bags</p>
        <BagProgress required={p.required} confirmed={p.confirmed} pending={p.pending} lang={lang} />
        {data.counter_drift && <div className="mt-4 flex flex-wrap items-center gap-3"><Notice tone="warn">{t("admin.drift")}</Notice>
          {me?.role === "admin" && <Button onClick={async () => { await api.post(`/api/admin/requests/${id}/recalculate`); reload(); }}>{t("admin.recalc")}</Button>}</div>}
      </Card>
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem] text-left text-sm">
            <thead><tr className="border-b border-line text-muted"><th className="py-2">Donor</th><th>Phone</th><th>Bags</th><th>Status</th><th>Reason</th><th>Time</th></tr></thead>
            <tbody>{data.contributions.map((c) => <tr key={c.id} className="border-b border-line last:border-0"><td className="py-2">{c.donor}</td><td>{c.phone}</td><td>{num(c.units, lang)}</td><td>{t(`contribution:status.${c.status}`)}</td><td>{c.reason ?? ""}</td><td>{dateTime(c.created_at, lang)}</td></tr>)}</tbody>
          </table>
        </div>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">{t("admin.history")}</h2>
        <ol className="flex flex-col gap-1 text-sm">{data.history.map((h, i) => <li key={i} className="flex flex-wrap gap-2"><span className="text-muted">{dateTime(h.at, lang)}</span><b>{h.action}</b><span>{h.actor_role}</span>{h.from && <span>{h.from} → {h.to}</span>}{h.units_after != null && <span>({h.units_before ?? "–"}→{h.units_after})</span>}{h.note && <span className="text-muted">{h.note}</span>}</li>)}</ol>
      </Card>
    </div>
  );
}

interface UserRow { id: string; full_name: string; email: string; phone: string; role: string; hospital_id: string | null; hospital_name: string | null; is_active: boolean; is_demo: boolean; is_donor: boolean }

export function AdminUsers() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const { data, loading, error, reload } = useApi<UserRow[]>(`/api/admin/users?q=${encodeURIComponent(q)}`);
  const [err, setErr] = useState<unknown>(null);
  const [picking, setPicking] = useState<UserRow | null>(null);
  async function patch(id: string, body: Record<string, unknown>) {
    setErr(null);
    try { await api.patch(`/api/admin/users/${id}`, body); reload(); } catch (e) { setErr(e); }
  }
  return (
    <div>
      <AdminStaffRequests onDecided={reload} />
      {picking && <PickStaffHospital key={picking.id} open name={picking.full_name} onClose={() => setPicking(null)}
        onPick={async (hid) => { const u = picking; setPicking(null); await patch(u.id, { role: "hospital_staff", hospital_id: hid }); }} />}
      <div className="mb-4 max-w-sm"><Field label={t("common.search")}>{(id) => <Input id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} />}</Field></div>
      <ErrorBox error={error || err} onRetry={reload} />
      {loading ? <Loading /> : (
        <ul className="flex flex-col gap-2">{data?.map((u) => (
          <li key={u.id} className="flex flex-col gap-3 rounded-card-sm border border-line p-3 lg:flex-row lg:items-center lg:justify-between">
            <div><div className="font-medium">{u.full_name} {u.is_demo && <Badge>demo</Badge>} {u.is_donor && <Badge tone="red">donor</Badge>}</div><div className="text-sm text-muted">{u.email} · {u.phone}</div></div>
            <div className="flex flex-wrap items-center gap-2">
              <Link to={`/admin/users/${u.id}`} aria-label={t("places:admProfile.open", { name: u.full_name })} className="inline-flex min-h-[44px] items-center rounded-full border border-line px-5 text-sm font-medium hover:bg-surface">{t("places:admProfile.link")}</Link>
              <Select aria-label={t("admin.role")} className="w-40 py-2" value={u.role} onChange={(e) => (e.target.value === "hospital_staff" && !u.hospital_id ? setPicking(u) : patch(u.id, { role: e.target.value }))}>
                {["member", "volunteer", "hospital_staff", "admin"].map((r) => <option key={r}>{r}</option>)}
              </Select>
              {u.role === "hospital_staff" && <span className="text-sm">{u.hospital_name ? t("places:staff.admin.staffAt", { hospital: u.hospital_name }) : null}</span>}
              {u.role === "hospital_staff" && <Button variant="outline" onClick={() => setPicking(u)}>{t("places:staff.admin.changeHospital")}</Button>}
              <Button variant={u.is_active ? "danger" : "outline"} onClick={() => patch(u.id, { is_active: !u.is_active })}>{u.is_active ? t("admin.deactivate") : t("admin.activate")}</Button>
            </div>
          </li>))}
        </ul>
      )}
    </div>
  );
}

export function AdminHospitals() {
  const { t } = useTranslation();
  const { data, reload } = useApi<HospitalT[]>("/api/hospitals?limit=200");
  const blank = { name_en: "", name_bn: "", area: "", district: "", lat: "", lon: "", aliases: "", verified: true, has_blood_bank: false };
  const [f, setF] = useState(blank);
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  async function add(e: FormEvent) {
    e.preventDefault(); setErr(null); setOk(false);
    try {
      await api.post("/api/admin/hospitals", { ...f, lat: Number(f.lat), lon: Number(f.lon), aliases: f.aliases.split(",").map((s) => s.trim()).filter(Boolean) });
      setF(blank); setOk(true); reload();
    } catch (x) { setErr(x); }
  }
  async function toggleVerify(h: HospitalT) {
    await api.patch(`/api/admin/hospitals/${h.id}`, { ...h, aliases: [], verified: !h.verified, address: h.address ?? "", phone: h.phone ?? "" }).catch(setErr);
    reload();
  }
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <h2 className="mb-4 font-semibold">{t("admin.addHospital")}</h2>
        <form onSubmit={add} className="grid gap-3 sm:grid-cols-2">
          {(["name_en", "name_bn", "area", "district", "lat", "lon"] as const).map((k) => (
            <Field key={k} label={t(`admin.${k === "name_en" ? "nameEn" : k === "name_bn" ? "nameBn" : k}`)} required={["name_en", "lat", "lon"].includes(k)}>{(id) =>
              <Input id={id} value={f[k]} inputMode={k === "lat" || k === "lon" ? "decimal" : undefined} onChange={(e) => setF({ ...f, [k]: e.target.value })} />}</Field>))}
          <div className="sm:col-span-2"><Field label={t("admin.aliases")}>{(id) => <Input id={id} value={f.aliases} onChange={(e) => setF({ ...f, aliases: e.target.value })} />}</Field></div>
          <div className="sm:col-span-2"><ErrorBox error={err} />{ok && <Notice tone="ok">{t("common.saved")}</Notice>}</div>
          <Button type="submit" className="sm:col-span-2 sm:justify-self-start">{t("admin.addHospital")}</Button>
        </form>
      </Card>
      <Card>
        <ul className="flex max-h-[32rem] flex-col gap-2 overflow-y-auto">{data?.map((h) => (
          <li key={h.id} className="flex items-center justify-between gap-2 border-b border-line pb-2 text-sm">
            <span><span className="font-medium">{h.name_en}</span><br /><span className="text-muted">{h.area} · {h.lat.toFixed(4)}, {h.lon.toFixed(4)} · {h.source}</span></span>
            <Button variant={h.verified ? "light" : "outline"} onClick={() => toggleVerify(h)}>{h.verified ? "✓ " + t("common.verified") : t("admin.verify")}</Button>
          </li>))}
        </ul>
      </Card>
    </div>
  );
}

export function AdminPolicy() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const { data, loading, error, reload } = useApi<{ values: Record<string, number>; defaults: Record<string, number>; limits: Record<string, [number, number]> }>("/api/admin/policy");
  const [vals, setVals] = useState<Record<string, string>>({});
  const [err, setErr] = useState<unknown>(null);
  const [ok, setOk] = useState(false);
  useEffect(() => { if (data) setVals(Object.fromEntries(Object.entries(data.values).map(([k, v]) => [k, String(v)]))); }, [data]);
  if (loading) return <Loading />;
  if (!data) return <ErrorBox error={error} onRetry={reload} />;
  async function save(e: FormEvent) {
    e.preventDefault(); setErr(null); setOk(false);
    const changes = Object.fromEntries(Object.entries(vals).filter(([k, v]) => Number(v) !== data!.values[k]).map(([k, v]) => [k, Number(v)]));
    try { await api.patch("/api/admin/policy", changes); setOk(true); reload(); } catch (x) { setErr(x); }
  }
  return (
    <Card>
      <p className="mb-4 text-sm text-muted">{t("admin.policyLead")}</p>
      <form onSubmit={save}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Object.keys(data.values).map((k) => (
            <Field key={k} label={k.replace(/_/g, " ")} hint={`${t("admin.default")}: ${data.defaults[k]} · [${data.limits[k]?.join(" – ")}]`}>{(id) =>
              <Input id={id} type="number" step="any" min={data.limits[k]?.[0]} max={data.limits[k]?.[1]} disabled={me?.role !== "admin"}
                value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />}</Field>))}
        </div>
        <div className="mt-6 flex flex-col gap-3"><ErrorBox error={err} />{ok && <Notice tone="ok">{t("common.saved")}</Notice>}
          {me?.role === "admin" && <Button type="submit" className="self-start">{t("admin.savePolicy")}</Button>}</div>
      </form>
    </Card>
  );
}

export function AdminAudit() {
  const { i18n } = useTranslation();
  const { data, loading } = useApi<{ actor_id: string; action: string; target: string; detail: unknown; at: string }[]>("/api/admin/audit");
  if (loading) return <Loading />;
  return (
    <Card><ol className="flex flex-col gap-2 text-sm">{data?.map((a, i) => (
      <li key={i} className="flex flex-wrap gap-2 border-b border-line pb-2"><span className="text-muted">{dateTime(a.at, i18n.language as Lang)}</span><b>{a.action}</b><span>{a.target}</span><code className="text-xs text-muted">{JSON.stringify(a.detail)}</code></li>))}
    </ol></Card>
  );
}

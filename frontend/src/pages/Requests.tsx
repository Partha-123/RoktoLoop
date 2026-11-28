import { lazy, Suspense, useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { bags, dateTime, dhakaInputToIso, dhakaLocalInput, hospitalName, num, timeLeft } from "../lib/format";
import { BLOOD_GROUPS, type Funnel, type HospitalT, type Lang, type Progress, type RequestT } from "../lib/types";
import ContributionPanel, { type Viewer } from "../components/ContributionPanel";
import HospitalPicker from "../components/HospitalPicker";
import RequestCard, { UrgencyBadge } from "../components/RequestCard";
import {
  BagProgress, Badge, BloodGroupPicker, Button, Card, cx, Dialog, Empty, ErrorBox, Field, GroupBadge, Input, Loading,
  Notice, PageHeader, Select, Shell, Textarea,
} from "../components/ui";

const MapView = lazy(() => import("../components/MapView"));

/* ================================================================ list */
export function RequestsList() {
  const { t } = useTranslation();
  const [group, setGroup] = useState("");
  const { data, loading, error, reload } = useApi<RequestT[]>(`/api/requests?blood_group=${encodeURIComponent(group)}`);
  return (
    <Shell className="py-10">
      <PageHeader title={t("requests.title")} lead={t("requests.lead")}>
        <div className="w-full sm:w-48">
          <Field label={t("requests.filterGroup")}>{(id) => (
            <Select id={id} value={group} onChange={(e) => setGroup(e.target.value)}>
              <option value="">{t("requests.all")}</option>{BLOOD_GROUPS.map((g) => <option key={g}>{g}</option>)}
            </Select>)}</Field>
        </div>
      </PageHeader>
      <ErrorBox error={error} onRetry={reload} />
      {loading ? <Loading /> : data && data.length === 0 ? <Empty>{t("requests.empty")}</Empty> : (
        <ul className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">{data?.map((r) => <RequestCard key={r.id} r={r} />)}</ul>
      )}
    </Shell>
  );
}

/* ================================================================ create */
interface Extracted {
  language: string; missing: string[]; uncertain: string[]; errors: string[];
  fields: Record<string, { value: unknown; confidence: number }>;
  hospital_candidates: { id: string; name_en: string; name_bn: string }[];
}

export function CreateRequest() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { me, loading: authLoading, meta } = useAuth();
  const nav = useNavigate();
  const [sp] = useSearchParams();
  const [mode, setMode] = useState<"text" | "form">("text");
  const [text, setText] = useState("");
  const [ex, setEx] = useState<Extracted | null>(null);
  const [reading, setReading] = useState(false);
  const [f, setF] = useState({
    blood_group: "", units: 1, hospital_id: sp.get("hospital") ?? "", urgency: "urgent", product_type: "whole_blood",
    deadline: dhakaLocalInput(new Date(Date.now() + 6 * 3600e3)), contact_phone: me?.phone ?? "", note: "",
  });
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [dup, setDup] = useState<string[] | null>(null);

  useEffect(() => { if (me?.phone && !f.contact_phone) setF((x) => ({ ...x, contact_phone: me.phone })); }, [me]); // eslint-disable-line react-hooks/exhaustive-deps

  async function read() {
    setReading(true); setErr(null);
    try {
      const r = await api.post<Extracted>("/api/requests/extract", { text });
      setEx(r);
      const v = (k: string) => r.fields[k]?.value;
      setF((x) => ({
        ...x,
        blood_group: typeof v("blood_group") === "string" ? (v("blood_group") as string) : x.blood_group,
        units: typeof v("units") === "number" && (v("units") as number) <= 10 ? (v("units") as number) : x.units,
        hospital_id: (v("hospital") as string) ?? x.hospital_id,
        deadline: v("deadline") ? dhakaLocalInput(new Date(v("deadline") as string)) : x.deadline,
        urgency: (v("urgency") as string) ?? x.urgency,
        contact_phone: (v("contact_phone") as string) ?? x.contact_phone,
      }));
      setMode("form");
    } catch (e) { setErr(e); } finally { setReading(false); }
  }

  function validate() {
    const e: Record<string, string> = {};
    if (!f.blood_group) e.blood_group = t("errors.INVALID_BLOOD_GROUP");
    if (!(f.units >= 1 && f.units <= 10)) e.units = t("errors.INVALID_UNITS");
    if (!f.hospital_id) e.hospital_id = t("errors.UNKNOWN_HOSPITAL");
    if (!/^(\+?88)?01[3-9]\d{8}$/.test(f.contact_phone.replace(/[\s-]/g, "").replace(/[০-৯]/g, (d) => String("০১২৩৪৫৬৭৮৯".indexOf(d))))) e.contact_phone = t("errors.INVALID_PHONE");
    if (new Date(dhakaInputToIso(f.deadline)).getTime() < Date.now() + 30 * 60e3) e.deadline = t("errors.DEADLINE_TOO_SOON");
    setErrs(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev: FormEvent, confirmNotDuplicate = false) {
    ev.preventDefault();
    if (!validate()) return;
    setBusy(true); setErr(null);
    try {
      const r = await api.post<RequestT>("/api/requests", {
        ...f, deadline: dhakaInputToIso(f.deadline), source_text: text, language: ex?.language ?? "", confirm_not_duplicate: confirmNotDuplicate,
      });
      nav(`/requests/${r.id}?new=1`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "REQUEST_DUPLICATE") setDup((e.data.existing as string[]) ?? []);
      else setErr(e);
    } finally { setBusy(false); }
  }

  if (!authLoading && !me) {
    return (
      <Shell className="max-w-xl py-10">
        <PageHeader title={t("create.title")} lead={t("create.lead")} />
        <Card><p className="mb-4">{t("create.loginFirst")}</p>
          <div className="flex gap-2"><Link className="font-medium text-brand-700 underline" to="/login?next=/requests/new">{t("nav.login")}</Link>
            <Link className="font-medium underline" to="/register?next=/requests/new">{t("auth.register")}</Link></div></Card>
      </Shell>
    );
  }
  const fieldNames = (list: string[]) => list.map((k) => t(`create.field_${k}`, { defaultValue: k })).join(", ");

  return (
    <Shell className="max-w-2xl py-10">
      <PageHeader title={t("create.title")} lead={t("create.lead")} />
      <div role="tablist" className="mb-6 inline-flex rounded-full bg-surface p-1">
        {(["text", "form"] as const).map((m) => (
          <button key={m} role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
            className={cx("min-h-[40px] rounded-full px-4 text-sm font-medium", mode === m ? "bg-white shadow-sm" : "text-ink/60")}>
            {t(m === "text" ? "create.modeText" : "create.modeForm")}
          </button>
        ))}
      </div>

      {mode === "text" && (
        <Card>
          <Field label={t("create.textLabel")} hint={t("create.textHint")}>{(id) =>
            <Textarea id={id} rows={4} value={text} onChange={(e) => setText(e.target.value)} lang={lang} />}</Field>
          <ErrorBox error={err} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Button onClick={read} loading={reading} disabled={text.trim().length < 3}>{t("create.understand")}</Button>
            <Button variant="ghost" onClick={() => setMode("form")}>{t("create.modeForm")}</Button>
          </div>
        </Card>
      )}

      {mode === "form" && (
        <form onSubmit={(e) => submit(e)} noValidate className="flex flex-col gap-5">
          {ex && (
            <Notice tone={ex.missing.length ? "warn" : "info"}>
              <p>{t("create.understood")}</p>
              {ex.missing.length > 0 && <p className="mt-1 font-medium">{t("create.missing", { fields: fieldNames(ex.missing) })}</p>}
              {ex.uncertain.length > 0 && <p className="mt-1">{t("create.uncertain", { fields: fieldNames(ex.uncertain) })}</p>}
            </Notice>
          )}
          <Card className="flex flex-col gap-5">
            <div>
              <BloodGroupPicker value={f.blood_group} onChange={(g) => setF({ ...f, blood_group: g })} label={t("bloodGroup")} />
              {errs.blood_group && <p className="mt-1 text-xs font-medium text-bad">{errs.blood_group}</p>}
            </div>
            {(meta?.products?.length ?? 0) > 1 && (
              <fieldset>
                <legend className="mb-2 text-sm font-medium">{t("features:products.label")}</legend>
                <div className="flex flex-wrap gap-2" role="radiogroup">{meta!.products!.map((p) => (
                  <button key={p.code} type="button" role="radio" aria-checked={f.product_type === p.code} onClick={() => setF({ ...f, product_type: p.code })}
                    className={cx("min-h-[44px] rounded-full px-4 text-sm font-medium", f.product_type === p.code ? "bg-ink text-white" : "bg-surface")}>
                    {lang === "bn" ? p.name_bn : p.name_en}</button>))}
                </div>
                {f.product_type === "platelets" && <p className="mt-2 text-xs text-muted">{t("features:products.hintPlatelets")}</p>}
              </fieldset>)}
            <Field label={t("create.units")} required error={errs.units}>{(id) => (
              <div className="flex items-center gap-3">
                <Button type="button" variant="light" aria-label="−" onClick={() => setF({ ...f, units: Math.max(1, f.units - 1) })}>−</Button>
                <Input id={id} type="number" inputMode="numeric" min={1} max={10} value={f.units} className="w-24 text-center text-lg font-semibold"
                  onChange={(e) => setF({ ...f, units: Number(e.target.value) })} aria-invalid={!!errs.units} />
                <Button type="button" variant="light" aria-label="+" onClick={() => setF({ ...f, units: Math.min(10, f.units + 1) })}>+</Button>
              </div>)}</Field>
            <Field label={t("create.hospital")} required error={errs.hospital_id}>{(id) =>
              <HospitalPicker id={id} value={f.hospital_id} invalid={!!errs.hospital_id} onChange={(h: HospitalT | null) => setF({ ...f, hospital_id: h?.id ?? "" })} />}</Field>
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label={t("create.deadline")} required error={errs.deadline}>{(id) =>
                <Input id={id} type="datetime-local" value={f.deadline} onChange={(e) => setF({ ...f, deadline: e.target.value })} aria-invalid={!!errs.deadline} />}</Field>
              <Field label={t("urgency.label")} required>{(id) => (
                <Select id={id} value={f.urgency} onChange={(e) => setF({ ...f, urgency: e.target.value })}>
                  {["normal", "urgent", "critical"].map((u) => <option key={u} value={u}>{t(`urgency.${u}`)}</option>)}
                </Select>)}</Field>
            </div>
            <Field label={t("create.phone")} hint={t("create.phoneHint")} required error={errs.contact_phone}>{(id) =>
              <Input id={id} type="tel" inputMode="tel" autoComplete="tel" value={f.contact_phone} onChange={(e) => setF({ ...f, contact_phone: e.target.value })} aria-invalid={!!errs.contact_phone} placeholder="01XXXXXXXXX" />}</Field>
            <Field label={`${t("create.note")} (${t("common.optional")})`} hint={t("create.noteHint")}>{(id) =>
              <Textarea id={id} rows={2} maxLength={300} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />}</Field>
          </Card>
          <ErrorBox error={err} />
          <Button type="submit" loading={busy} className="w-full py-3 text-base sm:w-auto">{busy ? t("create.posting") : t("create.submit")}</Button>
        </form>
      )}

      <Dialog open={dup !== null} onClose={() => setDup(null)} title={t("create.duplicateTitle")}>
        <p className="mb-5 text-sm text-muted">{t("create.duplicateText")}</p>
        <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
          {dup?.[0] && <Button variant="outline" onClick={() => nav(`/requests/${dup[0]}`)}>{t("create.openExisting")}</Button>}
          <Button loading={busy} onClick={(e) => { setDup(null); submit(e as unknown as FormEvent, true); }}>{t("create.postAnyway")}</Button>
        </div>
      </Dialog>
    </Shell>
  );
}

/* ================================================================ detail */
interface Detail extends RequestT { progress: Progress; viewer: Viewer }
interface ContribRow { id: string; donor: string; units: number; status: string; phone: string | null; responded_at: string }

export function RequestDetail() {
  const { id = "" } = useParams();
  const [sp] = useSearchParams();
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { data: r, loading, error, reload } = useApi<Detail>(`/api/requests/${id}`);
  const { meta } = useAuth();

  useEffect(() => { if (r?.viewer.alert_id) api.post(`/api/alerts/${r.viewer.alert_id}/viewed`).catch(() => {}); }, [r?.viewer.alert_id]);
  useEffect(() => { const h = setInterval(reload, 30000); return () => clearInterval(h); }, [reload]); // live-ish totals

  if (loading && !r) return <Shell className="py-10"><Loading /></Shell>;
  if (error || !r) return <Shell className="py-10"><ErrorBox error={error} onRetry={reload} /></Shell>;
  const p = r.progress;
  const progressLine = p.remaining === 0
    ? t("contribution:progressDone", { required: num(p.required, lang) })
    : t("contribution:progress", { confirmed: num(p.confirmed, lang), required: num(p.required, lang), remaining: num(p.remaining, lang) });

  return (
    <Shell className="py-8">
      {sp.get("new") && <div className="mb-4"><Notice tone="ok">{t("create.done")}</Notice></div>}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="flex flex-col gap-6 lg:col-span-7">
          <Card>
            <div className="flex items-start gap-4">
              <GroupBadge group={r.blood_group} size="lg" />
              <div className="flex-1">
                <div className="flex flex-wrap gap-2"><UrgencyBadge u={r.urgency} /><Badge tone="dark">{t(`reqStatus.${r.status}`)}</Badge>{r.verified && <Badge tone="teal">✓ {t("detail.verifiedBy")}</Badge>}</div>
                <h1 className="mt-2 text-2xl font-semibold">{bags(r.required_units, lang)} {r.blood_group}{r.product_type && r.product_type !== "whole_blood" ? ` · ${t(`features:products.${r.product_type}`)}` : ""}</h1>
                <p className="text-muted">{hospitalName(r.hospital, lang)}{r.hospital.verification === "suggested" && <> · <Badge tone="amber">{t("features:dir.unverified")}</Badge></>}</p>
                {r.recurring && <p className="mt-1 text-sm text-muted">{r.patient_label || t("features:plans.title")} · {t("features:plans.title")}</p>}
              </div>
            </div>
            <dl className="mt-5 grid gap-3 text-sm sm:grid-cols-2">
              <div><dt className="text-muted">{t("detail.deadline")}</dt><dd className="font-medium">{dateTime(r.deadline, lang)} · <span className="text-brand-700">{timeLeft(r.deadline, lang)}</span></dd></div>
              <div><dt className="text-muted">{t("detail.posted")}</dt><dd className="font-medium">{dateTime(r.created_at, lang)}</dd></div>
              {r.contact_phone && <div><dt className="text-muted">{t("detail.contact")}</dt><dd><a className="font-medium text-brand-700 underline" href={`tel:${r.contact_phone}`}>{r.contact_phone}</a></dd></div>}
            </dl>
            {r.note && <p className="mt-4 rounded-card-sm bg-surface p-3 text-sm">{r.note}</p>}
          </Card>

          {(r.is_rare || meta?.rare_groups?.includes(r.blood_group)) && <RareNotice />}
          <Card>
            <h2 className="mb-1 text-lg font-semibold">🩸 {t("detail.progressTitle")}: {bags(p.required, lang)}</h2>
            <p className="mb-4 text-sm font-medium">{progressLine}</p>
            <BagProgress required={p.required} confirmed={p.confirmed} pending={p.pending} lang={lang} />
            <p className="mt-3 text-xs text-muted">{t(`contribution:fulfillment.${p.status}`)}</p>
          </Card>

          {(r.viewer.is_requester || r.viewer.can_verify) && <ManagePanel r={r} onChange={reload} />}
        </div>

        <div className="flex flex-col gap-6 lg:col-span-5">
          {!r.viewer.is_requester && <ContributionPanel requestId={r.id} progress={p} viewer={r.viewer} onChange={reload} />}
          <Card>
            <h2 className="mb-3 font-semibold">{t("detail.hospital")}</h2>
            <Suspense fallback={<div className="h-56 animate-pulse rounded-card-sm bg-surface" />}>
              <MapView className="h-56" pins={[{ lat: r.hospital.lat, lon: r.hospital.lon, label: hospitalName(r.hospital, lang) }]} zoom={14} />
            </Suspense>
            <div className="mt-3 flex flex-wrap justify-between gap-2 text-sm">
              <Link to={`/hospitals/${r.hospital.id}`} className="font-medium underline">{hospitalName(r.hospital, lang)}</Link>
              <a className="font-medium text-brand-700 underline" target="_blank" rel="noreferrer"
                href={`https://www.openstreetmap.org/?mlat=${r.hospital.lat}&mlon=${r.hospital.lon}#map=16/${r.hospital.lat}/${r.hospital.lon}`}>{t("detail.directions")}</a>
            </div>
          </Card>
        </div>
      </div>
    </Shell>
  );
}

function RareNotice() {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <Card className="border-amber-300 bg-amber-50">
      <h2 className="font-semibold">{t("features:rare.badge")}</h2>
      <p className="mt-2 text-sm">{t("features:rare.guide")}</p>
      <Button variant="outline" className="mt-3" onClick={() => {
        const url = location.href.split("?")[0];
        (navigator.share ? navigator.share({ url }) : navigator.clipboard.writeText(url)).then(() => setCopied(true)).catch(() => {});
      }}>{copied ? t("features:rare.copied") : t("features:rare.share")}</Button>
    </Card>
  );
}

function ManagePanel({ r, onChange }: { r: Detail; onChange: () => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { me } = useAuth();
  const canSeeList = r.viewer.is_requester || me?.role === "admin" || (me?.role === "hospital_staff" && me.hospital_id === r.hospital.id);
  const { data, reload, error } = useApi<{ contributions: ContribRow[]; funnel: Funnel }>(canSeeList ? `/api/requests/${r.id}/contributions` : null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [cancelOpen, setCancelOpen] = useState(false);
  const closed = ["cancelled", "expired", "completed"].includes(r.status);
  const tc = (k: string) => t(`contribution:${k}`);

  async function act(path: string, body: unknown, key: string) {
    setBusy(key); setErr(null);
    try { await api.post(path, body); await reload(); onChange(); } catch (e) { setErr(e); } finally { setBusy(null); }
  }
  const as_role = r.viewer.is_requester ? "requester" : me?.role === "admin" ? "admin" : "hospital";

  return (
    <Card>
      <h2 className="mb-4 text-lg font-semibold">{t("detail.manage")}</h2>
      {data?.funnel && (
        <div className="mb-5">
          <h3 className="mb-2 text-sm font-medium text-muted">{t("detail.funnelTitle")}</h3>
          <dl className="grid grid-cols-3 gap-2 text-center sm:grid-cols-6">
            {([["alerted", data.funnel.alerted], ["delivered", data.funnel.delivered], ["viewed", data.funnel.viewed], ["interestedN", data.funnel.interested], ["committedN", data.funnel.committed], ["waves", data.funnel.waves]] as const).map(([k, v]) => (
              <div key={k} className="rounded-card-sm bg-surface px-1 py-2"><dd className="text-lg font-semibold">{num(v, lang)}</dd><dt className="text-[11px] text-muted">{t(`detail.${k}`)}</dt></div>
            ))}
          </dl>
        </div>
      )}
      <ErrorBox error={error || err} />
      {canSeeList && (
        <>
          <h3 className="mb-2 text-sm font-medium text-muted">{t("detail.donorsTitle")}</h3>
          {data?.contributions.length === 0 && <p className="text-sm text-muted">{t("detail.noDonors")}</p>}
          <ul className="flex flex-col gap-2">
            {data?.contributions.map((c) => (
              <li key={c.id} className="flex flex-col gap-3 rounded-card-sm border border-line p-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <div className="font-medium">{c.donor} · {bags(c.units, lang)}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
                    <Badge tone={c.status === "confirmed" || c.status === "completed" ? "green" : c.status === "pending" ? "amber" : "neutral"}>{tc(`status.${c.status}`)}</Badge>
                    {c.phone && <a href={`tel:${c.phone}`} className="font-medium text-brand-700 underline">{c.phone}</a>}
                  </div>
                </div>
                {!closed && (
                  <div className="flex flex-wrap gap-2">
                    {c.status === "pending" && <>
                      <Button loading={busy === c.id + "c"} onClick={() => act(`/api/contributions/${c.id}/status`, { to: "confirmed", as_role }, c.id + "c")}>{tc("actions.confirm")}</Button>
                      <Button variant="ghost" loading={busy === c.id + "r"} onClick={() => act(`/api/contributions/${c.id}/status`, { to: "rejected", as_role }, c.id + "r")}>{tc("actions.reject")}</Button>
                    </>}
                    {c.status === "confirmed" && <Button variant="outline" loading={busy === c.id + "d"} onClick={() => act(`/api/contributions/${c.id}/status`, { to: "completed", as_role }, c.id + "d")}>{tc("actions.complete")}</Button>}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      <div className="mt-5 flex flex-wrap gap-2">
        {r.viewer.can_verify && !r.verified && !closed && <Button variant="outline" loading={busy === "v"} onClick={() => act(`/api/requests/${r.id}/verify`, {}, "v")}>{t("detail.verify")}</Button>}
        {r.viewer.is_requester && !closed && <Button variant="danger" onClick={() => setCancelOpen(true)}>{t("detail.cancelRequest")}</Button>}
      </div>
      <Dialog open={cancelOpen} onClose={() => setCancelOpen(false)} title={t("detail.cancelRequest")}>
        <p className="mb-5 text-sm text-muted">{t("detail.cancelConfirm")}</p>
        <div className="flex justify-end gap-2">
          <Button variant="light" onClick={() => setCancelOpen(false)}>{t("common.back")}</Button>
          <Button variant="danger" loading={busy === "x"} onClick={async () => { await act(`/api/requests/${r.id}/cancel`, {}, "x"); setCancelOpen(false); }}>{t("detail.cancelRequest")}</Button>
        </div>
      </Dialog>
    </Card>
  );
}

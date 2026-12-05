import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { dateOnly, hospitalName, num } from "../lib/format";
import type { HospitalT, Lang, RequestT } from "../lib/types";
import HospitalPicker from "../components/HospitalPicker";
import RequestCard from "../components/RequestCard";
import { Badge, Button, Card, Dialog, Empty, ErrorBox, Field, Input, Loading, Notice, PageHeader, Shell, Textarea } from "../components/ui";

interface HospitalBrief { id: string; name_en: string; name_bn: string; district: string; verification: string; is_active: boolean }
interface StaffReq {
  id: string; status: "pending" | "approved" | "rejected" | "cancelled"; job_title: string; note: string; review_note: string;
  created_at: string; reviewed_at: string | null; hospital: HospitalBrief;
  user?: { id: string; full_name: string; email: string; role: string };
}
interface StaffMe { role: string; hospital: HospitalBrief | null; request: StaffReq | null; can_apply: boolean }
interface AtHospital { hospital: HospitalBrief; items: (RequestT & { pledges_to_confirm: number })[] }

/** /staff — one page for every stage: ask (members), wait, and work (approved staff). */
export default function StaffPage() {
  const { t } = useTranslation("places");
  const { data, error, loading, reload } = useApi<StaffMe>("/api/staff/me");
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t("staff.title")} lead={t("staff.lead")} />
      <ErrorBox error={error} onRetry={reload} />
      {loading || !data ? (error ? null : <Loading />)
        : data.role === "hospital_staff" && data.hospital ? <StaffWork hospital={data.hospital} />
          : data.role !== "member" ? <Notice>{t("staff.otherRole", { role: t(`admProfile.roles.${data.role}`) })}</Notice>
            : <Apply me={data} onChange={reload} />}
    </Shell>
  );
}

function Apply({ me, onChange }: { me: StaffMe; onChange: () => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [hospital, setHospital] = useState<HospitalT | null>(null);
  const [job, setJob] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const r = me.request;

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!hospital) return;
    setErr(null); setBusy(true);
    try { await api.post("/api/staff/request", { hospital_id: hospital.id, job_title: job, note }); onChange(); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  }
  async function cancel() {
    setErr(null); setBusy(true);
    try { await api.post("/api/staff/request/cancel", {}); onChange(); } catch (x) { setErr(x); } finally { setBusy(false); }
  }

  if (r?.status === "pending") {
    return (
      <Card>
        <h2 className="mb-2 font-semibold">{t("staff.pendingTitle")}</h2>
        <p className="mb-1">{t("staff.pending", { hospital: hospitalName(r.hospital, lang), date: dateOnly(r.created_at, lang) })}</p>
        <p className="mb-4 text-sm text-muted">{t("staff.admin.job", { job: r.job_title })}</p>
        <ErrorBox error={err} />
        <Button variant="outline" loading={busy} onClick={cancel}>{t("staff.cancel")}</Button>
      </Card>
    );
  }
  return (
    <Card>
      <h2 className="mb-1 font-semibold">{t("staff.applyTitle")}</h2>
      <p className="mb-4 text-sm text-muted">{t("staff.applyLead")}</p>
      {r?.status === "rejected" && (
        <Notice tone="warn">{t("staff.rejected", { hospital: hospitalName(r.hospital, lang) })}{r.review_note && <> {t("staff.rejectedNote", { note: r.review_note })}</>}</Notice>
      )}
      <form onSubmit={send} className="mt-4 flex flex-col gap-4">
        <Field label={t("staff.hospital")} hint={t("staff.hospitalHint")} required>{(id) => <HospitalPicker id={id} value={hospital?.id ?? ""} onChange={setHospital} />}</Field>
        <Field label={t("staff.jobTitle")} hint={t("staff.jobHint")} required>{(id) =>
          <Input id={id} value={job} required minLength={2} maxLength={80} onChange={(e) => setJob(e.target.value)} />}</Field>
        <Field label={t("staff.note")} hint={t("staff.noteHint")}>{(id) =>
          <Textarea id={id} value={note} maxLength={300} rows={3} onChange={(e) => setNote(e.target.value)} />}</Field>
        <p className="text-sm text-muted">{t("staff.limits")}</p>
        <ErrorBox error={err} />
        <Button type="submit" loading={busy} disabled={!hospital || job.trim().length < 2} className="self-start">{t("staff.send")}</Button>
      </form>
    </Card>
  );
}

function StaffWork({ hospital }: { hospital: HospitalBrief }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [show, setShow] = useState<"open" | "all">("open");
  const { data, error, loading, reload } = useApi<AtHospital>(`/api/staff/requests?show=${show}`);
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <p className="font-semibold">{t("staff.youAre", { hospital: hospitalName(hospital, lang) })}</p>
        {hospital.verification !== "verified" && <p className="mt-1 text-sm text-muted">{t("staff.unverifiedHospital")}</p>}
        <h2 className="mb-2 mt-4 font-semibold">{t("staff.howTitle")}</h2>
        <ol className="list-decimal space-y-1 pl-5 text-sm">
          {(["how1", "how2", "how3", "how4"] as const).map((k) => <li key={k}>{t(`staff.${k}`)}</li>)}
        </ol>
        <p className="mt-3 text-sm text-muted">{t("staff.limits")}</p>
      </Card>
      <div role="tablist" aria-label={t("staff.title")} className="flex gap-2">
        {(["open", "all"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={show === k} onClick={() => setShow(k)}
            className={`min-h-[44px] rounded-full border px-4 text-sm font-medium ${show === k ? "border-brand-600 bg-brand-50 text-brand-700" : "border-line hover:bg-surface"}`}>
            {t(k === "open" ? "staff.openTab" : "staff.allTab")}
          </button>))}
      </div>
      <ErrorBox error={error} onRetry={reload} />
      {loading ? <Loading /> : !data?.items.length ? <Empty>{t(show === "open" ? "staff.none" : "staff.noneAll")}</Empty> : (
        <ul className="flex flex-col gap-3">
          {data.items.map((r) => (
            <li key={r.id} className="flex flex-col gap-2">
              <RequestCard r={r} />
              <div className="flex flex-wrap items-center gap-2 px-1 text-sm">
                {r.verified ? <Badge tone="teal">{t("staff.verified")}</Badge> : <Badge tone="amber">{t("staff.notVerified")}</Badge>}
                {r.pledges_to_confirm > 0 && <Badge tone="red">{t("staff.toConfirm", { n: num(r.pledges_to_confirm, lang) })}</Badge>}
                <Link to={`/requests/${r.id}`} className="ml-auto font-medium text-brand-700 underline">{t("staff.openRequest")}</Link>
              </div>
            </li>))}
        </ul>
      )}
    </div>
  );
}

/** Admin → Users: requests waiting for a decision. */
export function AdminStaffRequests({ onDecided }: { onDecided: () => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const { data, error, reload } = useApi<StaffReq[]>("/api/admin/staff-requests");
  const { refresh } = useAuth();
  const [reason, setReason] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState<unknown>(null);
  async function decide(id: string, what: "approve" | "reject") {
    setErr(null); setBusy(id + what);
    try { await api.post(`/api/admin/staff-requests/${id}/${what}`, { note: reason[id] ?? "" }); reload(); onDecided(); refresh(); }
    catch (x) { setErr(x); reload(); } finally { setBusy(""); }
  }
  if (!data?.length && !error) return null;
  return (
    <Card className="mb-6">
      <h2 className="mb-3 font-semibold">{t("staff.admin.title")}</h2>
      <ErrorBox error={error || err} onRetry={reload} />
      {!data?.length ? <p className="text-sm text-muted">{t("staff.admin.none")}</p> : (
        <ul className="flex flex-col gap-3">
          {data.map((s) => (
            <li key={s.id} className="flex flex-col gap-2 rounded-card-sm border border-line p-3">
              <div className="font-medium">{s.user?.full_name} <span className="text-sm font-normal text-muted">{s.user?.email}</span></div>
              <div className="text-sm">{hospitalName(s.hospital, lang)}{s.hospital.district && `, ${s.hospital.district}`} {s.hospital.verification === "suggested" && <Badge tone="amber">{t("staff.notVerified")}</Badge>}</div>
              {s.hospital.verification === "suggested" && <p className="text-sm text-muted">{t("staff.admin.unverified")}</p>}
              <div className="text-sm text-muted">{t("staff.admin.job", { job: s.job_title })} · {t("staff.admin.asked", { date: dateOnly(s.created_at, lang) })}</div>
              {s.note && <p className="text-sm">“{s.note}”</p>}
              <Field label={t("staff.admin.reason")}>{(id) =>
                <Input id={id} value={reason[s.id] ?? ""} maxLength={200} onChange={(e) => setReason({ ...reason, [s.id]: e.target.value })} />}</Field>
              <div className="flex flex-wrap gap-2">
                <Button loading={busy === s.id + "approve"} onClick={() => decide(s.id, "approve")}>{t("staff.admin.approve")}</Button>
                <Button variant="outline" loading={busy === s.id + "reject"} onClick={() => decide(s.id, "reject")}>{t("staff.admin.reject")}</Button>
              </div>
            </li>))}
        </ul>
      )}
    </Card>
  );
}

/** Admin → Users: search the whole directory instead of a fixed drop-down. */
export function PickStaffHospital({ name, open, onClose, onPick }: { name: string; open: boolean; onClose: () => void; onPick: (id: string) => void }) {
  const { t } = useTranslation("places");
  const [h, setH] = useState<HospitalT | null>(null);
  return (
    <Dialog open={open} onClose={onClose} title={t("staff.admin.pickTitle", { name })}>
      <div className="flex flex-col gap-4">
        <Field label={t("staff.admin.chooseHospital")}>{(id) => <HospitalPicker id={id} value={h?.id ?? ""} onChange={setH} />}</Field>
        <Button disabled={!h} onClick={() => h && onPick(h.id)} className="self-start">{t("staff.admin.save")}</Button>
      </div>
    </Dialog>
  );
}

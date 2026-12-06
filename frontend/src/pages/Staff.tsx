import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { dateOnly, hospitalName, num } from "../lib/format";
import { fitJpeg } from "../lib/photo";
import type { HospitalT, Lang, RequestT } from "../lib/types";
import HospitalPicker from "../components/HospitalPicker";
import RequestCard from "../components/RequestCard";
import { Badge, Button, Card, Dialog, Empty, ErrorBox, Field, Input, Loading, Notice, PageHeader, Shell, Textarea } from "../components/ui";

interface HospitalBrief { id: string; name_en: string; name_bn: string; district: string; verification: string; is_active: boolean }
interface StaffReq {
  id: string; kind: "join" | "profession" | "card_removal"; card_request_id?: string | null; status: "pending" | "approved" | "rejected" | "cancelled"; job_title: string; note: string; review_note: string;
  created_at: string; reviewed_at: string | null; hospital: HospitalBrief | null; has_id_card: boolean;
  user?: { id: string; full_name: string; email: string; role: string; profession: string };
}
interface StaffMe { role: string; profession: string; hospital: HospitalBrief | null; request: StaffReq | null; profession_request: StaffReq | null; can_apply: boolean;
  id_card_request_id: string | null; removal_request: StaffReq | null }
const idCardUrl = (id: string) => `/api/staff/requests/${encodeURIComponent(id)}/id-card`;
export const PROFESSIONS = ["Doctor", "Medical officer", "Nurse", "Blood bank officer", "Lab technician", "Hospital administrator"];

/** Choose the ID card photo. It is shrunk and re-encoded in the browser (removes GPS and other camera data). */
export function IdCardPicker({ id, value, onChange }: { id: string; value: string; onChange: (b64: string) => void }) {
  const { t } = useTranslation("places");
  const [bad, setBad] = useState(false);
  async function pick(f: File | undefined) {
    setBad(false);
    if (!f) return;
    try { onChange(await fitJpeg(f)); } catch { onChange(""); setBad(true); }
  }
  return (
    <div className="flex flex-col gap-2">
      <input id={id} type="file" accept="image/jpeg,image/png,image/webp" className="text-sm" onChange={(e) => pick(e.target.files?.[0])} />
      {value && <img src={`data:image/jpeg;base64,${value}`} alt={t("staff.idCardAlt")} className="max-h-48 self-start rounded-control border border-line" />}
      {bad && <p role="alert" className="text-xs font-medium text-bad">{t("staff.idCardBad")}</p>}
      <p className="text-xs font-medium">{t("staff.idCardPrivate")} {t("staff.idCardKeep")}</p>
    </div>
  );
}

export function ProfessionInput({ id, value, onChange }: { id: string; value: string; onChange: (v: string) => void }) {
  return <>
    <Input id={id} list={`${id}-list`} value={value} required minLength={2} maxLength={80} onChange={(e) => onChange(e.target.value)} />
    <datalist id={`${id}-list`}>{PROFESSIONS.map((p) => <option key={p} value={p} />)}</datalist>
  </>;
}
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
        : data.role === "hospital_staff" && data.hospital ? <div className="flex flex-col gap-6"><MyIdCard me={data} onChange={reload} /><StaffWork hospital={data.hospital} profession={data.profession} /></div>
          : data.role !== "member" ? <Notice>{t("staff.otherRole", { role: t(`admProfile.roles.${data.role}`) })}</Notice>
            : <div className="flex flex-col gap-6"><Apply me={data} onChange={reload} />{data.request?.status === "pending" && <MyIdCard me={data} onChange={reload} />}</div>}
    </Shell>
  );
}

function Apply({ me, onChange }: { me: StaffMe; onChange: () => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [hospital, setHospital] = useState<HospitalT | null>(null);
  const [job, setJob] = useState("");
  const [note, setNote] = useState("");
  const [card, setCard] = useState("");          // base64 JPEG, shrunk in the browser
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const r = me.request;

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!hospital || !card) return;
    setErr(null); setBusy(true);
    try { await api.post("/api/staff/request", { hospital_id: hospital.id, job_title: job, note, id_card: card }); onChange(); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  }
  async function cancel() {
    setErr(null); setBusy(true);
    try { await api.post("/api/staff/request/cancel?kind=join", {}); onChange(); } catch (x) { setErr(x); } finally { setBusy(false); }
  }

  if (r?.status === "pending") {
    return (
      <Card>
        <h2 className="mb-2 font-semibold">{t("staff.pendingTitle")}</h2>
        <p className="mb-1">{t("staff.pending", { hospital: r.hospital ? hospitalName(r.hospital, lang) : "", date: dateOnly(r.created_at, lang) })}</p>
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
        <Notice tone="warn">{t("staff.rejected", { hospital: r.hospital ? hospitalName(r.hospital, lang) : "" })}{r.review_note && <> {t("staff.rejectedNote", { note: r.review_note })}</>}</Notice>
      )}
      <form onSubmit={send} className="mt-4 flex flex-col gap-4">
        <Field label={t("staff.hospital")} hint={t("staff.hospitalHint")} required>{(id) => <HospitalPicker id={id} value={hospital?.id ?? ""} onChange={setHospital} />}</Field>
        <Field label={t("staff.jobTitle")} hint={t("staff.jobHint")} required>{(id) => <ProfessionInput id={id} value={job} onChange={setJob} />}</Field>
        <Field label={t("staff.note")} hint={t("staff.noteHint")}>{(id) =>
          <Textarea id={id} value={note} maxLength={300} rows={3} onChange={(e) => setNote(e.target.value)} />}</Field>
        <Field label={t("staff.idCard")} hint={t("staff.idCardHint")} required>{(id) => <IdCardPicker id={id} value={card} onChange={setCard} />}</Field>
        <p className="text-sm text-muted">{t("staff.limits")}</p>
        <ErrorBox error={err} />
        <Button type="submit" loading={busy} disabled={!hospital || job.trim().length < 2 || !card} className="self-start">{t("staff.send")}</Button>
      </form>
    </Card>
  );
}

function StaffWork({ hospital, profession }: { hospital: HospitalBrief; profession: string }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const [show, setShow] = useState<"open" | "all">("open");
  const { data, error, loading, reload } = useApi<AtHospital>(`/api/staff/requests?show=${show}`);
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <p className="font-semibold">{t("staff.youAre", { hospital: hospitalName(hospital, lang) })}</p>
        {hospital.verification !== "verified" && <p className="mt-1 text-sm text-muted">{t("staff.unverifiedHospital")}</p>}
        <p className="mt-2 text-sm">{t("staff.profession")}: <b>{profession || t("notSet")}</b> · <Link to="/profile" className="underline">{t("staff.changeOnProfile")}</Link></p>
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
              <div className="flex flex-wrap items-center gap-2"><Badge tone={s.kind === "join" ? "teal" : s.kind === "profession" ? "amber" : "red"}>{t(s.kind === "join" ? "staff.admin.kindJoin" : s.kind === "profession" ? "staff.admin.kindProfession" : "staff.admin.kindRemoval")}</Badge>
                <span className="font-medium">{s.user?.full_name}</span> <span className="text-sm text-muted">{s.user?.email}</span></div>
              {s.kind === "card_removal" ? <>
                <div className="text-sm">{t("staff.admin.removalAsk")}</div>
                {s.card_request_id && <a href={idCardUrl(s.card_request_id)} target="_blank" rel="noopener noreferrer" className="self-start text-sm font-medium text-brand-700 underline">{t("staff.admin.viewIdCard")}</a>}
              </> : s.kind === "profession" ? <div className="text-sm">{t("staff.admin.professionChange", { from: s.user?.profession || t("notSet"), to: s.job_title })}</div> : <>
                {s.hospital && <div className="text-sm">{hospitalName(s.hospital, lang)}{s.hospital.district && `, ${s.hospital.district}`} {s.hospital.verification === "suggested" && <Badge tone="amber">{t("staff.notVerified")}</Badge>}</div>}
                {s.hospital?.verification === "suggested" && <p className="text-sm text-muted">{t("staff.admin.unverified")}</p>}
                <div className="text-sm text-muted">{t("staff.admin.job", { job: s.job_title })}</div>
                {s.has_id_card
                  ? <a href={idCardUrl(s.id)} target="_blank" rel="noopener noreferrer" className="self-start text-sm font-medium text-brand-700 underline">{t("staff.admin.viewIdCard")}</a>
                  : <Notice tone="warn">{t("staff.admin.noIdCard")}</Notice>}</>}
              <div className="text-sm text-muted">{t("staff.admin.asked", { date: dateOnly(s.created_at, lang) })}</div>
              {s.note && <p className="text-sm">{s.kind === "card_removal" ? t("staff.admin.reasonGiven") + " " : ""}“{s.note}”</p>}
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

/** On the user's own profile: only an admin can change the profession, so the user asks for it. */
export function ProfessionAsk({ p }: { p: { profession: string; profession_request: { status: "pending" | "rejected"; profession: string; review_note: string } | null } }) {
  const { t } = useTranslation("places");
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  const [req, setReq] = useState(p.profession_request);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setReq(p.profession_request); }, [p.profession_request]);
  async function send(e: FormEvent) {
    e.preventDefault(); setErr(null); setBusy(true);
    try { await api.post("/api/staff/profession", { profession: value, note }); setReq({ status: "pending", profession: value.trim(), review_note: "" }); setOpen(false); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  }
  async function cancel() {
    setErr(null); setBusy(true);
    try { await api.post("/api/staff/request/cancel?kind=profession", {}); setReq(null); } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <div className="mt-4 rounded-control border border-line p-4 text-sm">
      <p className="text-muted">{t("staff.professionFixed")}</p>
      {req?.status === "pending" && <div className="mt-2 flex flex-wrap items-center gap-2">
        <span>{t("staff.professionPending", { profession: req.profession })}</span>
        <Button variant="ghost" loading={busy} onClick={cancel}>{t("staff.cancel")}</Button></div>}
      {req?.status === "rejected" && <p className="mt-2">{t("staff.professionRejected", { profession: req.profession })}{req.review_note && <> {t("staff.rejectedNote", { note: req.review_note })}</>}</p>}
      {req?.status !== "pending" && !open && <Button variant="outline" className="mt-3" onClick={() => setOpen(true)}>{t("staff.professionAsk")}</Button>}
      {open && <form onSubmit={send} className="mt-3 flex flex-col gap-3">
        <Field label={t("staff.professionNew")} required>{(id) => <Input id={id} value={value} required minLength={2} maxLength={80} onChange={(e) => setValue(e.target.value)} />}</Field>
        <Field label={t("staff.note")} hint={t("staff.professionNoteHint")}>{(id) => <Textarea id={id} value={note} rows={2} maxLength={300} onChange={(e) => setNote(e.target.value)} />}</Field>
        <ErrorBox error={err} />
        <div className="flex flex-wrap gap-2"><Button type="submit" loading={busy} disabled={value.trim().length < 2}>{t("staff.send")}</Button>
          <Button type="button" variant="ghost" onClick={() => setOpen(false)}>{t("common:common.cancel")}</Button></div>
      </form>}
      {!open && <ErrorBox error={err} />}
    </div>
  );
}

/** The user's own ID card: shown to them, added once if missing, removed only by an admin on request. */
function MyIdCard({ me, onChange }: { me: StaffMe; onChange: () => void }) {
  const { t } = useTranslation("places");
  const [card, setCard] = useState("");
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const rm = me.removal_request;
  async function call(fn: () => Promise<unknown>) {
    setErr(null); setBusy(true);
    try { await fn(); setAsking(false); setReason(""); setCard(""); onChange(); } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  return (
    <Card>
      <h2 className="mb-2 font-semibold">{t("staff.idCardTitle")}</h2>
      {me.id_card_request_id ? <>
        <img src={idCardUrl(me.id_card_request_id)} alt={t("staff.idCardAlt")} className="max-h-56 rounded-control border border-line" />
        <p className="mt-2 text-xs text-muted">{t("staff.idCardPrivate")} {t("staff.idCardKeep")}</p>
        {rm?.status === "pending" ? <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <span>{t("staff.removalPending")}</span>
          <Button variant="ghost" loading={busy} onClick={() => call(() => api.post("/api/staff/request/cancel?kind=card_removal", {}))}>{t("staff.cancel")}</Button></div>
          : <>
            {rm?.status === "rejected" && <p className="mt-3 text-sm">{t("staff.removalRejected")}{rm.review_note && <> {t("staff.rejectedNote", { note: rm.review_note })}</>}</p>}
            {!asking ? <Button variant="outline" className="mt-3" onClick={() => setAsking(true)}>{t("staff.removalAsk")}</Button>
              : <form className="mt-3 flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); call(() => api.post("/api/staff/id-card/removal", { note: reason })); }}>
                <Field label={t("staff.removalReason")} required>{(id) => <Textarea id={id} rows={2} required minLength={3} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />}</Field>
                <div className="flex flex-wrap gap-2"><Button type="submit" loading={busy} disabled={reason.trim().length < 3}>{t("staff.send")}</Button>
                  <Button type="button" variant="ghost" onClick={() => setAsking(false)}>{t("common:common.cancel")}</Button></div>
              </form>}
          </>}
      </> : <>
        {rm?.status === "approved" && <p className="mb-2 text-sm">{t("staff.removalDone")}</p>}
        <p className="mb-3 text-sm text-muted">{t("staff.idCardMissing")}</p>
        <Field label={t("staff.idCard")} hint={t("staff.idCardHint")} required>{(id) => <IdCardPicker id={id} value={card} onChange={setCard} />}</Field>
        <Button className="mt-3" loading={busy} disabled={!card} onClick={() => call(() => api.post("/api/staff/id-card", { id_card: card }))}>{t("staff.idCardAdd")}</Button>
      </>}
      <div className="mt-3"><ErrorBox error={err} /></div>
    </Card>
  );
}

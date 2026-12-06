import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { dateOnly, dateTime, num } from "../lib/format";
import { squareJpeg } from "../lib/photo";
import { ProfessionAsk } from "./Staff";
import type { Lang, Me } from "../lib/types";
import LocationPicker, { CustomPlace, SLOTS, placeName, slotIds, summary, type Chosen, type CustomT, type PlaceRef } from "../components/LocationPicker";
import { Badge, BloodGroupPicker, Button, Card, ErrorBox, errorText, Field, GroupBadge, Input, LinkButton, Loading, Notice, PageHeader, Select, Shell, Textarea, Toggle } from "../components/ui";

interface DonorT { blood_group: string; last_donation: string | null; status: "available" | "paused" | "not_donating"; eligible: boolean; next_eligible_date: string | null; paused_until: string | null; loc_from_area: boolean; public_id: string }
interface ProfileT {
  user: Me; username: string | null; birth_date: string | null; gender: string; bio: string; has_photo: boolean; photo_version: number;
  location: Record<string, string | null>; places: Record<string, PlaceRef>; postcode: string; custom: CustomT | null;
  show_photo: boolean; show_district: boolean; show_bio: boolean; donor: DonorT | null; completion: { percent: number; missing: string[] };
  profession: string; profession_request: { id: string; status: "pending" | "rejected"; profession: string; review_note: string } | null;
  account?: { is_active: boolean; is_demo: boolean; created_at: string };
}
/** Where this profile lives: the signed-in user's own, or (admins only) somebody else's. */
const apiOf = (uid?: string) => (uid ? `/api/admin/users/${encodeURIComponent(uid)}/` : "/api/");
const pageOf = (uid?: string) => (uid ? `/admin/users/${encodeURIComponent(uid)}` : "/profile");
const Page = ({ uid, children }: { uid?: string; children: ReactNode }) => (uid ? <div className="max-w-3xl">{children}</div> : <Shell className="max-w-3xl py-10">{children}</Shell>);
const chosenOf = (p: ProfileT): Chosen => Object.fromEntries(SLOTS.filter((s) => p.places[`${s}_id`]).map((s) => [s, p.places[`${s}_id`]]));

function Avatar({ p, uid, size = "h-24 w-24" }: { p: ProfileT; uid?: string; size?: string }) {
  const { t } = useTranslation("places");
  return p.has_photo
    ? <img src={`${apiOf(uid)}${uid ? "" : "profile/"}photo?v=${p.photo_version}`} alt={uid ? t("admProfile.photoAlt", { name: p.user.full_name }) : t("photoAlt")} className={`${size} shrink-0 rounded-full border border-line object-cover`} />
    : <span aria-hidden className={`${size} grid shrink-0 place-items-center rounded-full bg-brand-50 text-3xl font-semibold text-brand-700`}>{p.user.full_name.trim().charAt(0)}</span>;
}

export default function Profile() {
  const { hash } = useLocation();
  const { data, loading, error, reload, setData } = useApi<ProfileT>("/api/profile");
  const [saved, setSaved] = useState(false);
  if (!data) return <Shell className="py-10">{loading ? <Loading /> : <ErrorBox error={error} onRetry={reload} />}</Shell>;
  return hash === "#edit"
    ? <Edit p={data} onSaved={(x) => { setData(x); setSaved(true); }} onPhoto={reload} />
    : <View p={data} saved={saved} />;
}

/** Admin → Users → Profile. The server checks the role again and records every view and change. */
export function AdminProfile() {
  const { id = "" } = useParams();
  return <AdminProfileOf key={id} uid={id} />;
}
function AdminProfileOf({ uid }: { uid: string }) {
  const { hash } = useLocation();
  const { t } = useTranslation("places");
  const { data, loading, error, reload, setData } = useApi<ProfileT>(`${apiOf(uid)}profile`);
  const [saved, setSaved] = useState(false);
  return (
    <>
      <p className="mb-4"><Link className="inline-flex min-h-[44px] items-center text-sm font-medium underline" to="/admin/users">← {t("admProfile.back")}</Link></p>
      {!data ? (loading ? <Loading /> : <ErrorBox error={error} onRetry={reload} />)
        : hash === "#edit" ? <Edit p={data} uid={uid} onSaved={(x) => { setData(x); setSaved(true); }} onPhoto={reload} />
        : <View p={data} uid={uid} saved={saved} />}
    </>
  );
}

function View({ p, saved, uid }: { p: ProfileT; saved: boolean; uid?: string }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const chosen = chosenOf(p);
  const row = (k: string, v: string | null | undefined) => <div className="border-b border-line py-2.5 last:border-0 sm:grid sm:grid-cols-[12rem_1fr]"><dt className="text-sm text-muted">{t(k)}</dt><dd className="break-words">{v || <span className="text-muted">{t("notSet")}</span>}</dd></div>;
  const d = p.donor;
  return (
    <Page uid={uid}>
      {uid ? <div className="mb-6 flex flex-wrap items-center justify-between gap-3"><h2 className="text-xl font-semibold">{t("admProfile.title")}</h2><LinkButton to={`${pageOf(uid)}#edit`}>{t("edit")}</LinkButton></div>
        : <PageHeader title={t("title")}><LinkButton to="/profile#edit">{t("edit")}</LinkButton></PageHeader>}
      {saved && <div className="mb-4"><Notice tone="ok">{t(uid ? "admProfile.saved" : "saved")}</Notice></div>}
      {uid && <div className="mb-4"><Notice tone="warn">{t("admProfile.notice")}</Notice></div>}
      <Card className="mb-6 flex flex-wrap items-center gap-5">
        <Avatar p={p} uid={uid} />
        <div className="min-w-0 flex-1">
          <h2 className="break-words text-xl font-semibold">{p.user.full_name}</h2>
          {p.username && <p className="text-muted">@{p.username}</p>}
          {p.bio && <p className="mt-1 whitespace-pre-line text-sm">{p.bio}</p>}
        </div>
        {d && <GroupBadge group={d.blood_group} size="lg" />}
        <div className="w-full">
          <div className="mb-1 flex justify-between text-sm"><span>{t("completion")}</span><b>{num(p.completion.percent, lang)}%</b></div>
          <div className="h-2 rounded-full bg-surface-2" role="progressbar" aria-label={t("completion")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={p.completion.percent}><div className="h-2 rounded-full bg-brand-600" style={{ width: `${p.completion.percent}%` }} /></div>
          {p.completion.missing.length > 0 && <p className="mt-2 text-xs text-muted">{t("missing")}: {p.completion.missing.map((m) => t(`miss.${m}`)).join(", ")}</p>}
        </div>
      </Card>
      <Card className="mb-6"><h2 className="mb-2 font-semibold">{t("basic")}</h2><dl>
        {row("phone", num(p.user.phone, lang))}{row("email", p.user.email)}{row("birth", p.birth_date && dateOnly(p.birth_date, lang))}{row("gender", p.gender && t(`genders.${p.gender}`))}
        {row("staff.profession", p.profession)}
      </dl>{!uid && <><p className="mt-2 text-xs text-muted">{t("privateNote")}</p><ProfessionAsk p={p} /></>}</Card>
      <Card className="mb-6"><h2 className="mb-2 font-semibold">{t("blood")}</h2>
        {!d ? <p className="text-muted">{t(uid ? "admProfile.notDonor" : "notDonor")}</p> : <dl>
          {row("group", d.blood_group)}{row("last", d.last_donation && dateOnly(d.last_donation, lang))}
          <div className="border-b border-line py-2.5 sm:grid sm:grid-cols-[12rem_1fr]"><dt className="text-sm text-muted">{t("availability")}</dt><dd><Badge tone={d.status === "available" ? "green" : "amber"}>{t(`status.${d.status}`)}</Badge>{d.status === "paused" && d.paused_until && <span className="ml-2 text-sm text-muted">{t("until", { date: dateOnly(d.paused_until, lang) })}</span>}</dd></div>
          {row("eligibility", d.eligible ? t("eligible") : d.next_eligible_date ? t("notEligible", { date: dateOnly(d.next_eligible_date, lang) }) : t("notEligibleNow"))}
        </dl>}
        {d && !uid && <p className="mt-3 text-sm"><Link className="underline" to="/donor/profile">{t("alertsLink")}</Link></p>}
      </Card>
      <Card><h2 className="mb-2 font-semibold">{t("address")}</h2>
        {Object.keys(chosen).length === 0 ? <p className="text-muted">{t("notSet")}</p> : <><dl>{SLOTS.filter((s) => chosen[s]).map((s) => <div key={s} className="border-b border-line py-2.5 last:border-0 sm:grid sm:grid-cols-[12rem_1fr]"><dt className="text-sm text-muted">{t(`level.${s}`)}</dt><dd>{placeName(chosen[s]!, lang)}</dd></div>)}</dl></>}
        {p.custom && <p className="mt-2 text-sm">{p.custom.name} · {t(`level.${p.custom.level}`)} <Badge tone="amber">{t(p.custom.status === "rejected" ? "customRejected" : "customBadge")}</Badge></p>}
        {p.postcode && <p className="mt-2 text-sm text-muted">{t("postcode")}: {num(p.postcode, lang)}</p>}
        {!uid && <p className="mt-2 text-xs text-muted">{t("addressPrivate")}</p>}
      </Card>
      {p.account && <Card className="mt-6"><h2 className="mb-2 font-semibold">{t("admProfile.account")}</h2><dl>
        {row("admProfile.role", t(`admProfile.roles.${p.user.role}`))}{row("admProfile.state", t(p.account.is_active ? "admProfile.active" : "admProfile.inactive"))}
        {row("admProfile.joined", dateTime(p.account.created_at, lang))}
        {row("visible", [p.show_photo && t("photo"), p.show_district && t("level.district"), p.show_bio && t("bio")].filter(Boolean).join(", ") || t("admProfile.nothing"))}
      </dl></Card>}
    </Page>
  );
}

function Edit({ p, uid, onSaved, onPhoto }: { p: ProfileT; uid?: string; onSaved: (x: ProfileT) => void; onPhoto: () => void }) {
  const { t, i18n } = useTranslation("places");
  const lang = i18n.language as Lang;
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [profession, setProfession] = useState(p.profession ?? "");
  const [f, setF] = useState({ full_name: p.user.full_name, phone: p.user.phone, username: p.username ?? "", birth_date: p.birth_date ?? "", gender: p.gender, bio: p.bio, postcode: p.postcode, show_photo: p.show_photo, show_district: p.show_district, show_bio: p.show_bio });
  const [place, setPlace] = useState<Chosen>(chosenOf(p));
  const [custom, setCustom] = useState<CustomT | null>(p.custom);
  const [d, setD] = useState({ blood_group: p.donor?.blood_group ?? "", last_donation: p.donor?.last_donation ?? "", status: p.donor?.status ?? "available", pause_days: 30 });
  const [movePin, setMovePin] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [tried, setTried] = useState(false);
  const [photo, setPhoto] = useState<"" | "busy" | "done">("");
  const [photoErr, setPhotoErr] = useState<unknown>(null);
  const file = useRef<HTMLInputElement>(null);
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => { window.scrollTo(0, 0); }, []);
  const set = (k: string, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  useEffect(() => { if (custom && !Object.values(place).some((x) => x?.id === custom.parent_id)) setCustom(null); }, [place, custom]);

  const bad: Record<string, string> = {};
  if (f.full_name.trim().length < 2) bad.full_name = t("errors.NAME_TOO_SHORT");
  const ascii = f.phone.replace(/[০-৯]/g, (c) => String("০১২৩৪৫৬৭৮৯".indexOf(c)));
  if (!/^(\+?88)?01[3-9]\d{8}$/.test(ascii.replace(/[\s\-()]/g, ""))) bad.phone = t("common:errors.INVALID_PHONE");
  if (f.username && !/^[a-z0-9_]{3,20}$/.test(f.username)) bad.username = t("usernameHint");
  if (f.postcode && !/^\d{4}$/.test(f.postcode)) bad.postcode = t("postcodeHint");
  if (d.blood_group && !p.donor && !place.upazila && !place.city_corporation) bad.place = t("errors.LOCATION_NEEDED_FOR_DONOR");
  const moved = p.donor && !p.donor.loc_from_area && (place.upazila?.id !== p.location.upazila_id || place.city_corporation?.id !== p.location.city_corporation_id) && (place.upazila || place.city_corporation);

  async function save(e: FormEvent) {
    e.preventDefault(); setTried(true); setErr(null);
    if (Object.keys(bad).length) { top.current?.scrollIntoView?.({ block: "start" }); return; }
    setBusy(true);
    try {
      const r = await api.put<ProfileT>(`${apiOf(uid)}profile`, { ...(uid ? { base_version: p.photo_version, profession: profession.trim() } : {}), ...f, username: f.username || null, birth_date: f.birth_date || null, ...slotIds(place), custom_location_id: custom?.id ?? null, move_pin: movePin,
        donor: d.blood_group ? { ...d, last_donation: d.last_donation || null } : null });
      await refresh(); onSaved(r); nav(pageOf(uid), { replace: true }); window.scrollTo(0, 0);
    } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  async function upload(x: File | undefined) {
    if (!x) return;
    setPhoto("busy"); setPhotoErr(null);
    try {
      let data: string;
      try { data = await squareJpeg(x); } catch { throw new Error("unreadable"); }
      await api.put(`${apiOf(uid)}${uid ? "" : "profile/"}photo`, { data }); setPhoto("done"); onPhoto();
    } catch (e) { setPhotoErr(e); setPhoto(""); }
    if (file.current) file.current.value = "";
  }
  const er = (k: string) => (tried ? bad[k] : undefined);
  const today = new Date(Date.now() + 6 * 3600e3).toISOString().slice(0, 10);
  return (
    <Page uid={uid}>
      <div ref={top} />
      {uid ? <><h2 className="mb-4 text-xl font-semibold">{t("admProfile.editTitle", { name: p.user.full_name })}</h2><div className="mb-6"><Notice tone="warn">{t("admProfile.editNotice")}</Notice></div></> : <PageHeader title={t("edit")} />}
      <form onSubmit={save} className="flex flex-col gap-6" noValidate>
        <Card className="flex flex-wrap items-center gap-5">
          <Avatar p={p} uid={uid} />
          <div className="flex flex-1 flex-col gap-2">
            <h2 className="font-semibold">{t("photo")}</h2>
            <input ref={file} type="file" accept="image/*" className="sr-only" id="photo-file" aria-label={t("photoChoose")} tabIndex={-1} onChange={(e) => upload(e.target.files?.[0])} />
            <div className="flex flex-wrap gap-2"><Button type="button" variant="outline" loading={photo === "busy"} onClick={() => file.current?.click()}>{t("photoChoose")}</Button>
              {p.has_photo && <Button type="button" variant="ghost" onClick={async () => { setPhotoErr(null); try { await api.del(`${apiOf(uid)}${uid ? "" : "profile/"}photo`); setPhoto(""); onPhoto(); } catch (x) { setPhotoErr(x); } }}>{t("photoRemove")}</Button>}</div>
            <p className="text-xs text-muted" aria-live="polite">{photo === "done" ? t("photoSaved") : t("photoHint")}</p>
            {photoErr ? <p role="alert" className="text-sm text-bad">{photoErr instanceof Error && photoErr.message === "unreadable" ? t("errors.PHOTO_INVALID") : errorText(t as never, photoErr)}</p> : null}
          </div>
        </Card>
        <Card className="flex flex-col gap-4">
          <h2 className="font-semibold">{t("basic")}</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("name")} required error={er("full_name")}>{(id) => <Input id={id} value={f.full_name} maxLength={120} aria-invalid={!!er("full_name")} autoComplete={uid ? "off" : "name"} onChange={(e) => set("full_name", e.target.value)} />}</Field>
            <Field label={t("username")} hint={t("usernameHint")} error={er("username")}>{(id) => <Input id={id} value={f.username} maxLength={20} aria-invalid={!!er("username")} autoCapitalize="none" onChange={(e) => set("username", e.target.value.toLowerCase())} />}</Field>
            <Field label={t("phone")} required error={er("phone")}>{(id) => <Input id={id} type="tel" value={f.phone} aria-invalid={!!er("phone")} autoComplete={uid ? "off" : "tel"} onChange={(e) => set("phone", e.target.value)} />}</Field>
            <Field label={t("email")} hint={t("emailFixed")}>{(id) => <Input id={id} value={p.user.email} disabled />}</Field>
            {uid ? <Field label={t("staff.profession")} hint={t("staff.professionAdminHint")}>{(id) => <Input id={id} value={profession} maxLength={80} onChange={(e) => setProfession(e.target.value)} />}</Field>
              : <Field label={t("staff.profession")} hint={t("staff.professionFixed")}>{(id) => <Input id={id} value={p.profession} disabled />}</Field>}
            <Field label={`${t("birth")} (${t("common:common.optional")})`}>{(id) => <Input id={id} type="date" min="1900-01-01" max={today} value={f.birth_date} onChange={(e) => set("birth_date", e.target.value)} />}</Field>
            <Field label={`${t("gender")} (${t("common:common.optional")})`}>{(id) => <Select id={id} value={f.gender} onChange={(e) => set("gender", e.target.value)}><option value="">—</option>{["female", "male", "other", "no_answer"].map((g) => <option key={g} value={g}>{t(`genders.${g}`)}</option>)}</Select>}</Field>
          </div>
          <Field label={`${t("bio")} (${t("common:common.optional")})`}>{(id) => <Textarea id={id} rows={3} maxLength={300} value={f.bio} onChange={(e) => set("bio", e.target.value)} />}</Field>
        </Card>
        <Card className="flex flex-col gap-4">
          <h2 className="font-semibold">{t("blood")}</h2>
          {!p.donor && <p className="text-sm text-muted">{t(uid ? "admProfile.notDonor" : "donorHint")}</p>}
          {(!uid || p.donor) && <BloodGroupPicker value={d.blood_group} onChange={(g) => setD({ ...d, blood_group: g })} label={t("group")} />}
          {d.blood_group && <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("last")} hint={t("common:donor.never")}>{(id) => <Input id={id} type="date" max={today} value={d.last_donation} onChange={(e) => setD({ ...d, last_donation: e.target.value })} />}</Field>
              <Field label={t("availability")}>{(id) => <Select id={id} value={d.status} onChange={(e) => setD({ ...d, status: e.target.value as DonorT["status"] })}>{["available", "paused", "not_donating"].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}</Select>}</Field>
              {d.status === "paused" && p.donor?.status !== "paused" && <Field label={t("pauseFor")}>{(id) => <Select id={id} value={d.pause_days} onChange={(e) => setD({ ...d, pause_days: Number(e.target.value) })}>{[7, 14, 30, 90, 180].map((n) => <option key={n} value={n}>{t("days", { count: n, replace: { count: num(n, lang) } })}</option>)}</Select>}</Field>}
            </div>
            {!p.donor && <Button type="button" variant="ghost" className="self-start" onClick={() => setD({ ...d, blood_group: "" })}>{t("notNow")}</Button>}
          </>}
        </Card>
        <Card className="flex flex-col gap-4">
          <h2 className="font-semibold">{t("address")}</h2>
          {!uid && <p className="text-sm text-muted">{t("addressPrivate")}</p>}
          <LocationPicker value={place} onChange={setPlace} />
          {uid ? custom && <p className="text-sm">{custom.name} · {t(`level.${custom.level}`)}</p> : <CustomPlace value={custom} parent={place} onChange={setCustom} />}
          <Field label={t("postcodeOpt")} error={er("postcode")}>{(id) => <Input id={id} inputMode="numeric" maxLength={4} value={f.postcode} aria-invalid={!!er("postcode")} onChange={(e) => set("postcode", e.target.value.replace(/\D/g, ""))} />}</Field>
          {er("place") && <p role="alert" className="text-sm font-medium text-bad">{bad.place}</p>}
          {moved && !uid && <Toggle checked={movePin} onChange={setMovePin} label={t("movePin")} />}
        </Card>
        {!uid && <Card className="flex flex-col gap-2">
          <h2 className="font-semibold">{t("visible")}</h2>
          <p className="mb-1 text-sm text-muted">{t("visibleText")}</p>
          <Toggle checked={f.show_photo} onChange={(v) => set("show_photo", v)} label={t("showPhoto")} />
          <Toggle checked={f.show_district} onChange={(v) => set("show_district", v)} label={t("showDistrict")} />
          <Toggle checked={f.show_bio} onChange={(v) => set("show_bio", v)} label={t("showBio")} />
        </Card>}
        {tried && Object.keys(bad).length > 0 && <p role="alert" className="text-sm font-medium text-bad">{t("common:errors.VALIDATION_ERROR")} {Object.values(bad)[0]}</p>}
        <ErrorBox error={err} />
        <div className="flex flex-wrap gap-3"><Button type="submit" loading={busy}>{t("common:common.save")}</Button><LinkButton to={pageOf(uid)} variant="light">{t("common:common.cancel")}</LinkButton></div>
        <p className="sr-only" aria-live="polite">{summary(place, lang)}</p>
      </form>
    </Page>
  );
}

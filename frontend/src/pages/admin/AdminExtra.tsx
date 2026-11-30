// Admin: hospital directory (queue, review, merge, coverage), donation
// verification, badge definitions, cooldown rules + rare-group settings,
// rare registry statistics, recurring-plan moderation.
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useApi } from "../../lib/useApi";
import { dateTime, hospitalName, num } from "../../lib/format";
import type { HospitalT, Lang } from "../../lib/types";
import { Badge, Button, Card, Dialog, Empty, ErrorBox, Field, Input, Loading, Notice, Select } from "../../components/ui";
import { HospitalEdit, type EditableHospital } from "./HospitalEdit";

function useTa() {
  const { t, i18n } = useTranslation();
  return { t, ta: (k: string, o?: Record<string, unknown>) => t(`features:admin.${k}`, o), tf: (k: string, o?: Record<string, unknown>) => t(`features:${k}`, o), lang: i18n.language as Lang };
}

/* ---------------------------------------------------------------- hospitals */
interface Coverage { total: number; districts_with_data: number; missing_bangla_name: number; approximate_location: number; pending_suggestions: number; by_type: Record<string, number>; by_division: Record<string, number> }
interface AdminHospital extends EditableHospital { suggested_by?: string; possible_duplicates?: HospitalT[] }

export function AdminDirectory() {
  const { t, ta, tf, lang } = useTa();
  const cov = useApi<Coverage>("/api/admin/hospitals-coverage");
  const [status, setStatus] = useState("suggested");
  const [q, setQ] = useState("");
  const list = useApi<{ total: number; items: AdminHospital[] }>(`/api/admin/hospitals?status=${status}&q=${encodeURIComponent(q)}&limit=50`);
  const [mergeTo, setMergeTo] = useState<Record<string, string>>({});
  const [err, setErr] = useState<unknown>(null);
  const [editing, setEditing] = useState("");
  const [hide, setHide] = useState<AdminHospital | null>(null);
  const [done, setDone] = useState("");
  async function act(id: string, path: string, body: unknown) {
    setErr(null); setDone("");
    try { await api.post(`/api/admin/hospitals/${id}/${path}`, body); list.reload(); cov.reload(); } catch (x) { setErr(x); }
  }
  const c = cov.data;
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <h2 className="mb-3 font-semibold">{ta("coverage")}</h2>
        {!c ? <Loading /> : (<>
          <dl className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {([["total", c.total], ["districts", `${num(c.districts_with_data, lang)}/${num(64, lang)}`], ["noBangla", c.missing_bangla_name], ["approx", c.approximate_location], ["queue", c.pending_suggestions]] as [string, number | string][]).map(([k, v]) => (
              <div key={k}><dd className="text-2xl font-semibold">{typeof v === "number" ? num(v, lang) : v}</dd><dt className="text-xs text-muted">{ta(k)}</dt></div>))}
          </dl>
          <ul className="mt-4 flex flex-wrap gap-2">{Object.entries(c.by_type).sort((a, b) => b[1] - a[1]).map(([k, v]) => <li key={k}><Badge>{tf(`dir.types.${k}`)}: {num(v, lang)}</Badge></li>)}</ul>
          <ul className="mt-2 flex flex-wrap gap-2">{Object.entries(c.by_division).map(([k, v]) => <li key={k}><Badge tone="teal">{k}: {num(v, lang)}</Badge></li>)}</ul>
          <p className="mt-3 text-xs text-muted">{ta("importNote")}</p>
        </>)}
      </Card>
      <Card>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Field label={ta("filterStatus")}>{(id) => (
            <Select id={id} value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto">
              {[["suggested", ta("queue")], ["", ta("all")], ...["verified", "imported", "merged", "rejected", "inactive"].map((s) => [s, ta(`st.${s}`)])].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Select>)}</Field>
          <Field label={t("hospitals.search")}>{(id) => <Input id={id} type="search" value={q} onChange={(e) => setQ(e.target.value)} />}</Field>
        </div>
        <ErrorBox error={err ?? list.error} />
        {done && <div className="mb-3"><Notice tone="ok">{done}</Notice></div>}
        {list.loading ? <Loading /> : !list.data?.items.length ? <Empty>{ta(status === "suggested" && !q ? "queueEmpty" : "noMatch")}</Empty> : (
          <ul className="flex flex-col gap-3">{list.data.items.map((h) => (
            <li key={h.id} className="rounded-card-sm border border-line p-3 text-sm">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div><div className="font-medium">{hospitalName(h, lang)} {h.name_bn && lang === "en" && <span lang="bn" className="text-muted">· {h.name_bn}</span>}</div>
                  <div className="text-muted">{[h.upazila, h.district, h.division].filter(Boolean).join(", ")} · {tf(`dir.types.${h.type}`)} · {h.source} · {h.lat.toFixed(4)}, {h.lon.toFixed(4)}{h.coords_approx ? ` (${tf("dir.approx")})` : ""}</div>
                  {h.suggested_by && <div className="text-muted">{ta("suggestedBy", { name: h.suggested_by })}</div>}</div>
                <Badge tone={h.verification === "verified" ? "teal" : h.verification === "suggested" ? "amber" : "neutral"}>{ta(`st.${h.verification}`)}{h.is_active === false ? ` · ${ta("st.inactive")}` : ""}</Badge>
              </div>
              {!!h.possible_duplicates?.length && <p className="mt-2 text-xs">{ta("possibleDup")}: {h.possible_duplicates.map((d) => `${d.name_en} (${d.distance_km} km, ${d.id.slice(0, 8)})`).join("; ")}</p>}
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {h.verification !== "verified" && h.verification !== "merged" && <Button variant="outline" onClick={() => act(h.id, "review", { action: "approve" })}>{ta("approve")}</Button>}
                {h.verification === "suggested" && <Button variant="light" onClick={() => act(h.id, "review", { action: "reject" })}>{ta("reject")}</Button>}
                {h.verification !== "merged" && <Button variant="outline" aria-expanded={editing === h.id} onClick={() => { setDone(""); setEditing(editing === h.id ? "" : h.id); }}>{ta("edit")}</Button>}
                {h.verification !== "merged" && <Button variant="ghost" onClick={() => (h.is_active === false ? act(h.id, "review", { action: "activate" }) : setHide(h))}>{h.is_active === false ? ta("activate") : ta("deactivate")}</Button>}
                {h.verification !== "merged" && <>
                  <Select aria-label={ta("mergeInto")} value={mergeTo[h.id] ?? ""} onChange={(e) => setMergeTo({ ...mergeTo, [h.id]: e.target.value })} className="w-auto py-2">
                    <option value="">{ta("mergeInto")}</option>
                    {(h.possible_duplicates ?? []).map((d) => <option key={d.id} value={d.id}>{d.name_en}</option>)}
                  </Select>
                  <Button variant="light" disabled={!mergeTo[h.id]} onClick={() => act(h.id, "merge", { into: mergeTo[h.id] })}>{ta("merge")}</Button>
                </>}
              </div>
              {editing === h.id && <HospitalEdit h={h} onCancel={() => setEditing("")} onSaved={(x) => { setEditing(""); setDone(ta("editSaved", { name: hospitalName(x, lang) })); list.reload(); cov.reload(); }} />}
            </li>))}
          </ul>)}
      </Card>
      <Dialog open={!!hide} onClose={() => setHide(null)} title={hide ? ta("hideTitle", { name: hospitalName(hide, lang) }) : ""}>
        <p className="text-sm text-muted">{ta("hideText")}</p>
        <div className="mt-5 flex flex-wrap gap-2">
          <Button variant="danger" onClick={() => { const x = hide!; setHide(null); act(x.id, "review", { action: "deactivate" }); }}>{ta("deactivate")}</Button>
          <Button variant="ghost" onClick={() => setHide(null)}>{t("common:common.cancel")}</Button>
        </div>
      </Dialog>
    </div>
  );
}

/* ---------------------------------------------------------------- donations & badges */
interface AdminRecord { id: string; donor: string; type_en: string; date: string; verification: string; hospital: { name_en: string } | null; note: string }

export function AdminDonations() {
  const { ta, tf, lang } = useTa();
  const [status, setStatus] = useState("needs_review");
  const { data, loading, reload } = useApi<AdminRecord[]>(`/api/admin/donations?status=${status}`);
  const badges = useApi<{ code: string; kind: string; threshold: number; name_en: string; name_bn: string; active: boolean; awarded: number }[]>("/api/admin/badges");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [err, setErr] = useState<unknown>(null);
  async function act(id: string, action: string) {
    setErr(null);
    try { await api.post(`/api/admin/donations/${id}`, { action, note: notes[id] ?? "" }); reload(); badges.reload(); } catch (x) { setErr(x); }
  }
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold">{ta("donationsQueue")}</h2>
          <Select aria-label={ta("donations")} value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto py-2">
            {["needs_review", "verified", "pending", "self_reported", "revoked"].map((s) => <option key={s} value={s}>{tf(`donations.status.${s}`)}</option>)}</Select></div>
        <ErrorBox error={err} />
        {loading ? <Loading /> : !data?.length ? <Empty>{ta("queueEmpty")}</Empty> : (
          <ul className="flex flex-col gap-3">{data.map((r) => (
            <li key={r.id} className="rounded-card-sm border border-line p-3 text-sm">
              <div className="font-medium">{r.donor} · {r.type_en} · {r.date}</div>
              <div className="text-muted">{r.hospital?.name_en ?? "—"} {r.note && `· ${r.note}`}</div>
              <div className="mt-2 flex flex-wrap gap-2">
                <Input aria-label={ta("note")} placeholder={ta("note")} value={notes[r.id] ?? ""} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} className="flex-1 py-2" />
                {r.verification !== "verified" && r.verification !== "self_reported" && <Button variant="outline" onClick={() => act(r.id, "verify")}>{ta("verify")}</Button>}
                {r.verification !== "revoked" && <Button variant="danger" onClick={() => act(r.id, "revoke")}>{ta("revoke")}</Button>}
              </div>
            </li>))}
          </ul>)}
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">{ta("badges")}</h2>
        {!badges.data ? <Loading /> : (
          <ul className="flex flex-col gap-2">{badges.data.map((b) => (
            <li key={b.code} className="grid grid-cols-[1fr_6rem_auto] items-center gap-2 text-sm">
              <span><b>{lang === "bn" ? b.name_bn : b.name_en}</b> <span className="text-muted">({b.kind}) · {ta("awarded")}: {num(b.awarded, lang)}</span></span>
              <Input type="number" min={1} max={1000} aria-label={ta("threshold")} defaultValue={b.threshold} className="py-2"
                onBlur={async (e) => { if (Number(e.target.value) !== b.threshold) { await api.patch(`/api/admin/badges/${b.code}`, { threshold: Number(e.target.value) }).catch(setErr); badges.reload(); } }} />
              <Button variant={b.active ? "light" : "outline"} onClick={async () => { await api.patch(`/api/admin/badges/${b.code}`, { active: !b.active }).catch(setErr); badges.reload(); }}>{b.active ? "✓ " + ta("active") : ta("activate")}</Button>
            </li>))}
          </ul>)}
      </Card>
    </div>
  );
}

/* ---------------------------------------------------------------- cooldowns, rare groups, registry */
const GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];

export function AdminRules() {
  const { ta, lang } = useTa();
  const { me } = useAuth();
  const cd = useApi<{ types: { code: string; name_en: string; name_bn: string }[]; rules: { from: string; to: string; days: number }[] }>("/api/admin/cooldowns");
  const prog = useApi<{ rare_groups: string[]; platelet_groups: string }>("/api/admin/programme");
  const reg = useApi<{ total: number; by_group: Record<string, number>; by_district: Record<string, Record<string, { count: number | null; fewer_than: number | null }>>; gaps: { district: string; missing_groups: string[] }[]; min_shown: number }>("/api/admin/registry/stats");
  const [members, setMembers] = useState<{ name: string; phone: string; group: string; district: string; group_verified: boolean }[] | null>(null);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const admin = me?.role === "admin";
  const name = (code: string) => { const x = cd.data?.types.find((y) => y.code === code); return x ? (lang === "bn" ? x.name_bn : x.name_en) : code; };
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <h2 className="mb-2 font-semibold">{ta("cooldownTitle")}</h2>
        <Notice tone="warn">{ta("warning")}</Notice>
        <ErrorBox error={err} />{saved && <Notice tone="ok">✓</Notice>}
        {!cd.data ? <Loading /> : (
          <ul className="mt-3 flex flex-col gap-2">{cd.data.rules.map((r) => (
            <li key={`${r.from}-${r.to}`} className="grid grid-cols-[1fr_6rem] items-center gap-2 text-sm">
              <span>{ta("from")} <b>{name(r.from)}</b> → {name(r.to)} {ta("to")}</span>
              <Input type="number" min={0} max={730} disabled={!admin} aria-label={`${name(r.from)} → ${name(r.to)}`} defaultValue={r.days} className="py-2"
                onBlur={async (e) => { if (Number(e.target.value) !== r.days) { setSaved(false); try { await api.put("/api/admin/cooldowns", { from_type: r.from, to_type: r.to, days: Number(e.target.value) }); setSaved(true); cd.reload(); } catch (x) { setErr(x); } } }} />
            </li>))}
          </ul>)}
        <h3 className="mb-2 mt-6 font-semibold">{ta("rareGroups")}</h3>
        {prog.data && (<>
          <div className="flex flex-wrap gap-2">{GROUPS.map((g) => {
            const on = prog.data!.rare_groups.includes(g);
            return <button key={g} type="button" disabled={!admin} aria-pressed={on} onClick={async () => {
              const next = on ? prog.data!.rare_groups.filter((x) => x !== g) : [...prog.data!.rare_groups, g];
              await api.patch("/api/admin/programme", { rare_groups: next }).catch(setErr); prog.reload();
            }} className={on ? "min-h-[40px] rounded-full bg-brand-600 px-4 font-semibold text-white" : "min-h-[40px] rounded-full bg-surface px-4"}>{g}</button>;
          })}</div>
          <Field label={ta("plateletMode")}>{(id) => (
            <Select id={id} disabled={!admin} value={prog.data!.platelet_groups} onChange={async (e) => { await api.patch("/api/admin/programme", { platelet_groups: e.target.value }).catch(setErr); prog.reload(); }}>
              <option value="exact">{ta("plateletExact")}</option><option value="compatible">{ta("plateletCompatible")}</option></Select>)}</Field>
        </>)}
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">{ta("registry")}</h2>
        {!reg.data ? <Loading /> : (<>
          <p className="mb-2 text-sm">{ta("byGroup")}: {Object.entries(reg.data.by_group).map(([g, n]) => `${g} ${num(n, lang)}`).join(" · ")}</p>
          <h3 className="mb-1 text-sm font-medium">{ta("byDistrict")}</h3>
          <ul className="mb-3 max-h-40 overflow-y-auto text-sm">{Object.entries(reg.data.by_district).map(([d, gs]) => (
            <li key={d}>{d}: {Object.entries(gs).map(([g, v]) => `${g} ${v.count !== null ? num(v.count, lang) : "<" + num(v.fewer_than!, lang)}`).join(", ")}</li>))}</ul>
          <h3 className="mb-1 text-sm font-medium">{ta("gaps")} ({num(reg.data.gaps.length, lang)})</h3>
          <p className="max-h-32 overflow-y-auto text-xs text-muted">{reg.data.gaps.slice(0, 64).map((g) => `${g.district}: ${g.missing_groups.join(" ")}`).join(" · ")}</p>
          {admin && (
            <div className="mt-4 flex flex-col gap-2">
              <Field label={ta("reasonPrompt")}>{(id) => <Input id={id} value={reason} minLength={5} onChange={(e) => setReason(e.target.value)} />}</Field>
              <Button variant="outline" disabled={reason.trim().length < 5} className="self-start" onClick={async () => {
                try { setMembers(await api.get(`/api/admin/registry/members?reason=${encodeURIComponent(reason)}`)); } catch (x) { setErr(x); } }}>{ta("membersBtn")}</Button>
              {members && (members.length === 0 ? <Empty>—</Empty> : (
                <ul className="text-sm">{members.map((m, i) => <li key={i}>{m.name} · {m.group} · {m.district || "?"} · {m.phone} {m.group_verified ? "✓" : "?"}</li>)}</ul>))}
            </div>)}
        </>)}
      </Card>
    </div>
  );
}

/* ---------------------------------------------------------------- plans */
interface AdminPlan { id: string; requester: string; blood_group: string; units: number; interval_days: number; status: string; hospital: string; members: number; flags: string[]; created_at: string; health: { min_pool: number; too_small: boolean } }

export function AdminPlans() {
  const { ta, tf, lang } = useTa();
  const { me } = useAuth();
  const { data, loading, reload } = useApi<{ stats: Record<string, number>; items: AdminPlan[] }>("/api/admin/plans");
  const [err, setErr] = useState<unknown>(null);
  if (loading) return <Loading />;
  return (
    <Card>
      <p className="mb-3 flex flex-wrap gap-2">{Object.entries(data?.stats ?? {}).map(([s, n]) => <Badge key={s}>{tf(`plans.status.${s}`)}: {num(n, lang)}</Badge>)}</p>
      <ErrorBox error={err} />
      {!data?.items.length ? <Empty>{tf("plans.empty")}</Empty> : (
        <ul className="flex flex-col gap-3">{data.items.map((p) => (
          <li key={p.id} className="rounded-card-sm border border-line p-3 text-sm">
            <div className="flex flex-wrap justify-between gap-2"><span className="font-medium">{p.requester} · {p.blood_group} × {num(p.units, lang)} / {num(p.interval_days, lang)}d · {p.hospital}</span>
              <Badge tone={p.status === "active" ? "green" : "neutral"}>{tf(`plans.status.${p.status}`)}</Badge></div>
            <div className="text-muted">{ta("health")}: {num(p.members, lang)} / {num(p.health.min_pool, lang)} · {dateTime(p.created_at, lang)}</div>
            {p.flags.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{p.flags.map((f) => <Badge key={f} tone="amber">{f}</Badge>)}</div>}
            {me?.role === "admin" && (
              <Button className="mt-2" variant={p.status === "suspended" ? "outline" : "danger"} onClick={async () => {
                const note = window.prompt(ta("note")) ?? "";
                if (note.trim().length < 3) return;
                try { await api.post(`/api/admin/plans/${p.id}`, { action: p.status === "suspended" ? "reactivate" : "suspend", note }); reload(); } catch (x) { setErr(x); }
              }}>{p.status === "suspended" ? ta("reactivate") : ta("suspend")}</Button>)}
          </li>))}
        </ul>)}
    </Card>
  );
}

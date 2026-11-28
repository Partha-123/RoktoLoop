import { useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { bags, dateOnly, num } from "../lib/format";
import type { Lang, Progress } from "../lib/types";
import { Badge, Button, Card, cx, Dialog, ErrorBox, Notice } from "./ui";

export interface Viewer {
  is_requester: boolean; can_contribute: boolean; reason: string | null; can_verify: boolean; alert_id: string | null;
  next_eligible?: string | null; days_left?: number;
  contribution: { id: string; units: number; status: string; actions: string[] } | null;
}

/** Donor side of a request: choose how many bags, commit, manage own commitment. */
export default function ContributionPanel({ requestId, progress, viewer, onChange }: {
  requestId: string; progress: Progress; viewer: Viewer; onChange: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { me, meta } = useAuth();
  const maxUnits = meta?.max_units_per_contribution ?? 2;
  const choices = Array.from({ length: Math.max(1, Math.min(maxUnits, progress.open_capacity || 1)) }, (_, i) => i + 1);
  const [units, setUnits] = useState(1);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [adjust, setAdjust] = useState<number | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const tc = (k: string, o?: Record<string, unknown>) => t(`contribution:${k}`, o);

  async function commit(u: number, allowAdjust = false) {
    setBusy(true); setErr(null);
    try {
      await api.post(`/api/requests/${requestId}/contributions`, { units: u, allow_adjust: allowAdjust });
      setAdjust(null); onChange();
    } catch (e) {
      if (e instanceof ApiError && e.code === "CONTRIB_EXCEEDS_REMAINING") setAdjust(Number(e.data.available));
      else setErr(e);
      onChange(); // someone else may have committed meanwhile: refresh totals
    } finally { setBusy(false); }
  }
  async function act(path: string, body: unknown) {
    setBusy(true); setErr(null);
    try { await api.post(path, body); onChange(); } catch (e) { setErr(e); } finally { setBusy(false); }
  }

  const mine = viewer.contribution;
  const header = (
    <dl className="grid grid-cols-3 gap-2 text-center">
      {([["needed", progress.required], ["confirmed", progress.confirmed], ["remaining", progress.remaining]] as const).map(([k, v]) => (
        <div key={k} className="rounded-card-sm bg-surface px-2 py-3">
          <dt className="text-xs text-muted">{tc(`short.${k}`)}</dt>
          <dd className={cx("text-2xl font-semibold", k === "remaining" && "text-brand-700")}>{num(v, lang)}</dd>
        </div>
      ))}
    </dl>
  );

  // ---------------------------------------------------------- existing commitment
  if (mine && (mine.status === "pending" || mine.status === "confirmed")) {
    return (
      <Card>
        <h2 className="mb-3 text-lg font-semibold">{t("detail.yourContribution")}</h2>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <span className="text-2xl font-semibold">{bags(mine.units, lang)}</span>
          <Badge tone={mine.status === "confirmed" ? "green" : "amber"}>{tc(`status.${mine.status}`)}</Badge>
        </div>
        {mine.status === "pending" && <p className="mb-4 text-sm text-muted">{t("dash.pendingNote")}</p>}
        <ErrorBox error={err} />
        <div className="mt-3 flex flex-wrap gap-2">
          {mine.status === "pending" && mine.units > 1 &&
            <Button variant="outline" loading={busy} onClick={async () => { setBusy(true); try { await api.patch(`/api/contributions/${mine.id}`, { units: 1 }); onChange(); } catch (e) { setErr(e); } finally { setBusy(false); } }}>
              {tc("actions.changeUnits")}: {num(1, lang)}
            </Button>}
          <Button variant="danger" onClick={() => setConfirmCancel(true)}>{tc("actions.cancel")}</Button>
        </div>
        <Dialog open={confirmCancel} onClose={() => setConfirmCancel(false)} title={tc("actions.cancel")}>
          <p className="mb-5 text-sm text-muted">{t("dash.cancelCommitConfirm")}</p>
          <div className="flex justify-end gap-2">
            <Button variant="light" onClick={() => setConfirmCancel(false)}>{t("common.back")}</Button>
            <Button variant="danger" loading={busy} onClick={async () => { await act(`/api/contributions/${mine.id}/status`, { to: "cancelled", as_role: "donor" }); setConfirmCancel(false); }}>{tc("actions.cancel")}</Button>
          </div>
        </Dialog>
      </Card>
    );
  }

  // ---------------------------------------------------------- cannot contribute
  if (!viewer.can_contribute) {
    const reason = viewer.reason ?? "AUTH_REQUIRED";
    return (
      <Card>
        <h2 className="mb-3 text-lg font-semibold">{t("detail.help")}</h2>
        {header}
        <p className="mt-4 text-sm text-muted">
          {progress.status === "fulfilled" ? tc("fulfilled")
            : reason === "CONTRIB_DONOR_IN_COOLDOWN" && viewer.next_eligible
              ? t("features:reason.CONTRIB_DONOR_IN_COOLDOWN", { date: dateOnly(`${viewer.next_eligible}T06:00:00Z`, i18n.language as "bn" | "en") })
              : t(`detail.reason.${reason}`, { defaultValue: t("common.error") })}
        </p>
        {!me && <Link className="mt-3 inline-block font-medium text-brand-700 underline" to={`/login?next=/requests/${requestId}`}>{t("nav.login")}</Link>}
        {me && (reason === "CONTRIB_PRODUCT_NOT_OPTED_IN" || reason === "CONTRIB_DONOR_IN_COOLDOWN") && <Link className="mt-3 inline-block font-medium text-brand-700 underline" to="/dashboard">{t("features:elig.title")}</Link>}
        {me && reason === "CONTRIB_NO_DONOR_PROFILE" && <Link className="mt-3 inline-block font-medium text-brand-700 underline" to="/donor/profile">{t("dash.becomeDonor")}</Link>}
      </Card>
    );
  }

  // ---------------------------------------------------------- choose & commit
  const after = Math.max(0, progress.open_capacity - units);
  return (
    <Card className="border-brand-600/30">
      <h2 className="mb-3 text-lg font-semibold">{t("detail.help")}</h2>
      {header}
      <fieldset className="mt-5">
        <legend className="mb-2 font-medium">{tc("selectContribution")}</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {choices.map((u) => (
            <label key={u} className={cx("flex min-h-[56px] cursor-pointer items-center gap-3 rounded-control border px-4 py-3",
              units === u ? "border-brand-600 bg-brand-50" : "border-line hover:border-ink/30")}>
              <input type="radio" name="units" checked={units === u} onChange={() => setUnits(u)} className="h-5 w-5 accent-brand-600" />
              <span className="text-sm font-medium">{u === 1 ? tc("oneBag") : u === 2 ? tc("twoBags") : bags(u, lang)}</span>
            </label>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted">{tc("oneBagRule")}</p>
      </fieldset>
      <p className="mt-4 text-sm font-medium" aria-live="polite">
        {after === 0 ? tc("willComplete") : tc("willLeave", { count: num(after, lang) })}
      </p>
      <ErrorBox error={err} />
      <div className="mt-4 flex flex-wrap gap-2">
        <Button loading={busy} onClick={() => commit(units)} className="w-full sm:w-auto">{tc("confirm")}</Button>
        {viewer.alert_id && <>
          <Button variant="outline" onClick={async () => { await act(`/api/alerts/${viewer.alert_id}/respond`, { response: "interested" }); setSaid("interested"); }}>{t("detail.interested")}</Button>
          <Button variant="ghost" onClick={async () => { await act(`/api/alerts/${viewer.alert_id}/respond`, { response: "unavailable" }); setSaid("unavailable"); }}>{t("detail.unavailable")}</Button>
        </>}
      </div>
      {said && <div className="mt-3"><Notice tone="ok">{t("detail.respondedThanks")}</Notice></div>}
      <Dialog open={adjust !== null} onClose={() => setAdjust(null)} title={tc("confirm")}>
        <p className="mb-5">{adjust ? tc("adjustPrompt", { available: num(adjust, lang) }) : tc("fullyCommitted")}</p>
        <div className="flex justify-end gap-2">
          <Button variant="light" onClick={() => setAdjust(null)}>{t("common.cancel")}</Button>
          {!!adjust && <Button loading={busy} onClick={() => commit(adjust, true)}>{tc("adjustYes", { available: num(adjust, lang) })}</Button>}
        </div>
      </Dialog>
    </Card>
  );
}

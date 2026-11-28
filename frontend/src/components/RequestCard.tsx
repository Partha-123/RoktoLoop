import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { dateTime, hospitalName, num, timeLeft } from "../lib/format";
import type { Lang, RequestT } from "../lib/types";
import { BagProgress, Badge, GroupBadge } from "./ui";

export function UrgencyBadge({ u }: { u: string }) {
  const { t } = useTranslation();
  return <Badge tone={u === "critical" ? "red" : u === "urgent" ? "amber" : "neutral"}>{t(`urgency.${u}`)}</Badge>;
}

export default function RequestCard({ r }: { r: RequestT }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  return (
    <li className="rounded-card border border-line bg-white p-5 transition hover:border-ink/20">
      <Link to={`/requests/${r.id}`} className="flex flex-col gap-4">
        <div className="flex items-start gap-4">
          <GroupBadge group={r.blood_group} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2"><UrgencyBadge u={r.urgency} />{r.verified && <Badge tone="teal">✓ {t("common.verified")}</Badge>}</div>
            <h3 className="mt-1 truncate font-semibold">{hospitalName(r.hospital, lang)}</h3>
            <p className="text-sm text-muted">{[r.hospital.area, r.hospital.district].filter(Boolean).join(", ")}</p>
          </div>
        </div>
        <p className="text-sm font-medium">{t("requests.needBags", { remaining: num(r.remaining_units, lang), required: num(r.required_units, lang) })}</p>
        <BagProgress required={r.required_units} confirmed={r.confirmed_units} pending={r.pending_units} lang={lang} />
        <div className="flex flex-wrap justify-between gap-2 text-xs text-muted">
          <span>{t("requests.deadline")}: {dateTime(r.deadline, lang)}</span>
          <span className="font-medium text-brand-700">{timeLeft(r.deadline, lang)}</span>
        </div>
      </Link>
    </li>
  );
}

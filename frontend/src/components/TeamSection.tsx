import { useTranslation } from "react-i18next";
import { TEAM, type SocialKind, type TeamMember } from "../lib/team";
import { cx, Shell } from "./ui";

/* 24px icons, drawn inline so no icon package is needed. */
const SOCIAL: { kind: SocialKind; hover: string; path: string; outline?: boolean }[] = [
  { kind: "github", hover: "hover:text-[#181717]", path: "M12 .3a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2c-3.3.7-4-1.6-4-1.6-.6-1.4-1.4-1.8-1.4-1.8-1-.7.1-.7.1-.7 1.2 0 1.9 1.2 1.9 1.2 1 1.8 2.8 1.3 3.5 1 0-.8.4-1.3.7-1.6-2.7-.3-5.5-1.3-5.5-6 0-1.2.5-2.3 1.3-3.1-.2-.4-.6-1.6 0-3.2 0 0 1-.3 3.4 1.2a11.5 11.5 0 0 1 6 0c2.3-1.5 3.3-1.2 3.3-1.2.6 1.6.2 2.8 0 3.2.9.8 1.3 1.9 1.3 3.2 0 4.6-2.8 5.6-5.5 5.9.5.4.9 1 .9 2.2v3.3c0 .3.1.7.8.6A12 12 0 0 0 12 .3" },
  { kind: "linkedin", hover: "hover:text-[#0A66C2]", path: "M20.45 20.45h-3.56v-5.57c0-1.33-.02-3.04-1.85-3.04-1.85 0-2.14 1.45-2.14 2.94v5.67H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 1 1 0-4.12 2.06 2.06 0 0 1 0 4.12zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77C.79 0 0 .77 0 1.73v20.54C0 23.23.79 24 1.77 24h20.45c.98 0 1.78-.77 1.78-1.73V1.73C24 .77 23.2 0 22.22 0z" },
  { kind: "email", hover: "hover:text-brand-600", outline: true, path: "M4 4.5h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2zM2.5 7l9.5 6.5L21.5 7" },
  { kind: "instagram", hover: "hover:text-[#C13584]", outline: true, path: "M7 2h10a5 5 0 0 1 5 5v10a5 5 0 0 1-5 5H7a5 5 0 0 1-5-5V7a5 5 0 0 1 5-5zM12 7.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM17.5 6.5h.01" },
];

function MemberCard({ m }: { m: TeamMember }) {
  const { t } = useTranslation();
  return (
    <li className="flex w-full max-w-sm flex-col items-center rounded-card bg-white px-5 pb-5 pt-8 text-center shadow-[0_4px_20px_rgba(11,11,16,0.08)] sm:w-[calc(50%-0.75rem)] lg:w-[calc((100%-3rem)/3)]">
      <img src={m.photo} alt={t("about.photoOf", { name: m.name })} width={400} height={400} loading="lazy" decoding="async"
        className="h-36 w-36 shrink-0 rounded-full border-[3px] border-brand-100 bg-surface object-cover sm:h-40 sm:w-40" />
      <h3 className="mt-6 text-xl font-semibold tracking-tight">{m.name}</h3>
      <p className="mt-3 text-sm font-medium text-ink/80">{t(m.university)}</p>
      <p className="mb-5 mt-1 text-sm text-muted">{t(m.degree)}</p>
      <ul className="mt-auto flex items-center justify-center gap-1 pt-1">
        {SOCIAL.filter((s) => m.socialLinks[s.kind]).map((s) => {
          const mail = s.kind === "email";
          const label = t(`about.social.${s.kind}`);
          return (
            <li key={s.kind}>
              <a href={(mail ? "mailto:" : "") + m.socialLinks[s.kind]} {...(mail ? {} : { target: "_blank", rel: "noopener noreferrer" })}
                title={label} aria-label={t(mail ? "about.socialLabel" : "about.socialLabelNewTab", { name: m.name, site: label })}
                className={cx("grid h-11 w-11 place-items-center rounded-full text-muted transition duration-150 hover:bg-surface motion-safe:hover:scale-110", s.hover)}>
                <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden
                  {...(s.outline ? { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const } : { fill: "currentColor" })}>
                  <path d={s.path} />
                </svg>
              </a>
            </li>
          );
        })}
      </ul>
    </li>
  );
}

export function TeamSection() {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="team-title" className="-mb-16 mt-14 bg-surface pb-32 pt-14">
      <Shell className="max-w-6xl">
        <h2 id="team-title" className="mb-10 text-center text-3xl font-semibold tracking-tight text-brand-600 sm:text-4xl">{t("about.teamTitle")}</h2>
        <ul className="flex flex-wrap justify-center gap-6">{TEAM.map((m) => <MemberCard key={m.name} m={m} />)}</ul>
      </Shell>
    </section>
  );
}

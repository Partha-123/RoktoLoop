import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useApi } from "../lib/useApi";
import { num } from "../lib/format";
import type { Lang } from "../lib/types";
import { Card, Eyebrow, LinkButton, LogoMark, PageHeader, Shell } from "../components/ui";

interface Stats { donors: number; hospitals: number; open_requests: number; bags_confirmed: number; demo_mode: boolean }

export function Home() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const { data: stats } = useApi<Stats>("/api/stats");
  const steps = ["s1", "s2", "s3", "s4"];
  const feats = ["f1", "f2", "f3", "f4", "f5", "f6"];
  return (
    <>
      {/* Hero: template's headline + pills, without the loader/brush effect */}
      <section className="relative overflow-hidden rounded-b-[2rem] bg-gradient-to-b from-brand-50 via-white to-white">
        <div aria-hidden className="pointer-events-none absolute -right-24 -top-24 opacity-[0.07]"><LogoMark className="h-[28rem] w-[28rem]" /></div>
        <Shell className="relative grid gap-10 py-14 sm:py-20 lg:grid-cols-12 lg:items-center">
          <div className="flex flex-col gap-6 lg:col-span-7">
            <Eyebrow>{t("home.eyebrow")}</Eyebrow>
            <h1 className="max-w-[18ch] text-4xl font-semibold leading-[1.05] tracking-tight sm:text-5xl lg:text-6xl">
              <span className="block">{t("home.title1")}</span><span className="block">{t("home.title2")}</span>
              <span className="block text-brand-600">{t("home.title3")}</span>
            </h1>
            <p className="max-w-xl text-lg text-muted">{t("home.lead")}</p>
            <div className="flex flex-wrap gap-3">
              <LinkButton to="/requests/new" arrow className="px-6 py-3 text-base">{t("home.ctaNeed")}</LinkButton>
              <LinkButton to="/register" variant="outline" className="px-6 py-3 text-base">{t("home.ctaDonate")}</LinkButton>
            </div>
            <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-ink/70">
              {["trust1", "trust2", "trust3"].map((k) => <li key={k} className="inline-flex items-center gap-2"><span className="text-trust-600" aria-hidden>✓</span>{t(`home.${k}`)}</li>)}
            </ul>
          </div>
          <div className="lg:col-span-5">
            <Card className="bg-white/80 shadow-sm backdrop-blur">
              <p className="mb-3 text-xs font-medium uppercase tracking-wide text-muted">{t("create.textLabel")}</p>
              <p lang="bn" className="rounded-card-sm bg-surface p-4 font-bn leading-relaxed">“আগামীকাল সকাল ১০টার মধ্যে সাভারের এনাম মেডিকেলে ২ ব্যাগ A+ রক্ত লাগবে।”</p>
              <div className="my-3 text-center text-muted" aria-hidden>↓</div>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                {[["bloodGroup", "A+"], ["create.units", num(2, lang)], ["create.hospital", lang === "bn" ? "এনাম মেডিকেল" : "Enam Medical"], ["create.field_deadline", lang === "bn" ? "আগামীকাল ১০:০০" : "Tomorrow 10:00"]].map(([k, v]) => (
                  <div key={k} className="rounded-card-sm border border-line px-3 py-2"><dt className="text-xs text-muted">{t(k)}</dt><dd className="font-semibold">{v}</dd></div>
                ))}
              </dl>
            </Card>
          </div>
        </Shell>
      </section>

      {/* Steps band (template's "We / Build / → / Better" pills, repurposed) */}
      <section aria-label={t("home.stepsTitle")}>
        <Shell className="py-10">
          <ol className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {steps.map((s, i) => (
              <li key={s} className={["bg-surface text-ink", "bg-gradient-to-br from-brand-500 to-brand-700 text-white", "bg-ink text-white", "bg-trust-50 text-trust-700"][i] + " grid h-24 place-items-center rounded-full text-xl font-semibold sm:h-32 sm:text-2xl"}>
                <span><span className="mr-2 text-sm opacity-60">{num(i + 1, lang)}</span>{t(`home.${s}`)}</span>
              </li>
            ))}
          </ol>
        </Shell>
      </section>

      <section>
        <Shell className="py-12">
          <Eyebrow>{t("home.featuresEyebrow")}</Eyebrow>
          <h2 className="mb-10 mt-3 max-w-[22ch] text-3xl font-semibold tracking-tight sm:text-4xl">{t("home.featuresTitle")}</h2>
          <ul className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {feats.map((f, i) => (
              <li key={f} className="flex flex-col gap-3 rounded-card border border-line p-6">
                <span className="text-sm font-medium text-ink/40">{num(`0${i + 1}`, lang)}</span>
                <h3 className="text-xl font-semibold">{t(`home.${f}t`)}</h3>
                <p className="text-muted">{t(`home.${f}d`)}</p>
              </li>
            ))}
          </ul>
        </Shell>
      </section>

      {/* Stats panel: real database counts, never invented */}
      <section>
        <Shell className="pb-6">
          <div className="rounded-[2rem] bg-ink px-6 py-12 text-white sm:px-12">
            <Eyebrow light>{t("home.statsEyebrow")}</Eyebrow>
            <h2 className="mt-3 max-w-[22ch] text-3xl font-medium tracking-tight">{t("home.statsTitle")}</h2>
            <dl className="mt-10 grid grid-cols-2 gap-8 lg:grid-cols-4">
              {([["statDonors", stats?.donors], ["statHospitals", stats?.hospitals], ["statOpen", stats?.open_requests], ["statBags", stats?.bags_confirmed]] as const).map(([k, v]) => (
                <div key={k}><dd className="text-4xl font-semibold tracking-tight sm:text-5xl">{v === undefined ? "—" : num(v, lang)}</dd><dt className="mt-2 text-sm text-white/55">{t(`home.${k}`)}</dt></div>
              ))}
            </dl>
            {stats?.demo_mode && <p className="mt-8 text-xs text-hope">{t("home.statsDemo")}</p>}
          </div>
        </Shell>
      </section>
    </>
  );
}

export function HowItWorks() {
  const { t } = useTranslation();
  return (
    <Shell className="py-10">
      <PageHeader title={t("how.title")} lead={t("how.lead")} />
      <ol className="grid gap-4 md:grid-cols-2">
        {["r1", "r2", "r3", "r4"].map((k) => <li key={k}><Card className="h-full"><h2 className="mb-2 text-lg font-semibold">{t(`how.${k}t`)}</h2><p className="text-muted">{t(`how.${k}d`)}</p></Card></li>)}
      </ol>
      <Card className="mt-6 bg-surface"><h2 className="mb-2 text-lg font-semibold">{t("how.qdpaTitle")}</h2><p className="text-muted">{t("how.qdpaText")}</p></Card>
      <div className="mt-8"><LinkButton to="/requests/new" arrow>{t("home.ctaNeed")}</LinkButton></div>
    </Shell>
  );
}

const COMPAT: [string, string][] = [["O−", "O−"], ["O+", "O+, O−"], ["A−", "A−, O−"], ["A+", "A+, A−, O+, O−"], ["B−", "B−, O−"], ["B+", "B+, B−, O+, O−"], ["AB−", "AB−, A−, B−, O−"], ["AB+", "All groups"]];

export function DonateInfo() {
  const { t, i18n } = useTranslation();
  const list = (title: string, keys: string[]) => (
    <Card><h2 className="mb-3 text-lg font-semibold">{t(title)}</h2><ul className="flex flex-col gap-2">{keys.map((k) => <li key={k} className="flex gap-2"><span className="text-brand-600" aria-hidden>•</span>{t(k)}</li>)}</ul></Card>
  );
  return (
    <Shell className="py-10">
      <PageHeader title={t("info.title")} lead={t("info.lead")} />
      <div className="grid gap-4 md:grid-cols-3">
        {list("info.whoTitle", ["info.who1", "info.who2", "info.who3"])}
        {list("info.beforeTitle", ["info.before1", "info.before2", "info.before3"])}
        {list("info.afterTitle", ["info.after1", "info.after2", "info.after3"])}
      </div>
      <div className="mt-4 rounded-card-sm border border-hope/40 bg-hope/10 px-4 py-3 text-sm">{t("info.oneBag")}</div>
      <Card className="mt-6">
        <h2 className="mb-3 text-lg font-semibold">{t("info.compatTitle")}</h2>
        <table className="w-full text-left text-sm">
          <thead><tr className="border-b border-line"><th className="py-2 pr-4">{t("info.recipient")}</th><th className="py-2">{t("info.donors")}</th></tr></thead>
          <tbody>{COMPAT.map(([r, d]) => <tr key={r} className="border-b border-line last:border-0"><td className="py-2 pr-4 font-semibold">{r}</td><td className="py-2">{d === "All groups" && i18n.language === "bn" ? "সব গ্রুপ" : d}</td></tr>)}</tbody>
        </table>
      </Card>
      <p className="mt-4 text-sm text-muted">{t("info.disclaimer")}</p>
    </Shell>
  );
}

export function Faq() {
  const { t } = useTranslation();
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t("faq.title")} />
      <div className="flex flex-col gap-3">
        {[1, 2, 3, 4, 5, 6].map((i) => (
          <details key={i} className="group rounded-card-sm border border-line bg-white p-4 open:bg-surface/50">
            <summary className="flex min-h-[32px] cursor-pointer list-none items-center justify-between gap-4 font-medium">{t(`faq.q${i}`)}<span aria-hidden className="transition group-open:rotate-45">+</span></summary>
            <p className="mt-3 text-muted">{t(`faq.a${i}`)}</p>
          </details>
        ))}
      </div>
    </Shell>
  );
}

export function About() {
  const { t } = useTranslation();
  const team = [["Pabitro Chandra Shil", "232-35-467"], ["Prachurjo Sarker Kabbyo", "232-35-111"], ["Partha Chandra Sarker", "232-35-276"]];
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t("about.title")} lead={t("about.lead")} />
      <div className="flex flex-col gap-4 text-lg leading-relaxed text-ink/80"><p>{t("about.p1")}</p><p>{t("about.p2")}</p></div>
      <Card className="mt-8"><h2 className="mb-2 font-semibold">{t("about.honest")}</h2><p className="text-muted">{t("about.honestText")}</p></Card>
      <h2 className="mb-3 mt-8 text-lg font-semibold">{t("about.teamTitle")}</h2>
      <ul className="grid gap-3 sm:grid-cols-3">{team.map(([n, id]) => <li key={id} className="rounded-card-sm border border-line p-4"><div className="font-medium">{n}</div><div className="text-sm text-muted">{id}</div></li>)}</ul>
    </Shell>
  );
}

export function Contact() {
  const { t } = useTranslation();
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t("contact.title")} lead={t("contact.lead")} />
      <div className="mb-4 rounded-card-sm bg-brand-600 px-5 py-4 text-lg font-semibold text-white">{t("contact.emergency")}</div>
      <Card><p className="text-muted">{t("contact.report")}</p></Card>
      <p className="mt-4"><Link className="font-medium text-brand-600 underline" to="/faq">{t("faq.title")}</Link></p>
    </Shell>
  );
}

export function Legal({ kind }: { kind: "privacy" | "terms" }) {
  const { t } = useTranslation();
  return (
    <Shell className="max-w-3xl py-10">
      <PageHeader title={t(`${kind}.title`)} lead={kind === "privacy" ? t("privacy.updated") : undefined} />
      <p className="text-lg leading-relaxed text-ink/80">{t(`${kind}.body`)}</p>
    </Shell>
  );
}

export function NotFound() {
  const { t } = useTranslation();
  return (
    <Shell className="py-20 text-center">
      <LogoMark className="mx-auto mb-6 h-16 w-16" />
      <h1 className="text-3xl font-semibold">{t("notFound.title")}</h1>
      <p className="mt-2 text-muted">{t("notFound.text")}</p>
      <div className="mt-6"><LinkButton to="/">{t("notFound.home")}</LinkButton></div>
    </Shell>
  );
}

import { useTranslation } from "react-i18next";
import { useAuth } from "../lib/auth";
import type { Lang } from "../lib/types";
import { cx } from "./ui";

export function LangSwitch({ dark }: { dark?: boolean }) {
  const { i18n, t } = useTranslation();
  const { setLang } = useAuth();
  const cur = i18n.language as Lang;
  return (
    <div role="group" aria-label={t("lang.label")} className={cx("inline-flex rounded-full p-1 text-sm", dark ? "bg-white/10" : "bg-surface")}>
      {(["bn", "en"] as Lang[]).map((l) => (
        <button key={l} onClick={() => setLang(l)} aria-pressed={cur === l} lang={l}
          className={cx("min-h-[36px] rounded-full px-3 font-medium transition",
            cur === l ? (dark ? "bg-white text-ink" : "bg-white text-ink shadow-sm") : dark ? "text-white/70" : "text-ink/60")}>
          {l === "bn" ? "বাংলা" : "English"}
        </button>
      ))}
    </div>
  );
}

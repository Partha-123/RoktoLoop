import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import bnCommon from "./bn/common.json";
import enCommon from "./en/common.json";
import bnContribution from "./bn/contribution.json";
import enContribution from "./en/contribution.json";
import bnReasons from "./bn/reasons.json";
import enReasons from "./en/reasons.json";
import bnFeatures from "./bn/features.json";
import enFeatures from "./en/features.json";
import bnPlaces from "./bn/places.json";
import enPlaces from "./en/places.json";
import type { Lang } from "../lib/types";

const KEY = "rl_lang";
export function savedLang(): Lang {
  try {
    const v = localStorage.getItem(KEY);
    if (v === "bn" || v === "en") return v;
  } catch { /* storage unavailable */ }
  return "bn"; // Bangla first
}
export function rememberLang(l: Lang) {
  try { localStorage.setItem(KEY, l); } catch { /* ignore */ }
  document.documentElement.lang = l;
}

i18n.use(initReactI18next).init({
  resources: {
    bn: { common: bnCommon, contribution: bnContribution, reasons: bnReasons, features: bnFeatures, places: bnPlaces },
    en: { common: enCommon, contribution: enContribution, reasons: enReasons, features: enFeatures, places: enPlaces },
  },
  lng: savedLang(),
  fallbackLng: "en",
  defaultNS: "common",
  interpolation: { escapeValue: false }, // React escapes
  returnNull: false,
});
document.documentElement.lang = i18n.language;
export default i18n;

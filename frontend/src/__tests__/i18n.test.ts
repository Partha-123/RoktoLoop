import bn from "../i18n/bn/common.json";
import en from "../i18n/en/common.json";
import bnC from "../i18n/bn/contribution.json";
import enC from "../i18n/en/contribution.json";
import bnF from "../i18n/bn/features.json";
import enF from "../i18n/en/features.json";
import bnP from "../i18n/bn/places.json";
import enP from "../i18n/en/places.json";
import qdpaSrc from "../../../backend/roktoloop_core/qdpa.py?raw";
import enR from "../i18n/en/reasons.json";
import bnR from "../i18n/bn/reasons.json";
import { bags, dhakaInputToIso, dhakaLocalInput, toBnDigits } from "../lib/format";

const keys = (o: Record<string, unknown>, p = ""): string[] =>
  Object.entries(o).flatMap(([k, v]) => (v && typeof v === "object" ? keys(v as Record<string, unknown>, `${p}${k}.`) : [`${p}${k}`]));
const get = (o: Record<string, unknown>, k: string) => k.split(".").reduce<unknown>((a, x) => (a as Record<string, unknown>)[x], o) as string;
const vars = (s: string) => (s.match(/{{\w+}}/g) ?? []).sort().join(",");

describe("translations", () => {
  it("bn and en have the same keys and placeholders", () => {
    for (const [a, b] of [[en, bn], [enC, bnC], [enF, bnF], [enP, bnP]] as const) {
      expect(keys(b)).toEqual(keys(a));
      for (const k of keys(a)) expect(vars(get(b, k))).toBe(vars(get(a, k)));
    }
  });
  it("no empty strings", () => { for (const o of [bn, bnF, bnP]) for (const k of keys(o)) expect(get(o, k).trim().length).toBeGreaterThan(0); });
});

describe("format", () => {
  it("bangla digits and bags", () => {
    expect(toBnDigits(2026)).toBe("২০২৬");
    expect(bags(2, "bn")).toBe("২ ব্যাগ");
    expect(bags(1, "en")).toBe("1 bag");
  });
  it("dhaka datetime round trip", () => {
    const iso = "2026-11-26T04:00:00.000Z"; // 10:00 in Dhaka
    expect(dhakaLocalInput(new Date(iso))).toBe("2026-11-26T10:00");
    expect(dhakaInputToIso("2026-11-26T10:00")).toBe(iso);
  });
});

describe("QDPA reason codes", () => {
  it("every reason code the backend can emit has bn and en text", () => {
    const exhausted = [...qdpaSrc.matchAll(/_exhausted\([^)]*"([A-Z_]+)"\)/g)].map((m) => m[1]);
    const codes = new Set([...[...qdpaSrc.matchAll(/reason="([A-Z_]+)"/g)].map((m) => m[1]), ...exhausted,
      ...exhausted.map((c) => `${c}_WAITING_PENDING`)]);
    expect(codes.size).toBeGreaterThan(5);
    for (const c of codes) {
      expect((enR as Record<string, string>)[c], c).toBeTruthy();
      expect((bnR as Record<string, string>)[c], c).toBeTruthy();
    }
  });
});

describe("interpolation with replace", () => {
  it("keeps every variable when Bangla digits are substituted", async () => {
    const { default: i18n } = await import("../i18n");
    await i18n.changeLanguage("en");
    expect(i18n.t("find.exact", { count: 11, replace: { count: "11", group: "O-" } })).toContain("O-");
  });
});

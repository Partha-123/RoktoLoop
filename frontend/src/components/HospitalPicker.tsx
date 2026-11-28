import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api";
import { hospitalName } from "../lib/format";
import type { HospitalT, Lang } from "../lib/types";
import { Badge, cx, Input } from "./ui";

/** Accessible search-and-pick list (no free text: requests must point at a known hospital). */
export default function HospitalPicker({ value, onChange, id, invalid }: { value: string; onChange: (h: HospitalT | null) => void; id?: string; invalid?: boolean }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language as Lang;
  const [q, setQ] = useState("");
  const [list, setList] = useState<HospitalT[]>([]);
  const [selected, setSelected] = useState<HospitalT | null>(null);

  useEffect(() => {
    if (value && selected?.id !== value) api.get<HospitalT>(`/api/hospitals/${value}`).then(setSelected).catch(() => setSelected(null));
    if (!value) setSelected(null);
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const h = setTimeout(() => api.get<HospitalT[]>(`/api/hospitals?limit=12&q=${encodeURIComponent(q)}`).then(setList).catch(() => setList([])), 200);
    return () => clearTimeout(h);
  }, [q]);

  if (selected) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-control border border-brand-600/40 bg-brand-50 px-4 py-3">
        <div><div className="font-medium">{hospitalName(selected, lang)}</div><div className="text-xs text-muted">{[selected.area, selected.district].filter(Boolean).join(", ")}</div></div>
        <button type="button" className="text-sm font-medium underline" onClick={() => { setSelected(null); onChange(null); }}>{t("common.edit")}</button>
      </div>
    );
  }
  return (
    <div>
      <Input id={id} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("create.searchHospital")} aria-invalid={invalid} autoComplete="off" />
      <ul className="mt-2 max-h-64 overflow-y-auto rounded-control border border-line" aria-label={t("create.hospital")}>
        {list.length === 0 && <li className="px-4 py-3 text-sm text-muted">{t("hospitals.empty")}</li>}
        {list.map((h) => (
          <li key={h.id}>
            <button type="button" onClick={() => { setSelected(h); onChange(h); }}
              aria-label={[hospitalName(h, lang), h.area, h.district].filter(Boolean).join(", ")}
              className={cx("flex w-full items-center justify-between gap-2 border-b border-line px-4 py-3 text-left last:border-0 hover:bg-surface")}>
              <span><span className="block text-sm font-medium">{hospitalName(h, lang)}</span><span className="text-xs text-muted">{[h.area, h.district].filter(Boolean).join(", ")}</span></span>
              {h.verified && <Badge tone="teal">{t("common.verified")}</Badge>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

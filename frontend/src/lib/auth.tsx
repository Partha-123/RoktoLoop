import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "./api";
import type { Lang, Me } from "./types";
import { rememberLang } from "../i18n";

interface Meta { demo_mode: boolean; vapid_public_key: string | null; max_units_per_contribution: number; push_enabled: boolean; email_enabled: boolean;
  rare_groups?: string[]; products?: { code: string; name_en: string; name_bn: string }[] }
interface AuthCtx {
  me: Me | null; loading: boolean; meta: Meta | null;
  refresh: () => Promise<void>; logout: () => Promise<void>; setLang: (l: Lang) => Promise<void>;
}
const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [loading, setLoading] = useState(true);
  const { i18n } = useTranslation();

  const refresh = useCallback(async () => {
    try {
      const m = await api.get<Me>("/api/auth/me");
      setMe(m);
      if (m.preferred_language !== i18n.language) { await i18n.changeLanguage(m.preferred_language); rememberLang(m.preferred_language); }
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null);
    } finally { setLoading(false); }
  }, [i18n]);

  useEffect(() => { refresh(); api.get<Meta>("/api/meta").then(setMeta).catch(() => setMeta(null)); }, [refresh]);

  const logout = async () => { await api.post("/api/auth/logout"); setMe(null); };
  // Switching language never reloads the page, so forms keep their state.
  const setLang = async (l: Lang) => {
    await i18n.changeLanguage(l); rememberLang(l);
    if (me) { try { setMe(await api.patch<Me>("/api/auth/me", { preferred_language: l })); } catch { /* keep UI language anyway */ } }
  };
  return <Ctx.Provider value={{ me, loading, meta, refresh, logout, setLang }}>{children}</Ctx.Provider>;
}
export const useAuth = () => useContext(Ctx);

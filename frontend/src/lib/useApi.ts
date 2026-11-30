import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

/** GET with loading / error / reload. Pass null to skip. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(!!path);
  const seq = useRef(0);
  const load = useCallback(async () => {
    const my = ++seq.current; // a slower, older answer must never replace a newer one
    if (!path) { setLoading(false); return; }
    setLoading(true); setError(null);
    try { const d = await api.get<T>(path); if (my === seq.current) setData(d); }
    catch (e) { if (my === seq.current) setError(e as ApiError); }
    finally { if (my === seq.current) setLoading(false); }
  }, [path]);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}

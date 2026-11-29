import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Loading, Shell } from "./ui";

export function RequireAuth({ children, roles }: { children: ReactNode; roles?: string[] }) {
  const { me, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <Shell><Loading /></Shell>;
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search + loc.hash)}`} replace />;
  if (roles && !roles.includes(me.role)) return <Navigate to="/dashboard" replace />;
  return <>{children}</>;
}

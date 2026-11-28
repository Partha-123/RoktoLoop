import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export interface Pin { lat: number; lon: number; label?: string; color?: string; href?: string }

/** OpenStreetMap tiles (free, attribution required). Circles, not image markers. */
export default function MapView({ pins = [], center, zoom = 12, radiusKm, onPick, picked, className = "h-72" }: {
  pins?: Pin[]; center?: [number, number]; zoom?: number; radiusKm?: number;
  onPick?: (lat: number, lon: number) => void; picked?: [number, number] | null; className?: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const pick = useRef(onPick);
  pick.current = onPick;

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = L.map(el.current, { scrollWheelZoom: false }).setView(center ?? [23.78, 90.4], zoom);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(m);
    m.on("click", (e: L.LeafletMouseEvent) => pick.current?.(e.latlng.lat, e.latlng.lng));
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    return () => { m.remove(); map.current = null; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current, g = layer.current;
    if (!m || !g) return;
    g.clearLayers();
    pins.forEach((p) => {
      const c = L.circleMarker([p.lat, p.lon], { radius: 9, color: "#fff", weight: 2, fillColor: p.color ?? "#C81E3A", fillOpacity: 1 });
      if (p.label) c.bindPopup(p.href ? `<a href="${p.href}">${escapeHtml(p.label)}</a>` : escapeHtml(p.label));
      c.addTo(g);
    });
    if (radiusKm && pins[0]) L.circle([pins[0].lat, pins[0].lon], { radius: radiusKm * 1000, color: "#C81E3A", weight: 1, fillOpacity: 0.05 }).addTo(g);
    if (picked) L.circle(picked, { radius: 500, color: "#0F766E", weight: 2, fillOpacity: 0.15 }).addTo(g);
    if (center) m.setView(center, m.getZoom() < zoom ? zoom : m.getZoom());
    else if (pins.length > 1) m.fitBounds(L.latLngBounds(pins.map((p) => [p.lat, p.lon] as [number, number])), { padding: [24, 24], maxZoom: 14 });
    else if (pins.length === 1) m.setView([pins[0].lat, pins[0].lon], zoom);
  }, [pins, radiusKm, picked, center, zoom]);

  return <div ref={el} className={`z-0 w-full overflow-hidden rounded-card-sm border border-line ${className}`} />;
}

function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
}

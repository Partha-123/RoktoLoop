export type Lang = "bn" | "en";
export const BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] as const;

export interface Me {
  id: string; full_name: string; email: string; phone: string; role: "member" | "hospital_staff" | "volunteer" | "admin";
  hospital_id: string | null; preferred_language: Lang; is_donor: boolean; blood_group: string | null;
}
export interface ProductT { code: string; name_en: string; name_bn: string }
export interface HospitalT {
  id: string; name_en: string; name_bn: string; area: string; district: string; address?: string; phone?: string;
  lat: number; lon: number; verified: boolean; has_blood_bank?: boolean; source?: string; open_requests?: number;
  division?: string; upazila?: string; type?: string; verification?: string; coords_approx?: boolean; distance_km?: number;
  website?: string; ownership?: string; postcode?: string; emergency_phone?: string; opening_hours?: string; has_emergency?: boolean | null;
  description?: string; ward?: string; updated_at?: string; aliases?: string[]; licence?: string; is_active?: boolean;
  badge?: { monogram: string; hue: number; accent_hue: number; pattern: string; logo_url: string | null };
}
export interface Progress {
  required: number; confirmed: number; pending: number; completed: number; remaining: number;
  open_capacity: number; active_donors: number; status: string;
}
export interface RequestT {
  id: string; blood_group: string; required_units: number; urgency: string; deadline: string; status: string;
  fulfillment_status: string; confirmed_units: number; pending_units: number; remaining_units: number; open_units: number;
  verified: boolean; note: string; created_at: string; hospital: HospitalT; progress?: Progress; contact_phone?: string;
  distance_band?: string; product_type?: string; is_rare?: boolean; restricted?: boolean; recurring?: boolean;
  patient_label?: string | null;
}
export interface Funnel { alerted: number; delivered: number; viewed: number; interested: number; unavailable: number; committed: number; waves: number }

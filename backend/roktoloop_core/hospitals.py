"""Hospital directory helpers (pure): search keys that work across Bangla and
English spellings, facility-type classification from OSM tags, and duplicate
detection (fuzzy name + distance).
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .geo import haversine_km

FACILITY_TYPES = ("govt_medical_college", "district_hospital", "upazila_health_complex", "specialized",
                  "private_hospital", "hospital", "clinic", "diagnostic", "blood_bank",
                  "general_hospital", "medical_college", "community_clinic", "specialized_clinic", "emergency_center")
# Not every healthcare facility is a hospital.
NOT_HOSPITALS = ("clinic", "diagnostic", "blood_bank", "community_clinic", "specialized_clinic", "emergency_center")
OWNERSHIP = ("government", "private", "ngo", "other")
VERIFICATION = ("imported", "suggested", "verified", "rejected", "merged")

# ---------------------------------------------------------------- search keys
_BN_CONS = {
    "ক": "k", "খ": "k", "গ": "g", "ঘ": "g", "ঙ": "n", "চ": "c", "ছ": "c", "জ": "j", "ঝ": "j", "ঞ": "n",
    "ট": "t", "ঠ": "t", "ড": "d", "ঢ": "d", "ণ": "n", "ত": "t", "থ": "t", "দ": "d", "ধ": "d", "ন": "n",
    "প": "p", "ফ": "f", "ব": "b", "ভ": "b", "ম": "m", "য": "j", "র": "r", "ল": "l", "শ": "s", "ষ": "s",
    "স": "s", "ড়": "r", "ঢ়": "r", "ৎ": "t", "ং": "n", "ঋ": "r",
}
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_LATIN_PAIRS = (("ph", "f"), ("ch", "C"), ("sh", "s"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("dh", "d"),
                ("bh", "b"), ("ng", "n"), ("x", "ks"), ("q", "k"), ("v", "b"), ("z", "j"), ("w", ""), ("c", "k"),
                ("C", "c"))


def _squeeze(s: str) -> str:
    return re.sub(r"(.)\1+", r"\1", s)


def skeleton(text: str) -> str:
    """Consonant skeleton shared by Bangla and Latin spellings, e.g.
    'ঢাকা মেডিকেল' and 'Dhaka Medical' both give 'dk mdkl'."""
    t = unicodedata.normalize("NFC", text).translate(_BN_DIGITS)
    words = []
    for w in re.split(r"[^\wঀ-৿]+", t):
        if not w:
            continue
        if any("ঀ" <= ch <= "৿" for ch in w):
            k = "".join(_BN_CONS.get(ch, ch if ch.isdigit() else "") for ch in w)
        else:
            k = w.lower()
            for a, b in _LATIN_PAIRS:
                k = k.replace(a, b)
            k = re.sub(r"[aeiouyh]", "", k)
        k = _squeeze(k)
        if k:
            words.append(k)
    return " ".join(words)


def fold(text: str) -> str:
    """Lower-case, punctuation-free, Bangla digits as ASCII (for LIKE search)."""
    t = unicodedata.normalize("NFC", text).translate(_BN_DIGITS).lower()
    return " ".join(re.split(r"[^\wঀ-৿]+", t)).strip()


def search_key(*names: str) -> str:
    parts = []
    for n in names:
        if n:
            parts += [fold(n), skeleton(n)]
    return " | ".join(dict.fromkeys(p for p in parts if p))[:1000]


def query_terms(q: str) -> tuple[str, str]:
    """(folded text, skeleton) used to match against search_key."""
    return fold(q), skeleton(q)


# ---------------------------------------------------------------- classification
_SPECIAL = ("eye ", "eye-", "chakkhu", "cardiac", "heart ", "cancer", "kidney", "dialysis", "orthop", "dental", "burn ",
            "maternity", "mother and child", "children", "shishu", "mental", "চক্ষু", "শিশু", "হার্ট", "ক্যান্সার", "কিডনি",
            "মাতৃসদন")


def ownership(tags: dict[str, str], facility_type: str) -> str:
    """Only what the source states. Upazila health complexes are government by definition."""
    t = tags.get("operator:type", "")
    if t in ("government", "public") or facility_type in ("govt_medical_college", "upazila_health_complex"):
        return "government"
    if t == "private":
        return "private"
    if t in ("ngo", "charitable", "religious", "community"):
        return "ngo"
    return "other" if t else ""


def classify(tags: dict[str, str]) -> str:
    """Facility type from OSM tags and the name. Government is only claimed when
    the name or the operator tag says so."""
    name = " ".join(tags.get(k, "") for k in ("name", "name:en", "official_name")).lower()
    gov = tags.get("operator:type", "") in ("government", "public") or "government" in name or "সরকারি" in name
    hc = tags.get("healthcare", "")
    if hc == "blood_donation" or "blood bank" in name or "ব্লাড ব্যাংক" in name or "blood transfusion" in name:
        return "blood_bank"
    if hc == "laboratory" or "diagnostic" in name or "ডায়াগনস্টিক" in name or "lab " in name + " ":
        return "diagnostic"
    if "upazila health complex" in name or "uhc" == name.strip() or "উপজেলা স্বাস্থ্য কমপ্লেক্স" in name:
        return "upazila_health_complex"
    if "community clinic" in name or "কমিউনিটি ক্লিনিক" in name or "community health" in name:
        return "community_clinic"
    if "medical college" in name and gov:
        # Many private hospitals are also called "... Medical College Hospital",
        # so the name alone never makes it government.
        return "govt_medical_college"
    if "medical college" in name and "hospital" in name:
        return "medical_college"  # ownership unknown
    if "district hospital" in name or "sadar hospital" in name or "জেলা হাসপাতাল" in name or "সদর হাসপাতাল" in name:
        return "district_hospital"
    if "institute" in name or "specialized" in name or "specialised" in name or "ইনস্টিটিউট" in name:
        return "specialized"
    special = any(w in name for w in _SPECIAL)
    if special and (tags.get("amenity") == "clinic" or "clinic" in name):
        return "specialized_clinic"
    if special and "hospital" in name:
        return "specialized"
    if "general hospital" in name or "জেনারেল হাসপাতাল" in name:
        return "general_hospital"
    if tags.get("amenity") == "clinic" or hc == "clinic" or "clinic" in name or "ক্লিনিক" in name:
        return "clinic"
    if tags.get("operator:type") == "private":
        return "private_hospital"
    return "hospital"


# ---------------------------------------------------------------- duplicates
_NOISE = re.compile(r"\b(ltd|limited|pvt|the|and|private)\b")


def _norm_name(n: str) -> str:
    return re.sub(r"\s+", " ", _NOISE.sub(" ", fold(n))).strip()


def name_similarity(a: str, b: str) -> float:
    x, y = _norm_name(a), _norm_name(b)
    if not x or not y:
        return 0.0
    s1 = SequenceMatcher(None, x, y).ratio()
    s2 = SequenceMatcher(None, skeleton(a), skeleton(b)).ratio()
    return max(s1, s2 * 0.97)


def is_duplicate(a_name: str, a_lat: float, a_lon: float, b_name: str, b_lat: float, b_lon: float) -> tuple[bool, float, float]:
    """(duplicate?, name similarity, distance km). Same place = very similar name
    within 300 m, or an identical normalised name within 1 km."""
    km = haversine_km(a_lat, a_lon, b_lat, b_lon)
    if km > 1.0:
        return False, 0.0, km
    sim = name_similarity(a_name, b_name)
    same = (sim >= 0.88 and km <= 0.3) or (_norm_name(a_name) == _norm_name(b_name) and km <= 1.0)
    return same, sim, km


def point_in_polygon(lat: float, lon: float, ring: list[tuple[float, float]]) -> bool:
    """Ray casting; ring = [(lat, lon), ...]."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        yi, xi = ring[i]
        yj, xj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside

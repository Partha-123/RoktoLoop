"""AI-1 — blood request understanding (rule-based baseline + validators).

Turns free text in Bangla, Banglish or English into structured fields, each
with a confidence and the text it came from. It never invents a value: a field
it cannot find is listed in `missing`, and anything guessed is in `uncertain`
so the UI asks the user to confirm.

An optional LLM extractor can sit in front of this (see `ExtractorProtocol`);
its output must pass `validate_fields` before it is shown to the user, and this
rule extractor is always the fallback when the LLM is off or slow.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from difflib import SequenceMatcher
from typing import Any, Protocol

from ..blood import BLOOD_GROUPS
from ..policy_types import Urgency

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


@dataclass(frozen=True)
class Hospital:
    id: str
    name_en: str
    name_bn: str
    area: str
    lat: float
    lon: float
    aliases: tuple[str, ...] = ()

    def names(self) -> tuple[str, ...]:
        return (self.name_en, self.name_bn) + self.aliases + short_names(self.name_en) + short_names(self.name_bn)


# Trailing words people usually drop when naming a hospital ("Enam Medical College and Hospital" -> "Enam Medical").
_GENERIC_TAIL = {"hospital", "hospitals", "college", "and", "&", "ltd", "limited", "general", "clinic", "clinics",
                 "center", "centre", "institute", "of", "the", "pvt", "private", "medical", "specialized",
                 "হাসপাতাল", "কলেজ", "ও", "এবং", "লিমিটেড", "মেডিকেল", "ক্লিনিক", "জেনারেল"}


def short_names(name: str) -> tuple[str, ...]:
    """Derived aliases: the name with generic trailing words removed one at a time.

    Only forms that keep at least two words are returned, so a bare place name
    ("Dhaka") never becomes a hospital alias on its own.
    """
    words = re.sub(r"[^\wঀ-৿& ]", " ", (name or "").lower()).split()
    out: list[str] = []
    while words and words[-1] in _GENERIC_TAIL:
        words = words[:-1]
        if len(words) >= 2 and words[-1] not in {"and", "&", "of", "the", "ও", "এবং"}:
            out.append(" ".join(words))
    return tuple(out)


@dataclass
class Field:
    value: Any
    confidence: float
    evidence: str = ""


@dataclass
class ExtractionResult:
    language: str
    fields: dict[str, Field] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    uncertain: list[str] = field(default_factory=list)
    hospital_candidates: list[tuple[str, float]] = field(default_factory=list)

    def value(self, name: str) -> Any:
        f = self.fields.get(name)
        return f.value if f else None


REQUIRED = ("blood_group", "units", "hospital", "deadline")


class ExtractorProtocol(Protocol):
    def extract(self, text: str, now: datetime, hospitals: list[Hospital]) -> ExtractionResult: ...


# ---------------------------------------------------------------- normalise
def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text).translate(BN_DIGITS)
    t = t.replace("−", "-").replace("–", "-").replace("’", "'")
    return re.sub(r"\s+", " ", t).strip()


def detect_language(text: str) -> str:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return "unknown"
    bn = sum(1 for c in letters if "ঀ" <= c <= "৿") / len(letters)
    if bn > 0.5:
        return "bn"
    if bn > 0.1:
        return "mixed"
    low = text.lower()
    banglish_markers = ("lagbe", "rokto", "moddhe", "sokal", "bikal", "raat", "kal ", "aj ", "ajke",
                        "dorkar", "bhai", "apu", "jonno", "hobe", "tar ", "e ", "ekhoni", "joruri", "zoruri")
    hits = sum(1 for m in banglish_markers if re.search(r"\b" + re.escape(m.strip()) + r"\b", low))
    return "banglish" if hits >= 2 else "en"


# ---------------------------------------------------------------- blood group
_BN_LETTER = {"এবি": "AB", "এ": "A", "বি": "B", "ও": "O"}
_BN_SIGN = {"পজিটিভ": "+", "পজেটিভ": "+", "নেগেটিভ": "-", "নেগিটিভ": "-"}

_EN_GROUP = re.compile(
    r"(?<![A-Za-z])(AB|A|B|O)\s*(\+|-|\s?(?:pos(?:itive)?|neg(?:ative)?|\+?ve|-ve))(?![A-Za-z])",
    re.IGNORECASE,
)
_BN_GROUP = re.compile(r"(এবি|এ|বি|ও)\s*[-\s]?\s*(পজিটিভ|পজেটিভ|নেগেটিভ|নেগিটিভ|\+|-)")


def extract_blood_group(text: str) -> Field | None:
    found: list[tuple[str, str]] = []
    for m in _EN_GROUP.finditer(text):
        letter, sign = m.group(1).upper(), m.group(2).strip().lower()
        s = "-" if (sign.startswith("-") or sign.startswith("neg")) else "+"
        found.append((letter + s, m.group(0)))
    for m in _BN_GROUP.finditer(text):
        letter = _BN_LETTER[m.group(1)]
        sign = _BN_SIGN.get(m.group(2), m.group(2))
        found.append((letter + sign, m.group(0)))
    groups = {g for g, _ in found if g in BLOOD_GROUPS}
    if not groups:
        return None
    if len(groups) > 1:
        return Field(sorted(groups), 0.3, "; ".join(e for _, e in found))  # ambiguous -> ask
    g = groups.pop()
    return Field(g, 0.95, found[0][1])


# ---------------------------------------------------------------- units
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ek": 1, "dui": 2, "tin": 3, "char": 4,
             "pach": 5, "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5}
_UNIT_WORDS = r"(?:bags?|bag|units?|bottles?|pints?|ব্যাগ|ইউনিট|বোতল)"
_UNITS = re.compile(r"(\d{1,2}|" + "|".join(_WORD_NUM) + r")\s*" + _UNIT_WORDS, re.IGNORECASE)


def extract_units(text: str) -> Field | None:
    m = _UNITS.search(text)
    if not m:
        return None
    raw = m.group(1).lower()
    n = int(raw) if raw.isdigit() else _WORD_NUM[raw]
    if not 1 <= n <= 10:
        return Field(n, 0.3, m.group(0))
    return Field(n, 0.95, m.group(0))


# ---------------------------------------------------------------- phone
_PHONE = re.compile(r"(?<!\d)(?:\+?88)?(01[3-9]\d{8})(?!\d)")


def extract_phone(text: str) -> Field | None:
    m = _PHONE.search(text.replace("-", "").replace(" ", ""))
    return Field(m.group(1), 0.95, m.group(0)) if m else None


# ---------------------------------------------------------------- hospital
# Common Bangla spelling variants of the same word, folded to one form.
_BN_SPELLING = (("মেডিক্যাল", "মেডিকেল"), ("ম্যাডিকেল", "মেডিকেল"), ("হসপিটাল", "হাসপাতাল"))
# Case endings people attach to place names: "মেডিকেলে", "হাসপাতালে", "ঢাকাতে".
_BN_CASE_END = re.compile(r"(?<=[ঀ-৿]{2})(?:তে|এ|ে)$")


def _fold(s: str) -> str:
    t = re.sub(r"[^\wঀ-৿ ]", " ", s.lower())
    for a, b in _BN_SPELLING:
        t = t.replace(a, b)
    return " ".join(_BN_CASE_END.sub("", w) if "ঀ" <= w[-1] <= "৿" else w for w in t.split())


def match_hospital(text: str, hospitals: list[Hospital], threshold: float = 0.82) -> list[tuple[Hospital, float]]:
    """Return hospitals ranked by best alias match against windows of the text."""
    words = _fold(text).split()
    scores: dict[str, tuple[Hospital, float]] = {}
    for h in hospitals:
        best = 0.0
        for name in h.names():
            n = _fold(name)
            if not n:
                continue
            if n in " ".join(words):
                best = 1.0
                break
            k = len(n.split())
            for i in range(0, max(1, len(words) - k + 1)):
                window = " ".join(words[i:i + k])
                best = max(best, SequenceMatcher(None, n, window).ratio())
        if best >= threshold:
            scores[h.id] = (h, best)
    return sorted(scores.values(), key=lambda x: -x[1])[:3]


# ---------------------------------------------------------------- deadline
_TODAY = r"\b(?:aj|ajke|today|tonight)\b|আজ|আজকে"
_TOMORROW = r"\b(?:kal|kalke|tomorrow|agamikal)\b|আগামীকাল|কাল"
_PART_AM = r"\b(?:sokal|shokal|morning)\b|সকাল"
_PART_NOON = r"\b(?:dupur|noon)\b|দুপুর"
_PART_PM = r"\b(?:bikal|bikel|afternoon|sondha|shondha|evening)\b|বিকাল|বিকেল|সন্ধ্যা"
_PART_NIGHT = r"\b(?:raat|rat|night|tonight)\b|রাত"
_TIME = re.compile(
    r"(?<!\d)(\d{1,2})(?::|\.)?(\d{2})?\s*(am|pm|a\.m\.|p\.m\.|tar|ta|tay|টার|টায়|টা)?(?![\d])",
    re.IGNORECASE,
)
_WITHIN_HOURS = re.compile(r"(\d{1,2})\s*(?:hours?|hrs?|ghonta|ghontar|ঘণ্টা|ঘন্টা|ঘণ্টার|ঘন্টার)", re.IGNORECASE)
_NOW = r"\b(?:ekhoni|ekhuni|now|asap|immediately)\b|এখনই|এখুনি"


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def extract_deadline(text: str, now: datetime) -> tuple[Field | None, bool]:
    """Return (field, needs_confirmation). Never fabricates a time of day."""
    m = _WITHIN_HOURS.search(text)
    if m:
        hours = int(m.group(1))
        return Field(now + timedelta(hours=hours), 0.9, m.group(0)), False

    day_offset: int | None = None
    if _has(_TOMORROW, text):
        day_offset = 1
    elif _has(_TODAY, text):
        day_offset = 0

    hour = minute = None
    evidence = ""
    for tm in _TIME.finditer(text):
        h = int(tm.group(1))
        suffix = (tm.group(3) or "").lower()
        has_minutes = tm.group(2) is not None
        # only accept numbers that look like times (a suffix, minutes, or a part-of-day word nearby)
        if not (suffix or has_minutes):
            continue
        if h > 23:
            continue
        hour, minute, evidence = h, int(tm.group(2) or 0), tm.group(0)
        if suffix.startswith("p") and hour < 12:
            hour += 12
        if suffix.startswith("a") and hour == 12:
            hour = 0
        break

    if hour is not None and hour < 12:
        if _has(_PART_NOON, text) and hour < 4:
            hour += 12
        elif _has(_PART_PM, text) and hour < 12:
            hour += 12
        elif _has(_PART_NIGHT, text) and 6 <= hour < 12:
            hour += 12

    if hour is None:
        if _has(_NOW, text):
            return Field(now + timedelta(hours=2), 0.5, "now"), True
        return None, False

    if day_offset is None:
        candidate = datetime.combine(now.date(), time(hour, minute))
        if candidate <= now:
            candidate += timedelta(days=1)
        return Field(candidate, 0.55, evidence), True  # day was guessed -> confirm

    dl = datetime.combine(now.date() + timedelta(days=day_offset), time(hour, minute))
    ambiguous_ampm = not re.search(r"am|pm|a\.m|p\.m", evidence, re.I) and not any(
        _has(p, text) for p in (_PART_AM, _PART_NOON, _PART_PM, _PART_NIGHT))
    return Field(dl, 0.6 if ambiguous_ampm else 0.9, evidence), ambiguous_ampm


# ---------------------------------------------------------------- urgency
_CRITICAL = r"\b(?:critical|icu|ekhoni|ekhuni|asap|immediately)\b|এখনই|আইসিইউ|সংকটাপন্ন"
_URGENT = r"\b(?:urgent|urgently|emergency|joruri|zoruri|jaruri)\b|জরুরি|জরুরী|ইমার্জেন্সি"


def extract_urgency(text: str, deadline: datetime | None, now: datetime) -> Field:
    if _has(_CRITICAL, text):
        return Field(Urgency.CRITICAL, 0.85, "keyword")
    if _has(_URGENT, text):
        return Field(Urgency.URGENT, 0.85, "keyword")
    if deadline is not None and deadline - now <= timedelta(hours=6):
        return Field(Urgency.URGENT, 0.6, "deadline within 6 hours")
    return Field(Urgency.NORMAL, 0.5, "default")


# ---------------------------------------------------------------- main
class RuleExtractor:
    def extract(self, text: str, now: datetime, hospitals: list[Hospital]) -> ExtractionResult:
        t = normalize(text)
        res = ExtractionResult(language=detect_language(t))

        bg = extract_blood_group(t)
        if bg:
            res.fields["blood_group"] = bg

        units = extract_units(t)
        if units:
            res.fields["units"] = units

        matches = match_hospital(t, hospitals)
        res.hospital_candidates = [(h.id, round(s, 3)) for h, s in matches]
        if matches:
            h, s = matches[0]
            res.fields["hospital"] = Field(h.id, round(min(s, 0.95), 3), h.name_en)
            res.fields["area"] = Field(h.area, round(min(s, 0.95), 3), h.name_en)

        dl, confirm = extract_deadline(t, now)
        if dl:
            res.fields["deadline"] = dl
            if confirm:
                res.uncertain.append("deadline")

        phone = extract_phone(t)
        if phone:
            res.fields["contact_phone"] = phone

        res.fields["urgency"] = extract_urgency(t, dl.value if dl else None, now)

        res.missing = [f for f in REQUIRED if f not in res.fields]
        for name, f in res.fields.items():
            if f.confidence < 0.7 and name not in res.uncertain and name != "urgency":
                res.uncertain.append(name)
        return res


def validate_fields(res: ExtractionResult, now: datetime, hospitals: list[Hospital]) -> list[str]:
    """Checks any extractor's output (rules or LLM) before it reaches the user."""
    errors: list[str] = []
    bg = res.value("blood_group")
    if bg is not None and bg not in BLOOD_GROUPS:
        errors.append("INVALID_BLOOD_GROUP")
    u = res.value("units")
    if u is not None and not (isinstance(u, int) and 1 <= u <= 10):
        errors.append("INVALID_UNITS")
    hid = res.value("hospital")
    if hid is not None and hid not in {h.id for h in hospitals}:
        errors.append("UNKNOWN_HOSPITAL")
    dl = res.value("deadline")
    if dl is not None and dl <= now:
        errors.append("DEADLINE_IN_PAST")
    return errors

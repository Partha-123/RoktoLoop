# AI modules

RoktoLoop uses AI only where it removes real work, and every module is **rule-based and explainable**. No machine-learning model is trained, no paid AI service is called, and the app works the same if any module is switched off. Code lives in `backend/roktoloop_core/` (separate from the request workflow) and is unit tested in `backend/tests/test_core.py`.

## AI-1 — reading a blood request written in plain words

**File:** `roktoloop_core/ai/extraction.py` · **API:** `POST /api/requests/extract` · **UI:** "Write a message" tab on the request form.

People in Bangladesh already share requests as Facebook/WhatsApp-style messages, e.g.:

| Language | Example | Read as |
| --- | --- | --- |
| Bangla | আগামীকাল সকাল ১০টার মধ্যে ঢাকা মেডিকেলে ২ ব্যাগ O- রক্ত লাগবে | O-, 2 bags, Dhaka Medical College Hospital, tomorrow 10:00 |
| Banglish | kal sokal 10tar moddhe savar enam medical e 2 bag A+ rokto lagbe 01712345678 | A+, 2 bags, Enam Medical College, tomorrow 10:00, phone |
| English | Need 3 bags B+ at Square Hospital by tonight, urgent | B+, 3 bags, Square Hospital, urgent. **Deadline left blank and asked**: "tonight" has no exact time, so it is not guessed |

What it extracts: blood group (also "A positive", "এ পজিটিভ", "O neg"…), units, hospital (fuzzy match against the hospital list, including derived short names like "enam medical" and Bangla spelling variants/case endings like "মেডিকেলে"), deadline (today/tomorrow plus a clock time or a part of day such as সকাল/sokal/morning, Bangla digits; a day word with no time is left for the user), phone, urgency.

**Never invents data.** Each field carries a confidence and the words it came from. Anything missing or uncertain is listed, and the form opens with what was found, highlighted for the user to check. Nothing is submitted without the user pressing Send.

**Limits:** rule-based, so unusual phrasings can be missed; the form always remains the fallback. An `ExtractorProtocol` lets an LLM extractor sit in front later (any LLM output would still pass through `validate_fields`), but none is configured.

## AI-2 — transparent donor ordering

**File:** `roktoloop_core/ordering.py`. Not machine learning: a sort with reason codes. Candidates who already passed the hard filters (compatible group, eligible, within radius, allowed by fatigue rules) are ordered by:

1. estimated arrival time (distance and time-of-day speed; `ETA_MIN:n`);
2. exact group before universal O− (`EXACT_GROUP`), so scarce O− donors are kept for O− patients;
3. small boosts for verified donors (`VERIFIED_DONOR`) and donors who often say yes (`RESPONDS_OFTEN`);
4. donors alerted recently go later.

Declining a request never lowers a donor's rank. The reason codes are stored with each alert, so "why was I alerted?" has an answer.

## AI-3 — duplicate and suspicious requests

**File:** `roktoloop_core/ai/dedup.py`. Explainable points, not a black box:

* **Duplicate score** against open requests from the last 48 h: same phone (0.35), same hospital (0.25), same blood group (0.2), similar text (0.2), same hashed patient reference (0.3). Same hospital + same group counts as at least 0.6. At 0.6 or more the requester sees the match and must confirm "different patient — send anyway".
* **Risk level** (low/medium/high) from points: many requests from one phone in 24 h, one phone asking at many hospitals, unusual unit counts, a deadline already in the past, a likely duplicate.

**It flags; it never blocks.** A flagged request still runs normally until a volunteer, hospital staff member or admin reviews it (admin → Requests → Needs review). Nobody is banned automatically.

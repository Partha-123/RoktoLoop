"""Server-side bilingual text for notifications and progress lines.

The web UI uses frontend/src/i18n/{bn,en}/contribution.json for the same
strings; notification/email bodies are rendered here in the recipient's saved
language. Bangla output uses Bangla digits.
"""
from __future__ import annotations

from .contributions import Progress

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def bn_num(n: int) -> str:
    return str(n).translate(BN_DIGITS)


def _bags_en(n: int) -> str:
    return f"{n} bag" if n == 1 else f"{n} bags"


def progress_line(p: Progress, lang: str) -> str:
    if lang == "bn":
        if p.remaining == 0:
            return f"{bn_num(p.required)} ব্যাগের সবগুলো নিশ্চিত হয়েছে"
        return f"{bn_num(p.required)} ব্যাগের মধ্যে {bn_num(p.confirmed)} ব্যাগ নিশ্চিত — আরও {bn_num(p.remaining)} ব্যাগ প্রয়োজন"
    if p.remaining == 0:
        return f"All {_bags_en(p.required)} confirmed"
    return f"{p.confirmed} out of {p.required} bags fulfilled — {_bags_en(p.remaining)} still needed"


def requester_summary(p: Progress, lang: str) -> list[str]:
    """Confirmed and pending always shown separately."""
    if lang == "bn":
        return [f"আপনার অনুরোধে {bn_num(p.required)} ব্যাগ প্রয়োজন।",
                f"{bn_num(p.confirmed)} ব্যাগ নিশ্চিত",
                f"{bn_num(p.pending)} ব্যাগ অপেক্ষমাণ (এখনো নিশ্চিত নয়)",
                f"আরও {bn_num(p.remaining)} ব্যাগ প্রয়োজন"]
    return [f"Your request needs {_bags_en(p.required)}.",
            f"{_bags_en(p.confirmed)} confirmed",
            f"{_bags_en(p.pending)} pending (not yet confirmed)",
            f"{_bags_en(p.remaining)} still needed"]


NOTIFICATIONS = {
    "CONTRIBUTION_SUBMITTED": {"en": "A donor offered {units} — please call and confirm.",
                               "bn": "একজন রক্তদাতা {units} দিতে চেয়েছেন — ফোন করে নিশ্চিত করুন।"},
    "CONTRIBUTION_CONFIRMED": {"en": "Your {units} is confirmed. Thank you!",
                               "bn": "আপনার {units} নিশ্চিত হয়েছে। ধন্যবাদ!"},
    "CONTRIBUTION_CANCELLED": {"en": "A commitment of {units} was cancelled. We'll look for more donors.",
                               "bn": "{units}-এর একটি প্রতিশ্রুতি বাতিল হয়েছে। আমরা আরও রক্তদাতা খুঁজব।"},
    "REQUEST_FULFILLED": {"en": "All bags are confirmed. No more donors are needed.",
                          "bn": "সব ব্যাগ নিশ্চিত হয়েছে। আর রক্তদাতার প্রয়োজন নেই।"},
    "REQUEST_NEEDS_DONORS": {"en": "A commitment was cancelled — {remaining} still needed.",
                             "bn": "একটি প্রতিশ্রুতি বাতিল হয়েছে — আরও {remaining} প্রয়োজন।"},
    "ALERT_NEW": {"en": "Urgent: {group} blood needed at {hospital} ({distance}). Can you help?",
                  "bn": "জরুরি: {hospital_bn}-এ {group} রক্ত প্রয়োজন ({distance})। আপনি কি সাহায্য করতে পারবেন?"},
    "CONTRIBUTION_REJECTED": {"en": "Thanks for offering — the requester no longer needs your {units}.",
                              "bn": "সাড়া দেওয়ার জন্য ধন্যবাদ — আপনার {units} আর প্রয়োজন নেই।"},
    "CONTRIBUTION_COMPLETED": {"en": "Donation recorded. Thank you for saving a life!",
                               "bn": "রক্তদান নথিভুক্ত হয়েছে। জীবন বাঁচানোর জন্য ধন্যবাদ!"},
    "CONTRIBUTION_EXPIRED": {"en": "Your offer of {units} expired because it wasn't confirmed in time.",
                             "bn": "সময়মতো নিশ্চিত না হওয়ায় আপনার {units}-এর প্রস্তাবের মেয়াদ শেষ।"},
    "CONTRIBUTION_CHANGED": {"en": "A donor changed their offer to {units}.",
                             "bn": "একজন রক্তদাতা তাঁর প্রস্তাব {units}-এ বদলেছেন।"},
    "REQUEST_PARTIALLY_FULFILLED": {"en": "Good news: {confirmed} confirmed, {remaining} still needed.",
                                    "bn": "সুখবর: {confirmed} নিশ্চিত, আরও {remaining} প্রয়োজন।"},
    "REQUEST_ALMOST_FULFILLED": {"en": "Almost there: only {remaining} still needed.",
                                 "bn": "প্রায় পূর্ণ: মাত্র আরও {remaining} প্রয়োজন।"},
    "REQUEST_CANCELLED": {"en": "The request you offered to help with was cancelled.",
                          "bn": "আপনি যে অনুরোধে সাহায্য করতে চেয়েছিলেন সেটি বাতিল হয়েছে।"},
    "REQUEST_EXPIRED": {"en": "A request you offered to help with has passed its deadline.",
                        "bn": "আপনি যে অনুরোধে সাহায্য করতে চেয়েছিলেন তার সময়সীমা পেরিয়ে গেছে।"},
    "REQUEST_ESCALATED": {"en": "No more eligible donors nearby for a {group} request at {hospital}. Please help find donors.",
                          "bn": "{hospital}-এ {group} অনুরোধের জন্য কাছে আর উপযুক্ত রক্তদাতা নেই। রক্তদাতা খুঁজতে সাহায্য করুন।"},
    "REQUEST_FLAGGED": {"en": "A new request needs review ({reasons}).",
                        "bn": "একটি নতুন অনুরোধ যাচাই প্রয়োজন ({reasons})।"},
    "PASSWORD_RESET": {"en": "Reset your RoktoLoop password: {link} (valid 30 minutes).",
                       "bn": "আপনার RoktoLoop পাসওয়ার্ড রিসেট করুন: {link} (৩০ মিনিট বৈধ)।"},
    "ALERT_NEW_PLATELETS": {"en": "Urgent: {group} platelets needed at {hospital} ({distance}). Can you help?",
                            "bn": "জরুরি: {hospital_bn}-এ {group} প্লাটিলেট প্রয়োজন ({distance})। আপনি কি সাহায্য করতে পারবেন?"},
    "BADGE_EARNED": {"en": "New badge: {badge}. Thank you for giving!",
                     "bn": "নতুন ব্যাজ: {badge_bn}। রক্ত দেওয়ার জন্য ধন্যবাদ!"},
    "DONATION_VERIFIED": {"en": "Your donation was verified. It now counts towards your badges.",
                          "bn": "আপনার রক্তদান যাচাই হয়েছে। এটি এখন আপনার ব্যাজে গোনা হবে।"},
    "DONATION_REVOKED": {"en": "A donation on your record was withdrawn after review. Your badges were updated.",
                         "bn": "যাচাইয়ের পর আপনার একটি রক্তদানের রেকর্ড বাতিল হয়েছে। আপনার ব্যাজ হালনাগাদ হয়েছে।"},
    "DONATION_NEEDS_REVIEW": {"en": "A completed donation needs admin review (possible duplicate).",
                              "bn": "একটি সম্পন্ন রক্তদান অ্যাডমিন যাচাই প্রয়োজন (সম্ভাব্য পুনরাবৃত্তি)।"},
    "COOLDOWN_ENDED": {"en": "You can donate {product} again. Thank you for being ready to help.",
                       "bn": "আপনি আবার {product} দিতে পারবেন। সাহায্যের জন্য প্রস্তুত থাকায় ধন্যবাদ।"},
    "HOSPITAL_SUGGESTED": {"en": "New hospital suggestion to review: {hospital}.",
                           "bn": "যাচাইয়ের জন্য নতুন হাসপাতালের প্রস্তাব: {hospital}।"},
    "LOCATION_REVIEWED": {"en": "We checked the place you added ({place}). Your profile is up to date.",
                          "bn": "আপনার যোগ করা জায়গাটি ({place}) আমরা দেখেছি। আপনার প্রোফাইল হালনাগাদ আছে।"},
    "HOSPITAL_SUGGESTION_APPROVED": {"en": "Thanks! {hospital} was checked and added to the directory.",
                                     "bn": "ধন্যবাদ! {hospital} যাচাই করে তালিকায় যোগ করা হয়েছে।"},
    "HOSPITAL_SUGGESTION_REJECTED": {"en": "{hospital} could not be added (duplicate or not found). Please pick it from the list.",
                                     "bn": "{hospital} যোগ করা যায়নি (আগে থেকেই আছে বা পাওয়া যায়নি)। তালিকা থেকে বেছে নিন।"},
    "REQUEST_RARE_WIDENING": {"en": "{group} is a rare group and few donors are nearby, so we are searching a wider area. Sharing the request and contacting the hospital blood bank also helps.",
                              "bn": "{group} বিরল গ্রুপ এবং কাছে রক্তদাতা কম, তাই আমরা আরও বড় এলাকায় খুঁজছি। অনুরোধটি শেয়ার করা এবং হাসপাতালের ব্লাড ব্যাংকে যোগাযোগ করাও সাহায্য করবে।"},
    "PLAN_CYCLE_CREATED": {"en": "The next scheduled request (due {due}) is open. Pool donors are being asked first.",
                           "bn": "পরবর্তী নির্ধারিত অনুরোধ (তারিখ {due}) খোলা হয়েছে। প্রথমে নিয়মিত দাতাদের জানানো হচ্ছে।"},
    "PLAN_CYCLE_MISSED": {"en": "A scheduled cycle (due {due}) was missed because the scheduler did not run in time. Please create a request if blood is still needed.",
                          "bn": "নির্ধারিত সময়ে সিস্টেম চলেনি, তাই একটি চক্র (তারিখ {due}) বাদ পড়েছে। এখনো রক্ত লাগলে একটি অনুরোধ করুন।"},
    "STAFF_REQUEST_NEW": {"en": "{name} asked to be hospital staff at {hospital}. Review it in Admin → Users.",
                          "bn": "{name} {hospital}-এর হাসপাতাল কর্মী হতে চেয়েছেন। অ্যাডমিন → ব্যবহারকারী-তে যাচাই করুন।"},
    "STAFF_REQUEST_APPROVED": {"en": "You are now hospital staff at {hospital}. Open \"My hospital\" from the menu.",
                               "bn": "আপনি এখন {hospital_bn}-এর হাসপাতাল কর্মী। মেনু থেকে \"আমার হাসপাতাল\" খুলুন।"},
    "STAFF_REQUEST_REJECTED": {"en": "Your request to be hospital staff at {hospital} was not approved.",
                               "bn": "{hospital_bn}-এর হাসপাতাল কর্মী হওয়ার আপনার অনুরোধ অনুমোদিত হয়নি।"},
    "PROFESSION_REQUEST_NEW": {"en": "{name} asked to change their profession to \"{profession}\". Review it in Admin → Users.",
                               "bn": "{name} তাঁর পেশা \"{profession}\" করতে চেয়েছেন। অ্যাডমিন → ব্যবহারকারী-তে যাচাই করুন।"},
    "PROFESSION_APPROVED": {"en": "Your profession is now \"{profession}\".",
                            "bn": "আপনার পেশা এখন \"{profession}\"।"},
    "PROFESSION_REJECTED": {"en": "Your request to change your profession to \"{profession}\" was not approved.",
                            "bn": "আপনার পেশা \"{profession}\" করার অনুরোধ অনুমোদিত হয়নি।"},
    "ID_CARD_REMOVAL_NEW": {"en": "{name} asked to remove their ID card picture. Review it in Admin → Users.",
                            "bn": "{name} তাঁর আইডি কার্ডের ছবি মুছতে চেয়েছেন। অ্যাডমিন → ব্যবহারকারী-তে যাচাই করুন।"},
    "ID_CARD_REMOVED": {"en": "Your ID card picture was removed, as you asked.",
                        "bn": "আপনার অনুরোধে আইডি কার্ডের ছবি মুছে ফেলা হয়েছে।"},
    "ID_CARD_REMOVAL_REJECTED": {"en": "Your request to remove your ID card picture was not approved.",
                                 "bn": "আইডি কার্ডের ছবি মুছতে আপনার অনুরোধ অনুমোদিত হয়নি।"},
    "POOL_DONOR_JOINED": {"en": "{donor} joined your regular donor group.",
                          "bn": "{donor} আপনার নিয়মিত রক্তদাতা দলে যোগ দিয়েছেন।"},
}

PRODUCTS = {"whole_blood": {"en": "whole blood", "bn": "সম্পূর্ণ রক্ত"},
            "platelets": {"en": "platelets", "bn": "প্লাটিলেট"}}

TITLES = {"ALERT_NEW": {"en": "Blood needed nearby", "bn": "কাছেই রক্ত প্রয়োজন"},
          "BADGE_EARNED": {"en": "New badge", "bn": "নতুন ব্যাজ"},
          "COOLDOWN_ENDED": {"en": "You can donate again", "bn": "আবার রক্ত দিতে পারবেন"},
          "REQUEST_RARE_WIDENING": {"en": "Searching a wider area", "bn": "আরও বড় এলাকায় খোঁজা হচ্ছে"},
          "PLAN_CYCLE_CREATED": {"en": "Scheduled request opened", "bn": "নির্ধারিত অনুরোধ খোলা হয়েছে"},
          "REQUEST_FULFILLED": {"en": "Request fulfilled", "bn": "অনুরোধ পূর্ণ"},
          "PASSWORD_RESET": {"en": "Password reset", "bn": "পাসওয়ার্ড রিসেট"}}


def render_title(kind: str, lang: str) -> str:
    return TITLES.get(kind, {}).get(lang) or ("RoktoLoop" if lang == "en" else "রক্তলুপ")


BAG_KEYS = {"units", "remaining", "confirmed", "pending", "required", "before"}


class _Safe(dict):
    def __missing__(self, key):
        return ""


def render_notification(kind: str, lang: str, **data) -> str:
    if kind == "ALERT_NEW" and data.get("product") == "platelets":
        kind = "ALERT_NEW_PLATELETS"
    tpl = NOTIFICATIONS.get(kind, {}).get(lang)
    if tpl is None:
        return kind.replace("_", " ").capitalize()
    fmt = _Safe()
    for k, v in data.items():
        if isinstance(v, bool):
            fmt[k] = v
        elif k == "product":
            fmt[k] = PRODUCTS.get(v, {}).get(lang, v)
        elif k == "due" and lang == "bn":
            fmt[k] = str(v).translate(BN_DIGITS)
        elif isinstance(v, int) and k in BAG_KEYS:
            fmt[k] = (bn_num(v) + " ব্যাগ") if lang == "bn" else _bags_en(v)
        elif isinstance(v, (int, float)) and lang == "bn":
            fmt[k] = str(v).translate(BN_DIGITS)
        else:
            fmt[k] = v
    return tpl.format_map(fmt)

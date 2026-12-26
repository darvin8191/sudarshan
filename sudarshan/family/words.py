"""Every sentence the family service answers with (design 6.7), by the keys of ``WORD_KEYS``.

The readers are family members on a phone and the account owner on his Family page: a sentence
names what happened and what to do, never a status code, an exception or a protocol word. One
sentence answers a wrong sign-in name, a wrong password and a wrong code alike, on purpose: an
answer that told them apart would say which part an attacker already has right. A member is never
named in a sentence.

``GU`` (v0.27.0) and ``HI`` (Hinglish, v0.29.0): the same sentences in Gujarati and in Hindi in
Latin letters, for a signed-in member whose language it is, on the screens that speak them
(``frontend/src/sudarshan/family/lang.ts``). They hold the same keys; a key in neither is answered
in English, as the older screens and the owner's page always are.
"""

from __future__ import annotations

from .contract import LIMITS

_LIM = LIMITS

WORDS: dict[str, str] = {
    # ---- the error codes' own sentences ----
    "invalid": "That was not accepted. Check what you typed and try again.",
    "code_mismatch": "That code did not match. Codes change every 30 seconds; try the next one.",
    "signin_failed": "That sign-in name, password or code did not match.",
    "signed_out": "You were signed out on this device.",
    "csrf": "This page is out of date. Reload it and try again.",
    "forbidden": (
        "The family service could not confirm that this request came from this server. If the "
        "server's keys were changed, the next deploy run makes the family's keys again."
    ),
    "not_shared": "Not shared with you.",
    "not_found": "This is no longer there; it may have been removed on another screen.",
    "conflict": "This was changed on another screen. Reload and try again.",
    "invite_gone": (
        "This invite link has expired or was already used. Ask the account owner for a new one."
    ),
    "too_large": "That is too large to send.",
    "limit": "That is more than the family view allows.",
    "locked": "Too many wrong attempts. Try again at {time}.",
    "failed": "Something went wrong on the server. Try again in a minute.",
    "not_ready": "This part of the family view is not ready yet.",
    "off": "The family view is switched off on the server.",
    "store_newer": (
        "The family data was written by a newer release. Install that release again; nothing "
        "was changed."
    ),
    "busy": "The family view is busy. Wait a minute, then try again.",
    "unavailable": (
        "The family service is not answering. Nothing was changed; try again in a minute."
    ),
    "not_confirmed": "Not confirmed: open the Family page again to see whether it was done.",
    # ---- the rest ----
    "expired": "Your sign-in has expired. Sign in again.",
    "removed": "This member was removed by the account owner.",
    "suspended": "The account owner has paused this sign-in. Ask them to resume it.",
    "handle_rule": (
        f"A sign-in name is {_LIM['handle_min']} to {_LIM['handle_max']} small letters, digits "
        "or underscores."
    ),
    "handle_taken": "That sign-in name is taken. Choose another.",
    "password_rule": (
        f"A password is {_LIM['password_min']} to {_LIM['password_max']} characters. A sentence "
        "you will remember works best."
    ),
    "password_current": "Your current password or the code did not match.",
    "name_rule": f"A display name is 1 to {_LIM['display_name_max']} characters.",
    "label_rule": f"A device name is 1 to {_LIM['device_label_max']} characters.",
    "member_limit": (
        f"The family view has room for {_LIM['max_members']} members. Remove one first."
    ),
    "member_gone": "This member is no longer there. Reload the Family page.",
    "already_joined": "This member has already joined. Use Reset sign-in to send a new invite.",
    # "Live" is the trading-mode chip's word and never the feed's (review L7 of v0.12.0)
    "privacy_rule": (
        "P&L that moves with prices is worked out from quantities. Show quantities to show P&L."
    ),
    "ws_signed_out": "Signed out on this device.",
    "password_changed": "Your password was changed. Your other devices are signed out.",
    "signed_out_everywhere": "You were signed out on every device.",
    "store_failed": (
        "The family data cannot be read on the server just now. Check that the server has free "
        "disk space; the family view tries again at its next start."
    ),
    # What a family member is told while the store is off (review L4): the two sentences above
    # are the owner's, and a member can act on neither.
    "viewer_unavailable": "The family view is not available right now. Ask the account owner.",
    # F10 (feat/family-t2): design 6.7, word for word
    "push_failing": (
        "Notifications may not arrive on this phone. Turn them off and on again in Settings."
    ),
    # v0.12.0 review H1: a share of a part of the books was kept and never read, so it is refused.
    # The Family page shows this sentence as it is (``BOOK_SHARE_REFUSED`` below). It names where the
    # control is (verification N4): the Family page's Shares tab, "Portfolio tabs"; the Portfolio
    # page has no share control.
    "book_share": (
        "Which books a member can open is set by sharing the Upstox tab under Portfolio tabs "
        "on the Family page, and by that member's Orders and Funds switches."
    ),
    # v0.24.0 switch-on rehearsal F1: a phone that sends no sign-in at all (it never signed in,
    # or its member signed out here) was told it had been signed out, which it never was.
    "not_signed_in": (
        "This phone is not signed in to the family view. Sign in, or open the invite link the "
        "account owner sent you."
    ),
    # ---- the parts switched on for one member (v0.27.0) ----
    "one_member": "This is switched on for one member at a time. Choose the member first.",
    "own_full": f"Your list holds up to {_LIM['own_symbols']} symbols. Take one off first.",
    "own_unknown": "That symbol could not be found. Search again and pick it from the results.",
    "search_short": f"Type at least {_LIM['search_min']} letters of the name or the symbol.",
    "search_down": "Symbols cannot be searched just now. Try again in a minute.",
    "search_busy": "That was many searches in a minute. Wait a little, then search again.",
    "own_busy": "That was many changes to your list in a minute. Wait a little, then try again.",
    "own_down": "Your list cannot be read just now. Try again in a minute.",
    "part_busy": "That was many pages in a minute. Wait a little, then open it again.",
    "chart_busy": "That was many charts in a minute. Wait a little, then open it again.",
    "chart_down": "The chart cannot be opened just now. Try again in a minute.",
    "chain_down": "The option chain cannot be read just now. Try again in a minute.",
    "chain_expiry": "That expiry is not trading any more. Pick another one.",
    "scan_full": (
        f"One member can be given {_LIM['member_scans']} scans. Switch another one off first."
    ),
    "scans_down": "The scans cannot be read just now. Try again in a minute.",
    "journal_down": "The journal cannot be read just now. Try again in a minute.",
    "goal_full": (
        f"One member can be given {_LIM['member_goals']} goals. Switch another one off first."
    ),
    "goals_down": "The goals cannot be read just now. Try again in a minute.",
    "regime_down": "TRINETRA's reading cannot be read just now. Try again in a minute.",
    "household_down": "The household's total cannot be read just now. Try again in a minute.",
    "preview_only": (
        "You are only looking at what they see. This part works on their own phone alone, and "
        "nothing can be changed from here."
    ),
    "preview_suspended": "They are suspended, so they see nothing now. Resume them, then look again.",
}

GU: dict[str, str] = {
    "invalid": "આ સ્વીકારી શકાયું નહીં. જે લખ્યું છે તે તપાસીને ફરી પ્રયાસ કરો.",
    "signed_out": "આ ફોન પર તમે સાઇન આઉટ થયા છો.",
    "csrf": "આ પેજ જૂનું થઈ ગયું છે. તેને ફરી લોડ કરીને પ્રયાસ કરો.",
    "not_shared": "તમારી સાથે શેર કરેલું નથી.",
    "not_found": "આ હવે અહીં નથી; કદાચ બીજી સ્ક્રીન પરથી દૂર થયું હશે.",
    "conflict": "આ બીજી સ્ક્રીન પર બદલાયું છે. ફરી લોડ કરીને પ્રયાસ કરો.",
    "limit": "ફેમિલી વ્યૂમાં આટલું સમાઈ શકતું નથી.",
    "failed": "સર્વર પર કંઈક ખોટું થયું. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "not_ready": "ફેમિલી વ્યૂનો આ ભાગ હજી તૈયાર નથી.",
    "off": "સર્વર પર ફેમિલી વ્યૂ બંધ છે.",
    "busy": "ફેમિલી વ્યૂ અત્યારે વ્યસ્ત છે. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "viewer_unavailable": "ફેમિલી વ્યૂ અત્યારે ઉપલબ્ધ નથી. એકાઉન્ટ માલિકને પૂછો.",
    "own_full": (f"તમારી યાદીમાં {_LIM['own_symbols']} સુધી સિમ્બોલ રહી શકે છે. પહેલાં એક કાઢી નાખો."),
    "own_unknown": "આ સિમ્બોલ મળ્યો નહીં. ફરી શોધો અને પરિણામમાંથી પસંદ કરો.",
    "search_short": f"નામ કે સિમ્બોલના ઓછામાં ઓછા {_LIM['search_min']} અક્ષર લખો.",
    "search_down": "અત્યારે સિમ્બોલ શોધી શકાતા નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "search_busy": "એક મિનિટમાં ઘણી વાર શોધ્યું. થોડી વાર રહીને ફરી શોધો.",
    "own_busy": "એક મિનિટમાં તમારી યાદીમાં ઘણા ફેરફાર કર્યા. થોડી વાર રહીને ફરી પ્રયાસ કરો.",
    "own_down": "તમારી યાદી અત્યારે વાંચી શકાતી નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "part_busy": "એક મિનિટમાં ઘણાં પેજ ખોલ્યાં. થોડી વાર રહીને ફરી ખોલો.",
    "chart_busy": "એક મિનિટમાં ઘણા ચાર્ટ ખોલ્યા. થોડી વાર રહીને ફરી ખોલો.",
    "chart_down": "ચાર્ટ અત્યારે ખોલી શકાતો નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "chain_down": "ઓપ્શન ચેઇન અત્યારે વાંચી શકાતી નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "chain_expiry": "આ એક્સપાયરીનું ટ્રેડિંગ પૂરું થઈ ગયું છે. બીજી પસંદ કરો.",
    "scans_down": "સ્કેન અત્યારે વાંચી શકાતા નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "journal_down": "જર્નલ અત્યારે વાંચી શકાતું નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "goals_down": "લક્ષ્ય અત્યારે વાંચી શકાતાં નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "regime_down": "TRINETRA નું રીડિંગ અત્યારે વાંચી શકાતું નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "household_down": "ઘરનો કુલ આંકડો અત્યારે વાંચી શકાતો નથી. એક મિનિટ પછી ફરી પ્રયાસ કરો.",
    "preview_only": (
        "તમે માત્ર તેમને શું દેખાય છે તે જોઈ રહ્યા છો. આ ભાગ તેમના પોતાના ફોન પર જ ચાલે છે, અને "
        "અહીંથી કંઈ બદલી શકાતું નથી."
    ),
    "preview_suspended": "તેઓ સસ્પેન્ડ છે, તેથી અત્યારે તેમને કંઈ દેખાતું નથી. ફરી ચાલુ કરીને જુઓ.",
}

HI: dict[str, str] = {
    "invalid": "Yeh accept nahi hua. Jo likha hai, ek baar dekh lein aur phir try karein.",
    "signed_out": "Is phone par aapka sign-out ho gaya hai.",
    "csrf": "Yeh page purana ho gaya hai. Ise reload karke phir try karein.",
    "not_shared": "Yeh aapke saath share nahi kiya gaya hai.",
    "not_found": "Yeh ab yahan nahi hai; shayad doosri screen se hata diya gaya hai.",
    "conflict": "Yeh doosri screen par badal gaya hai. Reload karke phir try karein.",
    "limit": "Family view mein itna allowed nahi hai.",
    "failed": "Server par kuch gadbad ho gayi. Ek minute baad phir try karein.",
    "not_ready": "Family view ka yeh hissa abhi taiyaar nahi hai.",
    "off": "Family view server par band hai.",
    "busy": "Family view abhi busy hai. Ek minute ruk kar phir try karein.",
    "viewer_unavailable": "Family view abhi nahi khul raha. Account owner se pooch lein.",
    "own_full": f"Aapki list mein {_LIM['own_symbols']} symbols tak aate hain. Pehle ek hata dein.",
    "own_unknown": "Yeh symbol nahi mila. Phir se search karein aur results mein se chunein.",
    "search_short": f"Naam ya symbol ke kam se kam {_LIM['search_min']} letter likhein.",
    "search_down": "Abhi symbol search nahi ho raha. Ek minute baad phir try karein.",
    "search_busy": "Ek minute mein bahut baar search ho gaya. Thoda ruk kar phir search karein.",
    "own_busy": "Ek minute mein aapki list bahut baar badli gayi. Thoda ruk kar phir try karein.",
    "own_down": "Aapki list abhi nahi khul rahi. Ek minute baad phir try karein.",
    "part_busy": "Ek minute mein bahut saare page khul gaye. Thoda ruk kar phir kholein.",
    "chart_busy": "Ek minute mein bahut saare chart khul gaye. Thoda ruk kar phir kholein.",
    "chart_down": "Chart abhi nahi khul raha. Ek minute baad phir try karein.",
    "chain_down": "Option chain abhi nahi khul rahi. Ek minute baad phir try karein.",
    "chain_expiry": "Is expiry mein ab trading nahi hoti. Koi doosri chunein.",
    "scans_down": "Scans abhi nahi khul rahe. Ek minute baad phir try karein.",
    "journal_down": "Journal abhi nahi khul raha. Ek minute baad phir try karein.",
    "goals_down": "Goals abhi nahi khul rahe. Ek minute baad phir try karein.",
    "regime_down": "TRINETRA ki reading abhi nahi mil rahi. Ek minute baad phir try karein.",
    "household_down": "Family ka total abhi nahi mil raha. Ek minute baad phir try karein.",
    "preview_only": (
        "Aap sirf dekh rahe hain ki unhe kya dikhta hai. Yeh hissa sirf unke apne phone par "
        "chalta hai, aur yahan se kuch badla nahi ja sakta."
    ),
    "preview_suspended": (
        "Unka account abhi suspend hai, isliye unhe kuch nahi dikhta. Account phir se chalu "
        "karke dekhein."
    ),
}

#: The sentences of each language beside English.
IN_LANGUAGE: dict[str, dict[str, str]] = {"gu": GU, "hi": HI}

#: The one sentence for a refused share of a part of the books (review H1 of v0.12.0): the family
#: service's ``share_set`` and OpenAlgo's owner bridge both answer it, and the Family page shows it.
BOOK_SHARE_REFUSED = WORDS["book_share"]


def say(key: str, **facts: str) -> str:
    """The sentence ``key``, with ``facts`` put in (``locked`` takes ``time``, as 19:05)."""
    text = WORDS[key]
    return text.format(**facts) if facts else text


def in_language(key: str, language: str | None, **facts: str) -> str:
    """``say`` in the member's language where it has the sentence (``IN_LANGUAGE``), else in
    English."""
    text = IN_LANGUAGE.get(language or "", {}).get(key)
    if text is None:
        return say(key, **facts)
    return text.format(**facts) if facts else text

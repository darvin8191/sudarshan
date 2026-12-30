"""Every line the family bot and the family's notifications say, in English, Gujarati and Hinglish
(M16.4, M1.15, M20.5; design 2.6).

One row per line id: ``(English, Gujarati, Hinglish)``. A member reads the column of their language
(the owner sets it on the member card, the member in Settings or with ``/language``); the app
itself stays in English. A test holds every row to every column, the same ``{facts}`` in each, and
no icon or emoji in any. The name is "सुदर्शन / SUDARSHAN · Family" in all: it is the bot's name,
not a sentence. Numbers are written the Indian way (1,23,456.50) with a true minus (U+2212), in
the same digits for every language, as the member's apps show prices.

Hinglish (v0.29.0) is Hindi in Latin letters as a relative writes it on WhatsApp: short, "aap",
"bhav" for a price, "phir try karein" for "try again", and the trading words, the days and the
months left in English. Its code is ``hi``, as TRINETRA's explanations have it
(``sudarshan/signals/contract.py``). A language this code does not know reads English.

Nothing here does I/O; nothing here names a member.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from sudarshan.autologin.schedule import IST

from .contract import LANGUAGES
from .errors import FamilyError

HEADER = "सुदर्शन / SUDARSHAN · Family"
MINUS = "−"
SEP = " · "

LINES: dict[str, tuple[str, str, str]] = {
    # ---- linking ----
    "link_first": (
        "Open सुदर्शन / SUDARSHAN on your phone, Settings, Link Telegram, and tap the link there.",
        "તમારા ફોનમાં सुदर्शन / SUDARSHAN ખોલો, Settings માં Link Telegram દબાવો, અને ત્યાંની લિંક ખોલો.",
        "Apne phone mein सुदर्शन / SUDARSHAN kholein, Settings mein Link Telegram dabayein, phir "
        "wahan ka link kholein.",
    ),
    "linked": (
        "This chat is now linked to your family account. Send /help to see what it shows.",
        "આ ચેટ હવે તમારા ફેમિલી એકાઉન્ટ સાથે જોડાઈ ગઈ છે. શું જોઈ શકાય તે જાણવા /help મોકલો.",
        "Yeh chat ab aapke family account se jud gayi hai. Ismein kya kya dekh sakte hain, yeh "
        "jaanne ke liye /help bhejein.",
    ),
    "already_linked": (
        "This chat is already linked to a family account. Send /stop first to link it again.",
        "આ ચેટ પહેલેથી જ એક ફેમિલી એકાઉન્ટ સાથે જોડાયેલી છે. ફરી જોડવા માટે પહેલાં /stop મોકલો.",
        "Yeh chat pehle se ek family account se judi hui hai. Phir se jodna ho to pehle /stop "
        "bhejein.",
    ),
    "unlinked": (
        "This chat is no longer linked to सुदर्शन / SUDARSHAN.",
        "આ ચેટ હવે सुदर्शन / SUDARSHAN સાથે જોડાયેલી નથી.",
        "Yeh chat ab सुदर्शन / SUDARSHAN se judi hui nahi hai.",
    ),
    # ---- the one answer to anything outside the table ----
    "refusal": (
        "This bot only shows information. It cannot place, change or cancel an order.",
        "આ બોટ માત્ર માહિતી બતાવે છે. તે ઓર્ડર મૂકી, બદલી કે રદ કરી શકતો નથી.",
        "Yeh bot sirf jaankari dikhata hai. Isse koi order na lag sakta hai, na badal sakta hai, "
        "na cancel ho sakta hai.",
    ),
    "help": (
        "/status: the market and the indices\n"
        "/positions: the account owner's positions\n"
        "/holdings: the account owner's holdings\n"
        "/orders: today's orders, when they are shared with you\n"
        "/portfolio: the portfolios shared with you\n"
        "/quiet on or /quiet off: quiet hours for the daily summary\n"
        "/language en, /language gu or /language hi: English, Gujarati or Hinglish\n"
        "/stop: unlink this chat",
        "/status: બજાર અને ઇન્ડેક્સ\n"
        "/positions: એકાઉન્ટ માલિકની પોઝિશન\n"
        "/holdings: એકાઉન્ટ માલિકના હોલ્ડિંગ્સ\n"
        "/orders: આજના ઓર્ડર, જો તમારી સાથે શેર કરેલા હોય\n"
        "/portfolio: તમારી સાથે શેર કરેલા પોર્ટફોલિયો\n"
        "/quiet on અથવા /quiet off: રોજના સારાંશ માટે શાંત સમય\n"
        "/language en, /language gu અથવા /language hi: અંગ્રેજી, ગુજરાતી કે હિંગ્લિશ\n"
        "/stop: આ ચેટનું જોડાણ દૂર કરો",
        "/status: market aur index ka haal\n"
        "/positions: account owner ki Positions\n"
        "/holdings: account owner ki Holdings\n"
        "/orders: aaj ke Orders, agar aapke saath share kiye hon\n"
        "/portfolio: aapke saath share kiye hue portfolio\n"
        "/quiet on ya /quiet off: roz ke hisaab ke liye quiet hours\n"
        "/language en, /language gu ya /language hi: English, Gujarati ya Hinglish\n"
        "/stop: is chat ka link hatane ke liye",
    ),
    "paused": (
        "The account owner has paused your family account. Nothing is shown until it is resumed.",
        "એકાઉન્ટ માલિકે તમારું ફેમિલી એકાઉન્ટ અટકાવ્યું છે. ફરી શરૂ થાય ત્યાં સુધી કંઈ બતાવાશે નહીં.",
        "Account owner ne aapka family account rok diya hai. Phir se chalu hone tak kuch nahi "
        "dikhega.",
    ),
    "not_active": (
        "Your family account is not active right now. Ask the account owner.",
        "તમારું ફેમિલી એકાઉન્ટ અત્યારે ચાલુ નથી. એકાઉન્ટ માલિકને પૂછો.",
        "Aapka family account abhi chalu nahi hai. Account owner se pooch lein.",
    ),
    # ---- what a book answer can say instead of figures ----
    "not_shared": (
        "Not shared with you.",
        "તમારી સાથે શેર કરેલું નથી.",
        "Yeh aapke saath share nahi kiya gaya hai.",
    ),
    "orders_hidden": (
        "Orders are not shared with you.",
        "ઓર્ડર તમારી સાથે શેર કરેલા નથી.",
        "Orders aapke saath share nahi kiye gaye hain.",
    ),
    "not_ready": (
        "This part of the family view is not ready yet.",
        "ફેમિલી વ્યૂનો આ ભાગ હજી તૈયાર નથી.",
        "Family view ka yeh hissa abhi taiyaar nahi hai.",
    ),
    "unreachable": (
        "The account cannot be read right now. Try again in a minute.",
        "અત્યારે એકાઉન્ટ વાંચી શકાતું નથી. એક મિનિટ પછી ફરી પ્રયત્ન કરો.",
        "Account ki jaankari abhi nahi mil rahi. Ek minute baad phir try karein.",
    ),
    "portfolio_off": (
        "The portfolio service is switched off on the server.",
        "સર્વર પર પોર્ટફોલિયો સેવા બંધ છે.",
        "Portfolio service server par band hai.",
    ),
    "figures_from": ("Figures from {time}.", "{time} ના આંકડા.", "Yeh figures {time} ke hain."),
    "closed_from": (
        "Market closed · figures from {time}.",
        "બજાર બંધ · {time} ના આંકડા.",
        "Market band hai · yeh figures {time} ke hain.",
    ),
    "budget_from": (
        "Figures from {time}. They refresh in a minute.",
        "{time} ના આંકડા. એક મિનિટમાં તાજા થશે.",
        "Yeh figures {time} ke hain. Ek minute mein naye aa jayenge.",
    ),
    "no_figures": (
        "No figures yet. They refresh in a minute.",
        "હજી આંકડા નથી. એક મિનિટમાં આવશે.",
        "Abhi figures nahi aaye. Ek minute mein aa jayenge.",
    ),
    # ---- the book answers ----
    "positions": ("Positions", "પોઝિશન", "Positions"),
    "positions_none": (
        "No open positions.",
        "કોઈ ખુલ્લી પોઝિશન નથી.",
        "Koi open position nahi hai.",
    ),
    "holdings": ("Holdings", "હોલ્ડિંગ્સ", "Holdings"),
    "holdings_none": ("No holdings.", "કોઈ હોલ્ડિંગ નથી.", "Holdings mein abhi kuch nahi hai."),
    "orders": ("Orders today", "આજના ઓર્ડર", "Aaj ke Orders"),
    "orders_none": ("No orders today.", "આજે કોઈ ઓર્ડર નથી.", "Aaj koi order nahi hai."),
    "portfolio": ("Shared portfolios", "શેર કરેલા પોર્ટફોલિયો", "Share kiye hue portfolio"),
    "portfolio_none": (
        "No portfolio is shared with you yet. Ask the account owner.",
        "હજી કોઈ પોર્ટફોલિયો તમારી સાથે શેર કરેલો નથી. એકાઉન્ટ માલિકને પૂછો.",
        "Abhi koi portfolio aapke saath share nahi kiya gaya. Account owner se pooch lein.",
    ),
    "more_rows": (
        "and {count} more: open the app to see them all.",
        "અને બીજા {count}: બધા જોવા એપ ખોલો.",
        "aur {count} baaki hain: sab dekhne ke liye app kholein.",
    ),
    "long": ("Long", "લોંગ", "Long"),
    "short": ("Short", "શોર્ટ", "Short"),
    "sold": ("Sold from holdings", "હોલ્ડિંગમાંથી વેચ્યા", "Holdings se beche"),
    "closed": ("Closed", "બંધ", "Closed"),
    "buy": ("Buy", "ખરીદી", "Buy"),
    "sell": ("Sell", "વેચાણ", "Sell"),
    "qty": ("Qty {qty}", "જથ્થો {qty}", "Qty {qty}"),
    "pnl": ("P&L {amount}", "નફો/નુકસાન {amount}", "P&L {amount}"),
    "value": ("Value {amount}", "મૂલ્ય {amount}", "Value {amount}"),
    "today": ("Today {amount}", "આજે {amount}", "Aaj {amount}"),
    # ---- /status ----
    "realtime": ("Real-time", "રિયલ-ટાઇમ", "Real-time"),
    "reconnecting": ("Reconnecting", "ફરી જોડાઈ રહ્યું છે", "Phir se connect ho raha hai"),
    "market_open": ("Market open", "બજાર ખુલ્લું", "Market khula hai"),
    "market_closed": ("Market closed", "બજાર બંધ", "Market band hai"),
    "indices_unavailable": (
        "Index prices are not available right now.",
        "અત્યારે ઇન્ડેક્સના ભાવ ઉપલબ્ધ નથી.",
        "Index ke bhav abhi nahi mil rahe.",
    ),
    "next_day": (
        "Next trading day: {day}",
        "આગળનો ટ્રેડિંગ દિવસ: {day}",
        "Agla trading day: {day}",
    ),
    # ---- /quiet and /language ----
    "quiet_on": (
        "Quiet hours are on: {start} to {end}. Sign-in notices still arrive.",
        "શાંત સમય ચાલુ છે: {start} થી {end}. સાઇન-ઇન સૂચનાઓ તો પણ આવશે.",
        "Quiet hours chalu hain: {start} se {end} tak. Sign-in ke notice tab bhi aayenge.",
    ),
    "quiet_off": (
        "Quiet hours are off. The daily summary arrives when it is ready.",
        "શાંત સમય બંધ છે. રોજનો સારાંશ તૈયાર થાય ત્યારે આવશે.",
        "Quiet hours band hain. Roz ka hisaab taiyaar hote hi aa jayega.",
    ),
    "quiet_usage": (
        "Send /quiet on or /quiet off.",
        "/quiet on અથવા /quiet off મોકલો.",
        "/quiet on ya /quiet off bhejein.",
    ),
    "language_set": (
        "Messages from this bot are now in English.",
        "આ બોટના સંદેશા હવે ગુજરાતીમાં આવશે.",
        "Ab is bot ke messages Hinglish mein aayenge.",
    ),
    "language_usage": (
        "Send /language en for English, /language gu for Gujarati or /language hi for Hinglish.",
        "અંગ્રેજી માટે /language en, ગુજરાતી માટે /language gu અથવા હિંગ્લિશ માટે /language hi મોકલો.",
        "English ke liye /language en, Gujarati ke liye /language gu ya Hinglish ke liye "
        "/language hi bhejein.",
    ),
    # ---- the daily summary (F10) ----
    "digest_title": ("Today's summary · {day}", "આજનો સારાંશ · {day}", "Aaj ka hisaab · {day}"),
    "digest_positions": (
        "Positions: {open} open · {long} long · {short} short",
        "પોઝિશન: {open} ખુલ્લી · {long} લોંગ · {short} શોર્ટ",
        "Positions: {open} open · {long} long · {short} short",
    ),
    "digest_positions_none": (
        "Positions: none open",
        "પોઝિશન: કોઈ ખુલ્લી નથી",
        "Positions: koi open nahi",
    ),
    "digest_holdings": (
        "Holdings today: {amount}",
        "હોલ્ડિંગ્સ આજે: {amount}",
        "Holdings aaj: {amount}",
    ),
    "digest_trades": ("Trades today: {count}", "આજના ટ્રેડ: {count}", "Aaj ke trades: {count}"),
    "digest_won_lost": (
        "won {won} · lost {lost}",
        "નફામાં {won} · નુકસાનમાં {lost}",
        "{won} profit mein · {lost} loss mein",
    ),
    # ---- sign-in notices to the member (never quiet) ----
    "notice_new_device": (
        "A new phone signed in to your family account: {device}, {time}. Not you? Sign out "
        "everywhere in Settings and tell the account owner.",
        "તમારા ફેમિલી એકાઉન્ટમાં નવા ફોનથી સાઇન-ઇન થયું: {device}, {time}. તમે નથી? Settings માં "
        "Sign out everywhere દબાવો અને એકાઉન્ટ માલિકને જણાવો.",
        "Aapke family account mein ek naye phone se sign-in hua hai: {device}, {time}. Agar yeh "
        "aapne nahi kiya, to Settings mein Sign out everywhere dabayein aur account owner ko "
        "batayein.",
    ),
    "notice_lockout": (
        "Your family sign-in was locked after {attempts} wrong attempts. Try again at {time}. "
        "Not you? Tell the account owner.",
        "{attempts} ખોટા પ્રયત્નો પછી તમારું ફેમિલી સાઇન-ઇન અટકાવાયું છે. {time} પછી ફરી પ્રયત્ન "
        "કરો. તમે નથી? એકાઉન્ટ માલિકને જણાવો.",
        "{attempts} baar galat details daalne ke baad aapka family sign-in lock ho gaya hai. "
        "{time} ke baad phir try karein. Agar yeh aapne nahi kiya, to account owner ko batayein.",
    ),
    # ---- the test send (F10) ----
    "test_push": (
        "This is a test. Notifications from the family view reach this phone.",
        "આ એક ટેસ્ટ છે. ફેમિલી વ્યૂની સૂચનાઓ આ ફોન પર આવે છે.",
        "Yeh ek test hai. Family view ke notifications is phone par aa rahe hain.",
    ),
    "test_telegram": (
        "This is a test. Messages from the family view reach this chat.",
        "આ એક ટેસ્ટ છે. ફેમિલી વ્યૂના સંદેશા આ ચેટમાં આવે છે.",
        "Yeh ek test hai. Family view ke messages is chat mein aa rahe hain.",
    ),
}

#: What the family pages read from the channels' routes: English only, as the app is.
PAGE: dict[str, str] = {
    "bot_not_set_up": "The family bot is not set up on the server yet. Ask the account owner.",
    "push_not_set_up": "Notifications are not set up on the server yet. Ask the account owner.",
    "quiet_rule": "Quiet hours need a start and an end time, like 21:00 and 08:00.",
    "test_busy": "A test was sent a moment ago. Try again in a few seconds.",
    "test_sent": "Sent {time}",
    "test_push_off": "Not sent: notifications are off on this phone",
    "test_push_no_server": "Not sent: notifications are not set up on the server",
    "test_failed": "Not sent: {reason}",
    "test_not_linked": "Not linked",
    "test_bot_down": "Not sent: the family bot is not running on the server",
    "test_blocked": "Not sent: the bot is blocked in this chat. Unblock it in Telegram, then try again.",
    "test_later": "Not sent: Telegram did not take the message. Try again in a minute.",
}


class Refused(FamilyError):
    """A refusal of a channel's route with a sentence of the channels' own (``PAGE``): the code
    gives the status, the sentence is what the page shows."""

    def __init__(self, code: str, text: str, *, field: str | None = None):
        super().__init__(code, field=field)
        self.args = (text,)


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
#: One row a language, in the order of ``LANGUAGES``.
DAYS = (_DAYS, ("સોમ", "મંગળ", "બુધ", "ગુરુ", "શુક્ર", "શનિ", "રવિ"), _DAYS)
MONTHS = (
    _MONTHS,
    ("જાન્યુ", "ફેબ્રુ", "માર્ચ", "એપ્રિલ", "મે", "જૂન", "જુલાઈ", "ઑગસ્ટ", "સપ્ટે", "ઑક્ટો", "નવે",
     "ડિસે"),
    _MONTHS,
)  # fmt: skip


def column(language: str | None) -> int:
    """The column of a language in ``LINES``; one this code does not know reads English."""
    return LANGUAGES.index(language) if language in LANGUAGES else 0


def tag(language: str | None) -> str:
    """The language as a notification names it to the phone: Hinglish is Hindi in Latin letters."""
    return "hi-Latn" if language == "hi" else language or "en"


def say(line: str, language: str | None = "en", **facts: object) -> str:
    """Line ``line`` in the member's language, with ``facts`` put in."""
    text = LINES[line][column(language)]
    return text.format(**facts) if facts else text


def every(line: str, **facts: object) -> str:
    """Line ``line`` in every language, English first: for a chat whose member is not known yet."""
    return "\n".join(text.format(**facts) if facts else text for text in LINES[line])


# ---- numbers, money, times and days --------------------------------------------------------------
def grouped(number: int) -> str:
    """Indian digit grouping of a whole number: 3,993; 1,00,000; 24,19,200."""
    digits = str(abs(int(number)))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        head, groups = head[:-2], [head[-2:], *groups]
    text = ",".join([part for part in (head, *groups) if part] + [tail])
    return (MINUS if number < 0 else "") + text


def _rupees(paise: int) -> str:
    whole, part = divmod(abs(int(paise)), 100)
    return f"₹{grouped(whole)}.{part:02d}"


def money(paise: int) -> str:
    """A signed amount of money: +₹1,234.50, −₹1,234.50, ₹0.00."""
    sign = "+" if paise > 0 else MINUS if paise < 0 else ""
    return sign + _rupees(paise)


def _half_away(numerator: int, denominator: int) -> int:
    whole, rest = divmod(abs(numerator), denominator)
    if 2 * rest >= denominator:
        whole += 1
    return whole if numerator >= 0 else -whole


def price(price_u: int) -> str:
    """A price (rupees x 10^4, the portfolio's ``*_price_u``) to the paisa: ₹1,010.05."""
    return _rupees(_half_away(int(price_u), 100))


def quantity(qty_u: int) -> str:
    """A quantity (units x 10^6, the portfolio's ``qty_u``) without its sign: 100, 109.459."""
    whole, part = divmod(abs(int(qty_u)), 1_000_000)
    if not part:
        return grouped(whole)
    return f"{grouped(whole)}.{f'{part:06d}'.rstrip('0')}"


def percent(value: float) -> str:
    """A signed percentage to two places: +0.42%, −1.05%."""
    sign = "+" if value > 0 else MINUS if value < 0 else ""
    return f"{sign}{abs(value):.2f}%"


def level(value: float) -> str:
    """An index level or a price given in rupees: 24,310.55."""
    hundredths = round(abs(float(value)) * 100)
    whole, part = divmod(hundredths, 100)
    return (MINUS if value < 0 else "") + f"{grouped(whole)}.{part:02d}"


def clock(at_ms: int) -> str:
    """An instant as a member reads it in India: 15:40:12."""
    return datetime.fromtimestamp(at_ms / 1000, UTC).astimezone(IST).strftime("%H:%M:%S")


def minutes(at_ms: int) -> str:
    """An instant to the minute: 19:05."""
    return datetime.fromtimestamp(at_ms / 1000, UTC).astimezone(IST).strftime("%H:%M")


def day_words(day: date, language: str | None = "en") -> str:
    """A day as the summary names it: Mon 16 Nov, સોમ 16 નવે."""
    side = column(language)
    return f"{DAYS[side][day.weekday()]} {day.day} {MONTHS[side][day.month - 1]}"

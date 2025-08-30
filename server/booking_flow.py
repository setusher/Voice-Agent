# server/booking_flow.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, Tuple
from datetime import datetime, date
import re
import dateparser
# add at top with the other imports
from dateparser.search import search_dates
from datetime import datetime, date


from hotel_kb import availability, format_quote_opt

IST = None  # keep naive dates; we only need calendar logic

def _parse_date(text: str) -> Optional[date]:
    """
    Robust date extractor:
    1) Try parsing the whole string.
    2) If that fails, search for any date substring and take the first hit.
    """
    settings = {
        "PREFER_DATES_FROM": "future",
        "RETURN_AS_TIMEZONE_AWARE": False,
        "RELATIVE_BASE": datetime.now(),  # handle 'next Tuesday', 'a week from now', etc.
    }
    # 1) whole-string parse
    dt = dateparser.parse(text, settings=settings)
    if dt:
        return dt.date()
    # 2) search inside the sentence
    hits = search_dates(text, settings=settings)
    if hits:
        # pick the first plausible match
        return hits[0][1].date()
    return None


def _parse_int(text: str) -> Optional[int]:
    m = re.search(r"\d+", text)
    return int(m.group()) if m else None

def _parse_phone(text: str) -> Optional[str]:
    digits = re.sub(r"\D", "", text)
    return digits if len(digits) >= 8 else None

@dataclass
class BookingState:
    step: str = "idle"
    checkin: Optional[date] = None
    checkout: Optional[date] = None
    adults: Optional[int] = None
    children: int = 0
    selected_room: Optional[str] = None
    name: Optional[str] = None
    phone: Optional[str] = None
    quotes: Dict[str, Dict[str, Any]] = field(default_factory=dict)

def reset_state(s: BookingState) -> None:
    s.__dict__.update(BookingState().__dict__)

def start(s: BookingState) -> str:
    s.step = "await_checkin"
    return "Great—let’s get you booked. What’s your check-in date?"

def handle(s: BookingState, user: str) -> str:
    u = user.strip()

    if s.step == "await_checkin":
        d = _parse_date(u)
        if not d:
            return "I didn’t catch the date. Try something like “next Tuesday” or “5 September”."
        s.checkin = d
        s.step = "await_checkout"
        return f"Got it! And your **check-out date**?"

    if s.step == "await_checkout":
        d = _parse_date(u)
        if not d or not s.checkin or d <= s.checkin:
            return "Please give a check-out date after check-in date."
        s.checkout = d
        s.step = "await_adults"
        return "How many adults will be staying?"

    if s.step == "await_adults":
        n = _parse_int(u)
        if not n or n < 1:
            return "Please tell me the number of adults."
        s.adults = n
        s.step = "await_children"
        return "Any children traveling? If none, say 0."

    if s.step == "await_children":
        n = _parse_int(u)
        s.children = n or 0
        # build quotes
        opts = availability(s.checkin, s.checkout, s.adults)
        s.quotes = {q["room"].lower(): q for q in opts}
        if not opts:
            s.step = "idle"
            return "Sorry, we’re fully booked for those dates. Would you like different dates?"
        s.step = "await_room_choice"
        top = "\n".join(f"- {format_quote_opt(q)}" for q in opts[:3])
        return (
            "Here are the best options I can hold right now:\n"
            f"{top}\n"
            "Which room would you like—Deluxe, Premier, Suite, or Cozy?"
        )

    if s.step == "await_room_choice":
        key = u.lower().strip()
        # accept short choices like 'deluxe' or full 'deluxe room'
        key = key.replace(" room", "")
        if key not in s.quotes:
            return "Please pick **Deluxe**, **Premier**, **Suite**, or **Cozy**."
        s.selected_room = s.quotes[key]["room"]
        s.step = "collect_name"
        return "Perfect. May I have your full name?"

    if s.step == "collect_name":
        if len(u) < 3:
            return "Could you repeat your full name, please?"
        s.name = u
        s.step = "collect_phone"
        return "Thanks. And your **contact number**?"

    if s.step == "collect_phone":
        ph = _parse_phone(u)
        if not ph:
            return "Please share a valid **phone number** (digits only)."
        s.phone = ph
        s.step = "confirm_hold"
        q = s.quotes[s.selected_room.lower()]
        return (
            f"Great, {s.name}. I can place a **complimentary 20-minute hold** on the "
            f"{q['room']}"
            f"for **{q['nights']} night(s)** at **₹{q['total']:,} incl tax**.\n"
            "Shall I go ahead and **hold** this and arrange a callback from reservations?"
        )

    if s.step == "confirm_hold":
        if any(x in u.lower() for x in ["yes", "go ahead", "confirm", "hold", "ok", "okay", "sure"]):
            s.step = "idle"
            return "Done! Your room is on a 20-minute courtesy hold. Our team will call you shortly to finalize payment."
        else:
            s.step = "idle"
            return "No worries. I’ve saved the quote. Ping me when you’re ready to hold or if you want different dates."

    # fallback for unexpected states
    return "I can help you book a room. Say **reservation** to begin."

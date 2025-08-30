# server/hotel_kb.py
from __future__ import annotations
from typing import Dict, Any, Optional, List
from datetime import date, timedelta

HOTEL: Dict[str, Any] = {
    "name": "Snore & Snooze",
    "tagline": "smart, cozy stays in the city centre",
    "address": "Near City Centre, Main Street",
    "wifi": "Free high-speed Wi-Fi throughout the property",
    "parking": "Complimentary self-parking for guests",
    "pets": "Sorry, pets are not allowed",
    "checkin": "2:00 PM",
    "checkout": "11:00 AM",
    "late_checkout": "Subject to availability (up to 1:00 PM)",
    # Room catalog (base rates are pre-tax, in INR)
    "rooms": {
        "Cozy":   {"max_adults": 2, "base": 4999, "desc": "Queen bed, city view"},
        "Deluxe": {"max_adults": 2, "base": 6499, "desc": "King bed, city/rooftop view"},
        "Premier":{"max_adults": 2, "base": 8275, "desc": "King bed, lounge access, business perks"},
        "Suite":  {"max_adults": 3, "base": 9999, "desc": "King + lounge, rooftop view"},
    },
    # Amenities guests often ask before booking
    "amenities": {
        "pool": {"hours": "7:00 AM – 10:00 PM", "type": "rooftop, heated"},
        "spa":  {"hours": "10:00 AM – 8:00 PM", "note": "Advance booking recommended"},
        "gym":  {"hours": "24/7"},
        "dining": {
            "breakfast": "7:00 – 10:30 AM",
            "lunch": "12:00 – 3:00 PM",
            "dinner": "7:00 – 11:00 PM",
            "cafe": "Lobby café open 24/7",
        },
    },
    # Tax config
    "tax_rate": 0.18,  # 18% GST
}

def intro_message() -> str:
    # short, crisp, catchy
    return f"Good morning! You’ve reached {HOTEL['name']} — {HOTEL['tagline']}. Ready to book your stay?"

def kb_as_text() -> str:
    a = HOTEL
    lines = [
        f"Name: {a['name']}",
        f"Tagline: {a['tagline']}",
        f"Address: {a['address']}",
        f"Check-in: {a['checkin']}  |  Check-out: {a['checkout']}  |  Late: {a['late_checkout']}",
        f"Wi-Fi: {a['wifi']}  |  Parking: {a['parking']}  |  Pets: {a['pets']}",
        f"Amenities: Pool ({a['amenities']['pool']['type']}), Spa ({a['amenities']['spa']['hours']}), Gym ({a['amenities']['gym']['hours']}), Dining (B {a['amenities']['dining']['breakfast']}, L {a['amenities']['dining']['lunch']}, D {a['amenities']['dining']['dinner']}, Café 24/7)",
        "Rooms: " + ", ".join([f"{k} (₹{v['base']}+)" for k, v in a["rooms"].items()]),
    ]
    return "\n".join(lines)

# --- Simple availability + quoting (demo-friendly) ---

def _nights(checkin: date, checkout: date) -> int:
    return max((checkout - checkin).days, 0)

def nightly_rate(room: str, when: date) -> int:
    """Demo rule: +10% on Fri/Sat; otherwise base."""
    base = HOTEL["rooms"][room]["base"]
    if when.weekday() in (4, 5):  # Fri(4), Sat(5)
        return int(round(base * 1.10))
    return base

def quote_room(room: str, checkin: date, checkout: date, adults: int) -> Optional[Dict[str, Any]]:
    if room not in HOTEL["rooms"]:
        return None
    if adults > HOTEL["rooms"][room]["max_adults"]:
        return None
    n = _nights(checkin, checkout)
    if n <= 0:
        return None
    nightly = []
    d = checkin
    for _ in range(n):
        nightly.append(nightly_rate(room, d))
        d += timedelta(days=1)
    subtotal = sum(nightly)
    tax = int(round(subtotal * HOTEL["tax_rate"]))
    total = subtotal + tax
    return {
        "room": room,
        "nights": n,
        "nightly": nightly,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "desc": HOTEL["rooms"][room]["desc"],
        "max_adults": HOTEL["rooms"][room]["max_adults"],
    }

def availability(checkin: date, checkout: date, adults: int) -> List[Dict[str, Any]]:
    """Demo: assume we always have inventory; filter only by occupancy."""
    out: List[Dict[str, Any]] = []
    for room in ("Deluxe", "Premier", "Suite", "Cozy"):
        q = quote_room(room, checkin, checkout, adults)
        if q:
            out.append(q)
    # sort by total asc
    return sorted(out, key=lambda x: x["total"])

def format_quote_opt(q: Dict[str, Any]) -> str:
    per = f"₹{q['subtotal']:,}+tax"
    tot = f"₹{q['total']:,} incl tax"
    return f"{q['room']} — {q['desc']} — {q['nights']} night(s): {per} ({tot})"

# Quick KB answers (still useful during the flow)
def answer_from_kb(q: str) -> Optional[str]:
    t = q.lower()
    h = HOTEL
    if any(k in t for k in ["checkin", "check-in", "check in"]):
        return f"Check-in starts at {h['checkin']}."
    if any(k in t for k in ["checkout", "check-out", "check out"]):
        return f"Check-out is {h['checkout']}. {h['late_checkout']}"
    if "wifi" in t or "internet" in t:
        return h["wifi"]
    if "parking" in t or "park" in t:
        return h["parking"]
    if "pet" in t or "dog" in t or "cat" in t:
        return h["pets"]
    if "pool" in t or "swim" in t:
        p = h["amenities"]["pool"]
        return f"{p['type']} pool, hours {p['hours']}."
    if "spa" in t:
        s = h["amenities"]["spa"]
        return f"Spa hours {s['hours']}. {s['note']}"
    if "gym" in t:
        return f"Gym is {h['amenities']['gym']['hours']}."
    return None

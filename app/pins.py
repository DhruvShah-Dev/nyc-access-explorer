"""Map pins: one teardrop per place type, in its sector's color, with an icon inside.

Icons are from Maki (CC0, github.com/mapbox/maki); files starting with x- were drawn for this project.
"""
import base64
import re
from pathlib import Path

from config import SECTORS

ICONS = Path(__file__).parent / "assets" / "icons"
ICON = {
    "Hospitals": "hospital", "Primary care clinics": "doctor", "Community health centers": "heart",
    "Urgent care": "defibrillator", "Dentists": "dentist", "Optometrists": "optician", "Ophthalmologists": "x-eye",
    "Pharmacies": "pharmacy", "Mental health clinics": "x-talk", "Nursing homes": "home",
    "Subway stations": "rail-metro", "Step-free subway stations": "wheelchair", "Bus stops": "bus",
    "Frequent bus stops": "bus", "Commuter rail": "rail", "Ferry landings": "ferry", "Bike share": "bicycle-share",
    "Child care": "x-baby", "Pre-K": "x-blocks", "Elementary schools": "school", "Middle schools": "school",
    "High schools": "school", "Special education": "star", "Colleges & universities": "college",
    "Trade & business schools": "hardware", "Supermarkets": "grocery", "Small groceries": "convenience",
    "Farmers markets": "farm", "Food pantries & kitchens": "x-bowl", "Restaurants": "restaurant",
    "Police stations": "police", "Firehouses": "fire-station", "Ambulance stations": "x-ambulance",
    "Libraries": "library", "Parks": "park", "Playgrounds": "playground", "Community gardens": "garden",
    "Senior centers": "x-cane", "Community centers": "town-hall", "Museums": "museum", "Public restrooms": "toilet",
    "Banks": "bank",
}
W, H, COLS = 96, 120, 9
HERE = "You are here"


def ink(sector):
    """The sector's dark shade: white icons stay readable on it."""
    return SECTORS[sector]["ramp"][3]


def glyph(name):
    svg = (ICONS / f"{name}.svg").read_text(encoding="utf-8")
    return re.sub(r"<\?xml.*?\?>|<!--.*?-->|</?svg[^>]*>", "", svg, flags=re.S)


def pin(color, inner):
    return (f'<ellipse cx="48" cy="112" rx="15" ry="4.500" fill="#000" opacity=".28"/>'
            f'<path d="M48 4C25.900 4 8 21.500 8 43.200 8 71 48 112 48 112s40-41 40-68.800C88 21.500 70.100 4 48 4z" '
            f'fill="{color}" stroke="#fff" stroke-width="5"/>{inner}')


def cells():
    out = {t: pin(ink(s), f'<g fill="#fff" transform="translate(22.500 18) scale(3.400)">{glyph(ICON[t])}</g>')
           for s, v in SECTORS.items() for t in v["types"]}
    out[HERE] = pin("#d93025", '<circle cx="48" cy="43" r="14" fill="#fff"/>')
    return out


def atlas():
    """(image as a data address, position of each pin in it) for a deck.gl IconLayer."""
    c = cells()
    body, where = "", {}
    for i, (t, art) in enumerate(c.items()):
        x, y = i % COLS * W, i // COLS * H
        body += f'<g transform="translate({x} {y})">{art}</g>'
        where[t] = {"x": x, "y": y, "width": W, "height": H, "anchorX": W // 2, "anchorY": 112}
    w, h = COLS * W, -(-len(c) // COLS) * H
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{body}</svg>'
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode(), where


def small(kind, size=22):
    """One pin as a small image for lists and legends."""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="4 0 88 120">{cells()[kind]}</svg>'
    return f'<img alt="" height="{size}" src="data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}">'

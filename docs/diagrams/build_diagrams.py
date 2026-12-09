#!/usr/bin/env python3
"""Build the animated SVG diagrams used in the README.

Writes docs/images/<name>-dark.svg and docs/images/<name>-light.svg for:
current-state, solution, architecture, pipeline.

Animation uses SMIL (<animate>, <animateMotion>), which GitHub renders
inside <img>. Moving or blinking decorations carry class="motion" and are
hidden when the viewer asks for reduced motion; every diagram is readable
with no animation at all. Same visual language as the other portfolio
projects (palette, fonts, helper class), new drawings.

Usage:
    python3 docs/diagrams/build_diagrams.py
Standard library only.
"""

from __future__ import annotations

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).resolve().parent.parent / "images"

SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif'
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

THEMES = {
    "dark": {
        "bg": "#0D1117",
        "card": "#161B22",
        "stroke": "#30363D",
        "text": "#E6EDF3",
        "muted": "#7D8590",
        "accent": "#2F81F7",
        "green": "#3FB950",
        "purple": "#A371F7",
        "red": "#F85149",
        "amber": "#D29922",
        "tint": 0.16,
        "paper": "#F6F4EF",
        "ink": "#1F2A37",
    },
    "light": {
        "bg": "#FFFFFF",
        "card": "#F6F8FA",
        "stroke": "#D1D9E0",
        "text": "#1F2328",
        "muted": "#59636E",
        "accent": "#0969DA",
        "green": "#1A7F37",
        "purple": "#8250DF",
        "red": "#CF222E",
        "amber": "#9A6700",
        "tint": 0.10,
        "paper": "#F6F4EF",
        "ink": "#1F2A37",
    },
}
# Product UI colours inside the app mock-ups (same in both themes, like a screenshot).
PINE, WREN = "#2F5D50", "#B8692D"


def e(text: str) -> str:
    return escape(text, {'"': "&quot;"})


def kt(*times: float) -> str:
    """keyTimes string. Always starts at 0 and ends at 1."""
    values = [0.0, *times, 1.0]
    for a, b in zip(values, values[1:], strict=False):
        if b < a:
            raise ValueError(f"keyTimes not increasing: {values}")
    return ";".join(f"{v:.4f}".rstrip("0").rstrip(".") if v not in (0, 1) else str(int(v)) for v in values)


class Svg:
    def __init__(self, width: int, height: int, theme: str, title: str, desc: str):
        self.w, self.h = width, height
        self.c = THEMES[theme]
        self.title, self.desc = title, desc
        self.parts: list[str] = []
        self._markers: dict[str, str] = {}

    def add(self, s: str) -> None:
        self.parts.append(s)

    # ---- primitives -------------------------------------------------------

    def rect(self, x, y, w, h, fill=None, stroke=None, rx=10, dash=False, sw=1.2, opacity=None):
        fill = fill or self.c["card"]
        stroke = stroke or self.c["stroke"]
        d = ' stroke-dasharray="6 5"' if dash else ""
        o = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{sw}"{d}{o}/>'
        )

    def tinted(self, x, y, w, h, color, rx=10, dash=False, sw=1.4, k=1.0):
        d = ' stroke-dasharray="6 5"' if dash else ""
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{color}" '
            f'fill-opacity="{self.c["tint"] * k:.3f}" stroke="{color}" stroke-width="{sw}"{d}/>'
        )

    def text(self, x, y, s, size=13, color=None, weight=400, anchor="start", mono=False):
        color = color or self.c["text"]
        fam = "m" if mono else "s"
        self.add(
            f'<text x="{x}" y="{y}" class="{fam}" font-size="{size}" font-weight="{weight}" fill="{color}" '
            f'text-anchor="{anchor}">{e(s)}</text>'
        )

    def line(self, d, color=None, sw=1.6, dash=False, arrow=True):
        color = color or self.c["muted"]
        m = f' marker-end="url(#arrow-{self.marker(color)})"' if arrow else ""
        da = ' stroke-dasharray="5 5"' if dash else ""
        self.add(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{m} '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
        )

    def marker(self, color: str) -> str:
        key = color.lstrip("#")
        self._markers[key] = color
        return key

    def pill(self, x, y, w, h, label, color, mono=False, size=12, weight=600):
        self.add(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="{color}" '
            f'fill-opacity="{self.c["tint"]}" stroke="{color}" stroke-width="1.2"/>'
        )
        self.text(
            x + w / 2, y + h / 2 + size * 0.36, label, size=size, color=color, weight=weight, anchor="middle", mono=mono
        )

    # ---- motion -----------------------------------------------------------

    def packet(self, path, color, dur, begin=0.0, r=4.5, key_points=None, key_times=None, show=None):
        """A dot that travels along a path, forever. `begin` is a phase offset
        (negative begin, so the dot is on its path at t=0). `show` = (cycle,
        on, off): the dot is only visible between those fractions."""
        begin = -begin if begin else 0
        extra = ""
        if key_points:
            extra = f' keyPoints="{key_points}" keyTimes="{key_times}" calcMode="linear"'
        vis, start = "", ""
        if show:
            cyc, on, off = show
            a, b = max(on, 0.0003), min(off, 0.9990)
            vis = (
                f'<animate attributeName="opacity" values="0;0;1;1;0;0" '
                f'keyTimes="{kt(a - 0.0002, a, b, b + 0.0002)}" dur="{cyc}s" repeatCount="indefinite"/>'
            )
            start = ' opacity="0"'
        self.add(
            f'<g class="motion"{start}>{vis}<circle r="{r}" fill="{color}">'
            f'<animateMotion dur="{dur}s" begin="{begin}s" repeatCount="indefinite" path="{path}"{extra}/>'
            f'</circle><circle r="{r * 2.2}" fill="{color}" opacity="0.18">'
            f'<animateMotion dur="{dur}s" begin="{begin}s" repeatCount="indefinite" path="{path}"{extra}/>'
            f"</circle></g>"
        )

    def pulse(self, cx, cy, color, begin=0.0, dur=2.0, r0=5, r1=16):
        begin = -begin if begin else 0
        self.add(
            f'<g class="motion"><circle cx="{cx}" cy="{cy}" r="{r0}" fill="none" stroke="{color}" stroke-width="2">'
            f'<animate attributeName="r" values="{r0};{r1}" keyTimes="0;1" dur="{dur}s" begin="{begin}s" '
            f'repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0.9;0" keyTimes="0;1" dur="{dur}s" begin="{begin}s" '
            f'repeatCount="indefinite"/></circle></g>'
        )
        self.add(f'<circle cx="{cx}" cy="{cy}" r="{r0}" fill="{color}"/>')

    def glow(self, x, y, w, h, color, cycle, on, off, rx=10, sw=2.4):
        """Outline that lights up between fractions `on` and `off` of a cycle."""
        a, b = max(on, 0.0002), min(off, 0.9990)
        self.add(
            f'<rect class="motion" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="none" '
            f'stroke="{color}" stroke-width="{sw}" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;1;1;0;0" '
            f'keyTimes="{kt(a - 0.0001, a, b, min(b + 0.008, 0.9999))}" dur="{cycle}s" repeatCount="indefinite"/>'
            f"</rect>"
        )

    def phase(self, cycle, on, off, motion=True):
        """Open a group that is visible only between fractions `on` and `off`.
        Close it with end(). With motion=True it disappears under reduced motion."""
        a, b = max(on, 0.0002), min(off, 0.9990)
        cls = ' class="motion"' if motion else ""
        self.add(
            f'<g{cls} opacity="0"><animate attributeName="opacity" values="0;0;1;1;0;0" '
            f'keyTimes="{kt(a - 0.0001, a, b, b + 0.0001)}" dur="{cycle}s" repeatCount="indefinite"/>'
        )

    def hide_during(self, cycle, on, off):
        """Open a group that is visible except between `on` and `off` (static
        content that an animated layer replaces for a while)."""
        a, b = max(on, 0.0002), min(off, 0.9990)
        self.add(
            f'<g><animate attributeName="opacity" values="1;1;0;0;1;1" '
            f'keyTimes="{kt(a - 0.0001, a, b, b + 0.0001)}" dur="{cycle}s" repeatCount="indefinite"/>'
        )

    def end(self) -> None:
        self.add("</g>")

    def dash_flow(self, d, color, dur=1.2, sw=1.8, dash="4 8"):
        self.add(
            f'<path class="motion" d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-dasharray="{dash}" stroke-linecap="round">'
            f'<animate attributeName="stroke-dashoffset" values="24;0" keyTimes="0;1" dur="{dur}s" '
            f'repeatCount="indefinite"/></path>'
        )

    # ---- icons (simple original shapes) -----------------------------------

    def icon_person(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="12" cy="8" r="5"/><path d="M2 26 C2 17 22 17 22 26"/></g>'
        )

    def icon_people(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="10" cy="8" r="4.5"/><path d="M1 25 C1 17 19 17 19 25"/>'
            f'<circle cx="22" cy="9" r="3.6"/><path d="M21 15.5 C26 15.5 29 18 29 24"/></g>'
        )

    def icon_check(self, x, y, color, r=9):
        self.add(
            f'<g transform="translate({x},{y})"><circle r="{r}" fill="{color}" fill-opacity="0.15" '
            f'stroke="{color}" stroke-width="1.6"/><path d="M{-r * 0.45} 0 l{r * 0.3} {r * 0.35} '
            f'l{r * 0.6} {-r * 0.7}" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/></g>'
        )

    def icon_cross(self, x, y, color, r=9):
        q = r * 0.38
        self.add(
            f'<g transform="translate({x},{y})"><circle r="{r}" fill="{color}" fill-opacity="0.15" '
            f'stroke="{color}" stroke-width="1.6"/><path d="M{-q} {-q} L{q} {q} M{q} {-q} L{-q} {q}" '
            f'stroke="{color}" stroke-width="1.8" stroke-linecap="round"/></g>'
        )

    def icon_warn(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<path d="M12 2 L23 22 H1 Z" stroke-linejoin="round"/><path d="M12 9 V15"/>'
            f'<circle cx="12" cy="18.5" r="0.9" fill="{color}"/></g>'
        )

    def icon_db(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<ellipse cx="12" cy="5" rx="10" ry="4"/>'
            f'<path d="M2 5 V21 C2 26 22 26 22 21 V5 M2 13 C2 18 22 18 22 13"/></g>'
        )

    def icon_key(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="7" cy="12" r="5.5"/><path d="M12.5 12 H25 M21 12 V17 M25 12 V16"/></g>'
        )

    def icon_logs(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<rect x="1" y="1" width="24" height="24" rx="3"/>'
            f'<path d="M6 19 V13 M11 19 V8 M16 19 V11 M21 19 V6"/></g>'
        )

    def icon_box(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linejoin="round"><path d="M13 1 L25 7 V19 L13 25 L1 19 V7 Z"/>'
            f'<path d="M1 7 L13 13 L25 7 M13 13 V25"/></g>'
        )

    def icon_id(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<rect x="1" y="3" width="26" height="20" rx="3"/><circle cx="9" cy="11" r="3"/>'
            f'<path d="M4 19 C4 15 14 15 14 19 M17 9 H24 M17 13 H24 M17 17 H22"/></g>'
        )

    def icon_gear(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<circle cx="12" cy="12" r="4"/><path d="M12 1 V5 M12 19 V23 M1 12 H5 M19 12 H23 '
            f'M4.2 4.2 L7 7 M17 17 L19.8 19.8 M4.2 19.8 L7 17 M17 7 L19.8 4.2"/></g>'
        )

    def icon_lock(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<rect x="2" y="10" width="18" height="13" rx="2"/><path d="M6 10 V6 C6 1 16 1 16 6 V10"/>'
            f'<circle cx="11" cy="16.5" r="1.6" fill="{color}"/></g>'
        )

    def icon_swap(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="M3 8 H21 L16 3 M21 16 H3 L8 21"/></g>'
        )

    def icon_moon(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8">'
            f'<path d="M17 3 A10 10 0 1 0 23 17 A8 8 0 0 1 17 3 Z" stroke-linejoin="round"/></g>'
        )

    def icon_wrench(self, x, y, color, s=1.0):
        self.add(
            f'<g transform="translate({x},{y}) scale({s})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linejoin="round"><path d="M15 3 A6 6 0 0 0 9.5 11 L2 18.5 L5.5 22 L13 14.5 '
            f'A6 6 0 0 0 21 9 L17.5 12.5 L13.5 10.5 L11.5 6.5 Z"/></g>'
        )

    def logo(self, x, y, s=1.0):
        """The Casewren mark, as in the app header."""
        self.add(
            f'<g transform="translate({x},{y}) scale({s})"><rect x="1" y="1" width="30" height="30" rx="9" '
            f'fill="{PINE}"/><path d="M22 11.5a7 7 0 1 0 0 9" fill="none" stroke="#fff" stroke-width="2.6" '
            f'stroke-linecap="round"/><circle cx="22.5" cy="16" r="2" fill="{WREN}"/></g>'
        )

    # ---- output -----------------------------------------------------------

    def render(self) -> str:
        c = self.c
        markers = "".join(
            f'<marker id="arrow-{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{v}"/></marker>'
            for k, v in sorted(self._markers.items())
        )
        style = (
            f".s{{font-family:{SANS};}}"
            f".m{{font-family:{MONO};}}"
            "@media (prefers-reduced-motion: reduce){.motion{display:none;}}"
        )
        head = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
            f'height="{self.h}" role="img" aria-labelledby="t d">'
            f'<title id="t">{e(self.title)}</title><desc id="d">{e(self.desc)}</desc>'
            f"<style>{style}</style><defs>{markers}</defs>"
            f'<rect width="{self.w}" height="{self.h}" rx="14" fill="{c["bg"]}" stroke="{c["stroke"]}"/>'
        )
        return head + "\n".join(self.parts) + "</svg>\n"


def header(s: Svg, kicker: str, title: str, sub: str) -> None:
    c = s.c
    s.text(40, 44, kicker.upper(), size=12, color=c["accent"], weight=700)
    s.text(40, 72, title, size=22, color=c["text"], weight=700)
    s.text(40, 96, sub, size=13.5, color=c["muted"])


def app_window(s: Svg, x, y, w, h, url: str, version: str, slot: str, slot_color: str) -> None:
    """Browser frame with the Casewren top bar (product UI colours)."""
    c = s.c
    s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{c["paper"]}" stroke="{c["stroke"]}"/>')
    s.add(
        f'<path d="M{x} {y + 10} a10 10 0 0 1 10 -10 H{x + w - 10} a10 10 0 0 1 10 10 V{y + 26} H{x} Z" '
        f'fill="#E4E1DA"/>'
    )
    for i, col in enumerate(["#E0645C", "#E5B04A", "#6BBF6A"]):
        s.add(f'<circle cx="{x + 14 + i * 13}" cy="{y + 13}" r="4" fill="{col}"/>')
    s.add(f'<rect x="{x + 60}" y="{y + 6}" width="{w - 80}" height="15" rx="7.5" fill="#FFFFFF"/>')
    s.text(x + 70, y + 17.5, url, size=10, color="#59636E", mono=True)
    s.add(f'<rect x="{x}" y="{y + 26}" width="{w}" height="34" fill="{"#1F2A37"}"/>')
    s.logo(x + 12, y + 31, 0.75)
    s.text(x + 42, y + 48, "Casewren", size=13, color="#FFFFFF", weight=700)
    s.text(x + 120, y + 48, "Workspaces", size=11, color="#CFD6DF")
    s.text(x + 192, y + 48, "Plans", size=11, color="#CFD6DF")
    s.add(f'<rect x="{x + w - 150}" y="{y + 34}" width="138" height="18" rx="9" fill="#2B3848" stroke="#3C4B5E"/>')
    s.text(x + w - 142, y + 47, f"v{version}", size=10, color="#FFFFFF", weight=600, mono=True)
    s.text(x + w - 92, y + 47, slot, size=10, color=slot_color, weight=600, mono=True)


def dashboard_body(s: Svg, x, y, w) -> None:
    """Tiles and rows of the workspace dashboard."""
    s.text(x + 16, y + 26, "Customer workspaces", size=14, color="#1F2A37", weight=700)
    tiles = [("Workspaces", "6"), ("Seats in use", "152"), ("MRR (demo)", "$1,226")]
    tw = (w - 32 - 16) / 3
    for i, (lab, val) in enumerate(tiles):
        tx = x + 16 + i * (tw + 8)
        s.add(f'<rect x="{tx:.1f}" y="{y + 38}" width="{tw:.1f}" height="44" rx="6" fill="#FFFFFF" stroke="#E2DDD2"/>')
        s.text(tx + 10, y + 54, lab, size=9, color="#5D6673")
        s.text(tx + 10, y + 74, val, size=15, color="#1F2A37", weight=700)
    rows = [
        ("Alder Street Legal", "Team", 0.72),
        ("Marlow Claims Group", "Firm", 0.64),
        ("Northgate Settlement Services", "Team", 0.88),
        ("Riverside Trial Partners", "Starter", 0.8),
    ]
    s.add(
        f'<rect x="{x + 16}" y="{y + 92}" width="{w - 32}" height="{len(rows) * 26 + 10}" rx="6" fill="#FFFFFF" '
        f'stroke="#E2DDD2"/>'
    )
    for i, (name, plan, used) in enumerate(rows):
        ry = y + 112 + i * 26
        s.text(x + 28, ry, name, size=10.5, color=PINE, weight=600)
        pc = WREN if plan == "Firm" else PINE if plan == "Team" else "#5D6673"
        s.add(
            f'<rect x="{x + w - 190}" y="{ry - 11}" width="46" height="15" rx="7.5" fill="{pc}" fill-opacity="0.14"/>'
        )
        s.text(x + w - 167, ry, plan, size=9, color=pc, weight=600, anchor="middle")
        s.add(f'<rect x="{x + w - 130}" y="{ry - 7}" width="90" height="6" rx="3" fill="#E8EBF0"/>')
        s.add(f'<rect x="{x + w - 130}" y="{ry - 7}" width="{90 * used:.0f}" height="6" rx="3" fill="{PINE}"/>')


# ---------------------------------------------------------------------------
# a) current state
# ---------------------------------------------------------------------------


def current_state(theme: str) -> str:
    s = Svg(
        1200,
        700,
        theme,
        "Current state: every release takes Casewren offline for paying customers",
        "Scenario. A legal-services company sells Casewren, a subscription workspace for law firms. To release, "
        "the team puts up a maintenance page, stops the app, migrates the database and starts the new version. "
        "During that window customers who are signed in are cut off and active sessions drop to zero. If the new "
        "version is broken, rolling back means restoring a database backup and redeploying the old build.",
    )
    c = s.c
    header(
        s,
        "Scenario · today",
        "Every release takes the product offline for paying customers",
        "Casewren, a subscription workspace for law firms. Releases happen in a night-time maintenance window.",
    )
    cycle = 12.0
    on, off = 0.30, 0.74  # maintenance window within the cycle

    # ---- browser mock: maintenance page is the static state; dashboard is animated on top
    bx, by, bw, bh = 40, 124, 560, 300
    app_window(s, bx, by, bw, bh, "app.casewren.example/workspaces", "1.4.0", "production", "#9FD3BF")
    cy0 = by + 60
    # static: maintenance page (readable with reduced motion)
    s.add(f'<rect x="{bx + 1}" y="{cy0}" width="{bw - 2}" height="{bh - 61}" fill="{c["paper"]}"/>')
    s.add(
        f'<g transform="translate({bx + bw / 2 - 26},{cy0 + 34})">'
        f'<rect width="52" height="52" rx="14" fill="{WREN}" fill-opacity="0.15" stroke="{WREN}" stroke-width="1.6"/>'
        f"</g>"
    )
    s.icon_wrench(bx + bw / 2 - 13, cy0 + 47, WREN, 1.1)
    s.text(
        bx + bw / 2, cy0 + 118, "503  Service unavailable", size=12, color=WREN, weight=700, anchor="middle", mono=True
    )
    s.text(
        bx + bw / 2,
        cy0 + 146,
        "Casewren is down for scheduled maintenance",
        size=17,
        color="#1F2A37",
        weight=700,
        anchor="middle",
    )
    s.text(
        bx + bw / 2,
        cy0 + 170,
        "We are installing an update. Unsaved work may be lost.",
        size=12,
        color="#5D6673",
        anchor="middle",
    )
    s.text(bx + bw / 2, cy0 + 190, "Please try again later.", size=12, color="#5D6673", anchor="middle")
    # animated: the normal dashboard, shown outside the maintenance window
    s.add('<g class="motion">')
    s.add(
        f'<animate attributeName="opacity" values="1;1;0;0;1;1" keyTimes="{kt(on - 0.001, on, off, off + 0.001)}" '
        f'dur="{cycle}s" repeatCount="indefinite"/>'
    )
    s.add(f'<rect x="{bx + 1}" y="{cy0}" width="{bw - 2}" height="{bh - 61}" fill="{c["paper"]}"/>')
    dashboard_body(s, bx, cy0, bw)
    s.end()
    # cursor of a customer trying to work
    s.add(
        f'<g class="motion"><path d="M0 0 L0 14 L4 10 L7 16 L9 15 L6 9 L11 9 Z" fill="#1F2A37" stroke="#fff" '
        f'stroke-width="0.8"><animateMotion dur="{cycle}s" repeatCount="indefinite" '
        f'path="M{bx + 150} {cy0 + 150} L{bx + 120} {cy0 + 112} L{bx + 300} {cy0 + 160} L{bx + 330} {cy0 + 190} '
        f'L{bx + 160} {cy0 + 140}" keyPoints="0;0.3;0.6;1" keyTimes="0;0.3;0.74;1" calcMode="linear"/></path></g>'
    )

    # ---- sessions chart
    gx, gy, gw, gh = 640, 124, 520, 300
    s.rect(gx, gy, gw, gh)
    s.text(gx + 20, gy + 30, "Signed-in customers during a release night", size=14, weight=700)
    s.text(gx + 20, gy + 50, "illustration, not measured data", size=11.5, color=c["muted"])
    px0, px1, py0, py1 = gx + 40, gx + gw - 24, gy + 80, gy + gh - 50
    s.add(f'<path d="M{px0} {py1} H{px1}" stroke="{c["stroke"]}" stroke-width="1.2"/>')
    s.add(f'<path d="M{px0} {py0} V{py1}" stroke="{c["stroke"]}" stroke-width="1.2"/>')
    wx0 = px0 + (px1 - px0) * on
    wx1 = px0 + (px1 - px0) * off
    s.add(
        f'<rect x="{wx0:.1f}" y="{py0}" width="{wx1 - wx0:.1f}" height="{py1 - py0}" fill="{c["red"]}" '
        f'fill-opacity="{c["tint"] * 0.8:.3f}"/>'
    )
    s.text((wx0 + wx1) / 2, py0 + 18, "maintenance window", size=11.5, color=c["red"], weight=700, anchor="middle")
    s.text((wx0 + wx1) / 2, py0 + 34, "site returns 503", size=11, color=c["red"], anchor="middle")

    # line: steady, drop to zero in window, slow recovery
    def yv(frac):  # 0..1 users
        return py1 - (py1 - py0 - 50) * frac

    pts = [
        (0, 0.62),
        (0.08, 0.66),
        (0.16, 0.6),
        (0.24, 0.64),
        (on, 0.6),
        (on + 0.03, 0.02),
        (off - 0.02, 0.0),
        (off + 0.04, 0.18),
        (0.84, 0.34),
        (0.92, 0.46),
        (1.0, 0.52),
    ]
    d = "M" + " L".join(f"{px0 + (px1 - px0) * t:.1f} {yv(v):.1f}" for t, v in pts)
    s.add(f'<path d="{d}" fill="none" stroke="{c["accent"]}" stroke-width="2.4" stroke-linejoin="round"/>')
    # moving marker on the line, in sync with the browser mock
    s.add(
        f'<g class="motion"><circle r="5" fill="{c["accent"]}" stroke="{c["bg"]}" stroke-width="2">'
        f'<animateMotion dur="{cycle}s" repeatCount="indefinite" path="{d}"/></circle></g>'
    )
    s.text(px0 - 8, py1 + 4, "0", size=11, color=c["muted"], anchor="end")
    s.text(px0, py1 + 20, "evening", size=11, color=c["muted"])
    s.text(px1, py1 + 20, "next morning", size=11, color=c["muted"], anchor="end")
    s.text(px1, yv(0.52) - 12, "some never come back", size=11, color=c["muted"], anchor="end")
    # people dropping off during the window
    for i in range(5):
        x0 = wx0 + 22 + i * 26
        start, stop = on + 0.02 + i * 0.03, on + 0.12 + i * 0.03
        s.add(
            f'<g class="motion" opacity="0"><animate attributeName="opacity" values="0;0;1;0;0" '
            f'keyTimes="{kt(start - 0.01, start, stop)}" dur="{cycle}s" '
            f'repeatCount="indefinite"/><animateTransform attributeName="transform" type="translate" '
            f'values="0 0;0 0;0 60;0 60" keyTimes="{kt(start, stop)}" '
            f'dur="{cycle}s" repeatCount="indefinite"/>'
        )
        s.icon_person(x0, py0 + 52, c["red"], 0.7)
        s.end()

    # ---- release night steps
    ty = 452
    s.text(40, ty, "How a release works today", size=14, weight=700)
    steps = [
        ("Maintenance page on", "site returns 503"),
        ("Stop the app", "sessions are cut off"),
        ("Back up and migrate", "schema changed in place"),
        ("Start new version", "check it by hand"),
        ("Page off", "customers return"),
    ]
    sw_, gap = 214, 10
    for i, (t, sub) in enumerate(steps):
        x = 40 + i * (sw_ + gap)
        red = i in (0, 1, 2, 3)
        s.rect(x, ty + 14, sw_, 58, stroke=c["red"] if red else None)
        s.text(x + 14, ty + 38, f"{i + 1}. {t}", size=13, weight=700, color=c["red"] if red else c["text"])
        s.text(x + 14, ty + 58, sub, size=11.5, color=c["muted"])
        s.glow(
            x - 3,
            ty + 11,
            sw_ + 6,
            64,
            c["red"] if red else c["green"],
            cycle,
            on + i * (off - on) / 5,
            on + (i + 1) * (off - on) / 5 if i < 4 else min(off + 0.1, 0.98),
            rx=12,
        )
        if i < 4:
            s.line(f"M{x + sw_ + 1} {ty + 43} H{x + sw_ + gap - 1}", color=c["muted"], sw=1.2)
    s.icon_warn(40, ty + 86, c["amber"], 0.75)
    s.text(
        64,
        ty + 101,
        "If the new version is broken: restore the database backup and redeploy the old build, "
        "with the site still down.",
        size=12.5,
        color=c["amber"],
        weight=600,
    )

    # ---- business impact
    iy = 576
    impacts = [
        ("Paying customers locked out", "firms working late lose", "access and unsaved work"),
        ("Releases get batched", "fewer, bigger releases, each", "with more that can go wrong"),
        ("Slow, risky rollback", "restore a backup and redeploy", "while the site stays down"),
        ("Night work and tickets", "engineers on call at night, support", "answers questions next day"),
    ]
    iw, gap = 272, 12
    for i, (t, l1, l2) in enumerate(impacts):
        x = 40 + i * (iw + gap)
        s.tinted(x, iy, iw, 96, c["red"], k=0.6)
        s.icon_warn(x + 14, iy + 13, c["red"], 0.8)
        s.text(x + 42, iy + 29, t, size=13.5, weight=700, color=c["red"])
        s.text(x + 14, iy + 56, l1, size=12)
        s.text(x + 14, iy + 75, l2, size=12)
    return s.render()


# ---------------------------------------------------------------------------
# b) solution
# ---------------------------------------------------------------------------


def solution(theme: str) -> str:
    s = Svg(
        1200,
        720,
        theme,
        "Solution: blue/green release with a staging slot, swap with preview and swap back",
        "Customers reach the production host name. The new version (green, 1.5.0) is deployed to the staging slot "
        "while the old version (blue, 1.4.0) keeps serving. An expand-only migration runs against the shared "
        "database, green is warmed up and checked on its preview URL, then traffic is swapped to green. If "
        "something is wrong, traffic is swapped back to blue, which still works because the schema was only "
        "expanded. Customers see no maintenance page and no failed requests.",
    )
    c = s.c
    header(
        s,
        "Scenario · with this repository",
        "Release with no downtime, and roll back by swapping back",
        "Two slots share one database. Traffic moves between them; nothing is stopped while customers use it.",
    )
    cycle = 15.0
    t_switch, t_back = 0.50, 0.80
    blue, green = c["accent"], c["green"]

    # geometry first: packets are drawn before the cards, so a card hides a
    # dot while it passes "through" it
    cx, cy = 40, 210
    fx, fy, fw, fh = 250, 150, 200, 140
    sx, sw_, sh = 540, 300, 118
    by_, gy_ = 120, 268
    rb = f"M{fx + fw} {fy + 60} C{fx + fw + 50} {fy + 60} {sx - 50} {by_ + 59} {sx} {by_ + 59}"
    rg = f"M{fx + fw} {fy + 80} C{fx + fw + 50} {fy + 80} {sx - 50} {gy_ + 59} {sx} {gy_ + 59}"
    full_b = f"M{cx + 150} {cy} L{fx + fw} {fy + 60} " + rb[rb.index("C") :]
    full_g = f"M{cx + 150} {cy} L{fx + fw} {fy + 80} " + rg[rg.index("C") :]
    for k in range(4):
        s.packet(full_b, blue, 2.0, begin=k * 0.5, r=4, show=(cycle, 0.0, t_switch))
        s.packet(full_b, blue, 2.0, begin=k * 0.5, r=4, show=(cycle, t_back, 1.0))
        s.packet(full_g, green, 2.0, begin=k * 0.5, r=4, show=(cycle, t_switch, t_back))

    # customers
    s.rect(cx, cy - 60, 150, 140)
    s.icon_people(cx + 60, cy - 40, c["text"], 1.0)
    s.text(cx + 75, cy + 14, "Customers", size=15, weight=700, anchor="middle")
    s.text(cx + 75, cy + 34, "law-firm teams", size=12, color=c["muted"], anchor="middle")
    s.text(cx + 75, cy + 52, "signed in, working", size=12, color=c["muted"], anchor="middle")

    # front door
    s.rect(fx, fy, fw, fh)
    s.icon_swap(fx + 20, fy + 18, c["purple"], 1.0)
    s.text(fx + 52, fy + 36, "Production URL", size=14.5, weight=700)
    s.text(fx + 20, fy + 64, "app-…azurewebsites.net", size=11, color=c["muted"], mono=True)
    s.text(fx + 20, fy + 90, "Azure: slot swap", size=12, color=c["purple"], weight=600)
    s.text(fx + 20, fy + 110, "CI: nginx reload", size=12, color=c["purple"], weight=600)
    s.text(fx + 20, fy + 128, "(local stand-in)", size=11, color=c["muted"])
    s.line(f"M{cx + 150} {cy} H{fx - 2}", color=c["muted"])

    # slots
    s.tinted(sx, by_, sw_, sh, blue)
    s.text(sx + 18, by_ + 30, "Blue · release 1.4.0", size=15, weight=700, color=blue)
    s.text(sx + 18, by_ + 54, "production slot today", size=12, color=c["muted"])
    s.text(sx + 18, by_ + 74, "reads workspaces.name", size=11.5, color=c["muted"], mono=True)
    s.text(sx + 18, by_ + 98, "keeps running during the release", size=12, color=c["text"])
    s.tinted(sx, gy_, sw_, sh, green)
    s.text(sx + 18, gy_ + 30, "Green · release 1.5.0", size=15, weight=700, color=green)
    s.text(sx + 18, gy_ + 54, "staging slot, new package", size=12, color=c["muted"])
    s.text(sx + 18, gy_ + 74, "reads display_name, writes both", size=11.5, color=c["muted"], mono=True)
    s.text(sx + 18, gy_ + 98, "preview URL: …-staging…", size=12, color=c["text"])

    # live badges (which slot serves customers)
    def badge(x, y, color):
        s.add(f'<rect x="{x}" y="{y}" width="64" height="22" rx="11" fill="{color}"/>')
        s.text(x + 32, y + 15, "LIVE", size=11, color=c["bg"], weight=800, anchor="middle")

    s.hide_during(cycle, t_switch, t_back)
    badge(sx + sw_ - 80, by_ + 14, blue)
    s.end()
    s.phase(cycle, t_switch, t_back, motion=False)
    badge(sx + sw_ - 80, gy_ + 14, green)
    s.end()

    # routes front door -> slots
    s.line(rb, color=blue, sw=1.4, dash=True)
    s.line(rg, color=green, sw=1.4, dash=True)
    # shared database
    dx, dy, dw, dh = 920, 170, 240, 168
    s.rect(dx, dy, dw, dh)
    s.icon_db(dx + 18, dy + 18, c["amber"], 1.0)
    s.text(dx + 52, dy + 36, "PostgreSQL", size=15, weight=700)
    s.text(dx + 18, dy + 64, "one database, both slots", size=12, color=c["muted"])
    s.text(dx + 18, dy + 88, "0002 expand: add display_name", size=11, color=c["text"], mono=True)
    s.text(dx + 18, dy + 106, "0003 migrate: backfill", size=11, color=c["text"], mono=True)
    s.text(dx + 18, dy + 124, "0004 contract: next release", size=11, color=c["muted"], mono=True)
    s.text(dx + 18, dy + 150, "old and new code both work", size=12, color=c["green"], weight=600)
    s.line(
        f"M{sx + sw_} {by_ + 59} C{sx + sw_ + 40} {by_ + 59} {dx - 40} {dy + 60} {dx} {dy + 60}",
        color=c["muted"],
        sw=1.2,
    )
    s.line(
        f"M{sx + sw_} {gy_ + 59} C{sx + sw_ + 40} {gy_ + 59} {dx - 40} {dy + 110} {dx} {dy + 110}",
        color=c["muted"],
        sw=1.2,
    )

    # status strip
    sy = 412
    s.rect(40, sy, 1120, 52)
    s.icon_check(64, sy + 26, c["green"], r=10)
    s.text(
        84,
        sy + 31,
        "No maintenance page. CI release test: 0 failed requests through switch and switch back",
        size=13.5,
        weight=600,
    )
    s.text(850, sy + 31, "Serving now:", size=13, color=c["muted"])
    s.hide_during(cycle, t_switch, t_back)
    s.text(940, sy + 31, "blue 1.4.0", size=13.5, weight=700, color=blue, mono=True)
    s.end()
    s.phase(cycle, t_switch, t_back, motion=False)
    s.text(940, sy + 31, "green 1.5.0", size=13.5, weight=700, color=green, mono=True)
    s.end()

    # release steps
    ty = 492
    s.text(
        40,
        ty,
        "Release steps (Azure Pipelines; the CI release test runs the same sequence locally)",
        size=14,
        weight=700,
    )
    steps = [
        ("1", "Deploy to staging", "new zip, slot only", green),
        ("2", "Expand migration", "add column + backfill", c["amber"]),
        ("3", "Warm up, smoke test", "/readyz and pages", green),
        ("4", "Swap with preview", "prod settings on staging", c["purple"]),
        ("5", "Approve, complete", "traffic moves to green", c["purple"]),
        ("6", "Swap back if needed", "blue is still warm", blue),
    ]
    stw, gap = 176, 12
    bounds = [0.02, 0.12, 0.24, 0.36, 0.44, t_back]
    for i, (n, t, sub, col) in enumerate(steps):
        x = 40 + i * (stw + gap)
        s.rect(x, ty + 16, stw, 74)
        s.add(
            f'<circle cx="{x + 22}" cy="{ty + 40}" r="11" fill="{col}" fill-opacity="{c["tint"] * 1.5:.2f}" '
            f'stroke="{col}" stroke-width="1.4"/>'
        )
        s.text(x + 22, ty + 44.5, n, size=12, weight=800, color=col, anchor="middle")
        s.text(x + 40, ty + 45, t, size=12.5, weight=700)
        s.text(x + 14, ty + 74, sub, size=11.5, color=c["muted"])
        lo = bounds[i]
        hi = bounds[i + 1] if i < 5 else 0.97
        s.glow(x - 3, ty + 13, stw + 6, 80, col, cycle, lo, hi, rx=12)
        if i < 5:
            s.line(f"M{x + stw + 1} {ty + 53} H{x + stw + gap - 1}", color=c["muted"], sw=1.2)

    # proof box
    py = 610
    s.tinted(40, py, 1120, 84, c["purple"], k=0.7)
    s.icon_gear(58, py + 18, c["purple"], 1.0)
    s.text(92, py + 34, "Proven on every pull request, without Azure", size=14, weight=700, color=c["purple"])
    s.text(
        92,
        py + 56,
        "CI runs the blue and green zips behind nginx, applies the expand migration, switches and "
        "switches back while k6 sends 40 requests/s.",
        size=12.5,
    )
    s.text(
        92,
        py + 75,
        "Gate: 0 failed requests, p95 under 500 ms. A self-test proves the gate blocks a "
        "too-early contract migration and an unready green.",
        size=12.5,
        color=c["muted"],
    )
    return s.render()


# ---------------------------------------------------------------------------
# c) architecture
# ---------------------------------------------------------------------------


def architecture(theme: str) -> str:
    s = Svg(
        1200,
        760,
        theme,
        "Architecture: App Service with production and staging slots on Azure",
        "Azure DevOps release pipeline with a workload identity federation service connection packages the app as a "
        "zip, deploys it to the staging slot on the Python 3.13 runtime, runs the expand migration against "
        "PostgreSQL through a temporary firewall rule, swaps with preview after an approval and swaps back on "
        "failure. Both slots run on one Linux App Service plan, use a user-assigned managed identity for "
        "Key Vault references, share one PostgreSQL flexible server, and send logs to Log "
        "Analytics. Application Insights probes /readyz on both slots. Below, the GitHub Actions stand-in: nginx, "
        "blue and green gunicorn processes from the zips, PostgreSQL 17 and k6.",
    )
    c = s.c
    header(
        s,
        "Architecture · Azure (Terraform in infra/)",
        "One plan, two slots, one database",
        "Designed for Azure and validated in CI with mocked providers; not deployed by this repository.",
    )
    cycle = 10.0

    # ---- pipeline column (numbers are referenced next to the resources they touch)
    px, py, pw = 40, 130, 230
    s.rect(px, py, pw, 480, fill=c["bg"], dash=True)
    s.text(px + 16, py + 26, "Azure DevOps pipeline", size=14, weight=700)
    s.text(px + 16, py + 46, "service connection: workload", size=11.5, color=c["muted"])
    s.text(px + 16, py + 62, "identity federation, no secret", size=11.5, color=c["muted"])
    stages = [
        ("Test, package zip", c["accent"]),
        ("Deploy to staging", c["green"]),
        ("Expand migration", c["amber"]),
        ("Smoke test staging", c["green"]),
        ("Swap with preview", c["purple"]),
        ("Approval", c["amber"]),
        ("Complete swap", c["purple"]),
        ("Verify production", c["green"]),
        ("Cancel / swap back", c["red"]),
    ]
    for i, (t, col) in enumerate(stages):
        y = py + 80 + i * 43
        s.rect(px + 14, y, pw - 28, 33, rx=8)
        s.add(f'<rect x="{px + 14}" y="{y}" width="5" height="33" rx="2" fill="{col}"/>')
        s.text(px + 30, y + 21.5, str(i + 1), size=12, weight=800, color=col, mono=True)
        if t == "Approval":
            s.icon_lock(px + 46, y + 7, col, 0.75)
            s.text(px + 68, y + 21.5, t, size=12.5, weight=600)
        else:
            s.text(px + 46, y + 21.5, t, size=12.5, weight=600)
        s.glow(px + 11, y - 3, pw - 22, 39, col, cycle, i / 9, (i + 1) / 9 - 0.005, rx=10)
    s.line(f"M{px + pw} {py + 240} H{298}", color=c["muted"], dash=True)
    s.text(px + pw + 6, py + 232, "ARM", size=10.5, color=c["muted"], mono=True)

    # ---- resource group
    gx, gy, gw, gh = 300, 120, 860, 490
    s.rect(gx, gy, gw, gh, fill=c["bg"], stroke=c["accent"], dash=True)
    s.text(gx + 16, gy + 24, "Resource group rg-casewren-<env>", size=13, weight=700, color=c["accent"])

    ax, ay, aw, ah = 520, 210, 400, 236
    # customers -> production slot (packets first, under the cards)
    s.packet(f"M{ax + 108} {gy + 58} V{ay + 120}", c["accent"], 1.6, r=3.5)
    s.packet(f"M{ax + 108} {gy + 58} V{ay + 120}", c["accent"], 1.6, begin=0.8, r=3.5)
    s.icon_people(ax + 30, gy + 34, c["text"], 0.85)
    s.text(ax + 62, gy + 52, "customers → production URL (HTTPS only, TLS 1.3)", size=12, color=c["muted"])
    s.line(f"M{ax + 108} {gy + 62} V{ay - 2}", color=c["muted"])

    # left column: identity, runtime, key vault
    ix, iw, ih = 324, 172, 72
    cards = [
        (ay, "Managed identity", "user-assigned, both slots", "", c["purple"], s.icon_id),
        (ay + 92, "Python runtime", "3.13 · zip deploy", "pipeline 2: deploy zip", c["accent"], s.icon_box),
        (ay + 184, "Key Vault (RBAC)", "secret database-url", "pipeline 3: read secret", c["amber"], s.icon_key),
    ]
    for y, t, sub, note, col, icon in cards:
        s.rect(ix, y, iw, ih)
        icon(ix + 12, y + 11, col, 0.8)
        s.text(ix + 44, y + 26, t, size=12.5, weight=700)
        s.text(ix + 12, y + 47, sub, size=10.5, color=c["muted"], mono=t.startswith("Key"))
        if note:
            s.text(ix + 12, y + 63, note, size=10.5, color=c["amber"], weight=600)
        s.line(f"M{ix + iw} {y + 36} H{ax - 2}", color=col, sw=1.3)
    s.packet(f"M{ix + iw} {ay + 220} H{ax}", c["amber"], 1.8, r=3)
    s.packet(f"M{ix + iw} {ay + 128} H{ax}", c["accent"], 1.8, begin=0.9, r=3)

    # App Service plan with the two slots
    s.rect(ax, ay, aw, ah)
    s.text(ax + 16, ay + 26, "App Service plan · Linux · P0v3", size=13.5, weight=700)
    s.text(ax + 16, ay + 45, "health check /healthz · swap warm-up /readyz", size=11.5, color=c["muted"])
    slots = [
        ("production slot", "serves customers", c["accent"], "SLOT_NAME=production", "pipeline 7 8 9"),
        ("staging slot", "next release, preview", c["green"], "SLOT_NAME=staging", "pipeline 2 4 5"),
    ]
    for i, (name, sub, col, sticky, note) in enumerate(slots):
        x = ax + 16 + i * 192
        s.tinted(x, ay + 60, 176, 160, col)
        s.icon_box(x + 12, ay + 73, col, 0.8)
        s.text(x + 42, ay + 90, name, size=13, weight=700, color=col)
        s.text(x + 12, ay + 114, sub, size=11.5, color=c["muted"])
        s.text(x + 12, ay + 138, "sticky settings:", size=11, color=c["muted"])
        s.text(x + 12, ay + 155, sticky, size=10.5, mono=True)
        s.text(x + 12, ay + 171, "PUBLIC_BASE_URL", size=10.5, mono=True)
        s.text(x + 12, ay + 203, note, size=10.5, color=c["amber"], weight=600)
    s.icon_swap(ax + 192 - 1, ay + 128, c["purple"], 0.7)

    # database below the plan
    dx, dy, dw = ax + 20, ay + ah + 40, 360
    s.packet(f"M{ax + 108} {ay + 220} V{dy}", c["accent"], 1.4, r=3)
    s.rect(dx, dy, dw, 106)
    s.icon_db(dx + 14, dy + 14, c["amber"], 0.9)
    s.text(dx + 46, dy + 30, "PostgreSQL flexible server 17", size=13, weight=700)
    s.text(dx + 14, dy + 56, "shared by both slots · TLS required", size=11.5, color=c["muted"])
    s.text(dx + 14, dy + 75, "admin password write-only, never in state", size=11.5, color=c["muted"])
    s.text(
        dx + 14, dy + 95, "pipeline 3: migrate via a temporary firewall rule", size=10.5, color=c["amber"], weight=600
    )
    for xo in (108, 300):
        s.line(f"M{ax + xo} {ay + ah} V{dy - 2}", color=c["muted"], sw=1.3)

    # monitoring on the right
    mx, mw = ax + aw + 24, 192
    s.rect(mx, ay, mw, 110)
    s.icon_logs(mx + 12, ay + 12, c["green"], 0.8)
    s.text(mx + 44, ay + 28, "Log Analytics", size=12.5, weight=700)
    s.text(mx + 12, ay + 56, "HTTP + console logs of", size=11, color=c["muted"])
    s.text(mx + 12, ay + 72, "both slots, PG logs", size=11, color=c["muted"])
    s.text(mx + 12, ay + 94, "daily cap 1 GB", size=11, color=c["muted"])
    s.rect(mx, ay + 128, mw, 128)
    s.icon_logs(mx + 12, ay + 140, c["purple"], 0.8)
    s.text(mx + 44, ay + 156, "Application Insights", size=12.5, weight=700)
    s.text(mx + 12, ay + 182, "availability tests:", size=11, color=c["muted"])
    s.text(mx + 12, ay + 198, "/readyz, both slots", size=11, color=c["muted"], mono=True)
    s.text(mx + 12, ay + 222, "alerts: probe fails,", size=11, color=c["muted"])
    s.text(mx + 12, ay + 238, "production 5xx", size=11, color=c["muted"])
    s.line(f"M{ax + aw} {ay + 55} H{mx - 2}", color=c["green"], sw=1.2, dash=True)
    s.line(f"M{mx + 96} {ay + 110} V{ay + 126}", color=c["purple"], sw=1.2, dash=True, arrow=False)

    # ---- CI stand-in lane
    ly = 630
    s.rect(40, ly, 1120, 108, fill=c["bg"], dash=True)
    s.text(56, ly + 26, "GitHub Actions stand-in (runs on every pull request, no Azure)", size=13.5, weight=700)
    items = [
        ("k6", "40 req/s", c["purple"]),
        ("nginx :8080", "live → blue/green", c["purple"]),
        ("nginx :8090", "preview → idle colour", c["purple"]),
        ("blue 1.4.0", "zip, gunicorn :8081", c["accent"]),
        ("green 1.5.0", "zip, gunicorn :8082", c["green"]),
        ("PostgreSQL 17", "process on the runner", c["amber"]),
    ]
    for i, (t, sub, col) in enumerate(items):
        x = 56 + i * 182
        s.tinted(x, ly + 42, 168, 50, col, rx=8, k=0.8)
        s.text(x + 12, ly + 62, t, size=12.5, weight=700, color=col, mono=True)
        s.text(x + 12, ly + 81, sub, size=11, color=c["muted"])
    return s.render()


# ---------------------------------------------------------------------------
# d) pipeline
# ---------------------------------------------------------------------------


def pipeline(theme: str) -> str:
    s = Svg(
        1200,
        740,
        theme,
        "CI/CD: GitHub Actions proves the release pattern; Azure Pipelines releases to slots",
        "GitHub Actions on pull_request, push to main and workflow_dispatch: lint, unit and integration tests "
        "with PostgreSQL 17, packaging of the blue and green zips, the zero-downtime release test, the release "
        "gate self-test and the infrastructure checks, then the release gate. The release test timeline: blue "
        "live, expand migration, green ready, preview check, switch, switch back, with k6 traffic throughout. "
        "Below, the Azure Pipelines stages, which are not run by this repository.",
    )
    c = s.c
    header(
        s,
        "CI/CD · .github/workflows/ci.yml",
        "Every pull request runs a real release, switch and switch back",
        "pull_request · push to main · workflow_dispatch · permissions: contents: read · no secrets",
    )
    cycle = 12.0

    def job(x, y, w, title, sub, col, on, off):
        s.rect(x, y, w, 56, rx=9)
        s.add(f'<rect x="{x}" y="{y}" width="5" height="56" rx="2" fill="{col}"/>')
        s.text(x + 16, y + 24, title, size=13, weight=700, mono=True)
        s.text(x + 16, y + 43, sub, size=11, color=c["muted"])
        s.glow(x - 3, y - 3, w + 6, 62, c["green"], cycle, on, off, rx=11)
        s.icon_check(x + w - 16, y + 16, c["green"], r=7)

    y1, y2, y3 = 130, 200, 270
    job(40, y1, 200, "lint", "ruff, shellcheck, actionlint", c["accent"], 0.02, 0.86)
    job(40, y2, 200, "unit-tests", "pytest + PostgreSQL 17", c["accent"], 0.02, 0.86)
    job(40, y3, 200, "infra", "terraform test, TFLint, Checkov", c["accent"], 0.02, 0.86)
    job(300, y2, 190, "package", "blue + green zips", c["accent"], 0.16, 0.86)
    job(550, y1 + 20, 220, "release-test", "switch + switch back", c["green"], 0.28, 0.86)
    job(550, y3 - 20, 220, "release-self-test", "must block 2 bad releases", c["red"], 0.28, 0.86)
    s.rect(840, y2 - 10, 200, 76, rx=10, stroke=c["amber"])
    s.icon_lock(856, y2 + 10, c["amber"], 0.9)
    s.text(884, y2 + 24, "release-gate", size=13.5, weight=700, mono=True)
    s.text(856, y2 + 50, "needs all six jobs", size=11.5, color=c["muted"])
    s.glow(837, y2 - 13, 206, 82, c["amber"], cycle, 0.7, 0.9, rx=12)
    s.line(f"M240 {y2 + 28} H298")
    s.line(f"M490 {y2 + 28} C520 {y2 + 28} 520 {y1 + 48} 548 {y1 + 48}")
    s.line(f"M490 {y2 + 28} C520 {y2 + 28} 520 {y3 + 8} 548 {y3 + 8}")
    s.line(f"M770 {y1 + 48} C805 {y1 + 48} 805 {y2 + 20} 838 {y2 + 20}")
    s.line(f"M770 {y3 + 8} C805 {y3 + 8} 805 {y2 + 36} 838 {y2 + 36}")
    s.line(f"M240 {y1 + 28} C700 {y1 - 10} 820 {y1 + 10} 900 {y2 - 12}", dash=True)
    s.line(f"M240 {y3 + 28} C700 {y3 + 70} 820 {y3 + 40} 900 {y2 + 68}", dash=True)
    s.text(1060, y2 + 20, "required check", size=11.5, color=c["muted"])
    s.text(1060, y2 + 36, "for main", size=11.5, color=c["muted"])

    # release test timeline
    ty = 362
    s.rect(40, ty, 1120, 196)
    s.text(58, ty + 28, "Inside release-test (scripts/release-test.sh)", size=14, weight=700)
    s.text(
        420,
        ty + 28,
        "k6 sends 40 requests/s from start to end; every wait is a condition with a deadline",
        size=12,
        color=c["muted"],
    )
    phases = [
        ("Blue live", "baseline", c["accent"]),
        ("Expand", "0002 + 0003", c["amber"]),
        ("Green ready", "warm-up", c["green"]),
        ("Preview", "smoke :8090", c["purple"]),
        ("Switch", "green live", c["green"]),
        ("Switch back", "blue live", c["accent"]),
    ]
    x0, pw_, gap = 58, 170, 10
    for i, (t, sub, col) in enumerate(phases):
        x = x0 + i * (pw_ + gap)
        s.tinted(x, ty + 46, pw_, 54, col, rx=8, k=0.9)
        s.text(x + 12, ty + 68, t, size=13, weight=700, color=col)
        s.text(x + 12, ty + 88, sub, size=11.5, color=c["muted"])
        s.glow(x - 3, ty + 43, pw_ + 6, 60, col, cycle, 0.28 + i * 0.07, 0.28 + (i + 1) * 0.07, rx=10)
    # traffic bar: who serves requests over time
    bar_y = ty + 120
    split1 = x0 + 4 * (pw_ + gap)
    split2 = x0 + 5 * (pw_ + gap)
    end_x = x0 + 6 * (pw_ + gap) - gap
    s.add(
        f'<rect x="{x0}" y="{bar_y}" width="{split1 - x0}" height="14" rx="4" fill="{c["accent"]}" '
        f'fill-opacity="0.55"/>'
    )
    s.add(
        f'<rect x="{split1}" y="{bar_y}" width="{split2 - split1}" height="14" fill="{c["green"]}" '
        f'fill-opacity="0.65"/>'
    )
    s.add(
        f'<rect x="{split2}" y="{bar_y}" width="{end_x - split2}" height="14" rx="4" fill="{c["accent"]}" '
        f'fill-opacity="0.55"/>'
    )
    s.text(x0, bar_y + 34, "requests served by blue 1.4.0", size=11.5, color=c["accent"], weight=600)
    s.text(split1 + 4, bar_y + 34, "by green 1.5.0", size=11.5, color=c["green"], weight=600)
    s.text(end_x, bar_y + 34, "by blue again", size=11.5, color=c["accent"], weight=600, anchor="end")
    s.add(
        f'<g class="motion"><rect x="{x0}" y="{bar_y - 4}" width="2" height="22" fill="{c["text"]}">'
        f'<animate attributeName="x" values="{x0};{x0};{end_x};{end_x}" keyTimes="{kt(0.28, 0.7)}" '
        f'dur="{cycle}s" repeatCount="indefinite"/></rect></g>'
    )
    s.icon_check(70, ty + 176, c["green"], r=8)
    s.text(
        86,
        ty + 181,
        "Gate: 0 failed requests · p95 < 500 ms · both versions served · report in the job summary",
        size=12.5,
        weight=600,
    )

    # Azure lane
    ly = 580
    s.rect(40, ly, 1120, 140, fill=c["bg"], dash=True)
    s.text(56, ly + 26, "pipelines/azure-devops/", size=13.5, weight=700, mono=True)
    s.text(
        260,
        ly + 26,
        "release to App Service slots; checked by CI (YAML, templates, task inputs), not run",
        size=12,
        color=c["muted"],
    )
    st = [
        ("Package", c["accent"]),
        ("Deploy staging", c["green"]),
        ("Expand migration", c["amber"]),
        ("Smoke staging", c["green"]),
        ("Swap preview", c["purple"]),
        ("Approve, complete", c["amber"]),
        ("Verify prod", c["green"]),
    ]
    w_, g_ = 148, 9
    for i, (t, col) in enumerate(st):
        x = 56 + i * (w_ + g_)
        s.rect(x, ly + 42, w_, 40, stroke=col, dash=True, rx=8)
        if "Approve" in t:
            s.icon_lock(x + 8, ly + 50, col, 0.7)
            s.text(x + 26, ly + 67, t, size=11.5, weight=600)
        else:
            s.text(x + 10, ly + 67, t, size=12, weight=600)
        if i < len(st) - 1:
            s.line(f"M{x + w_ + 1} {ly + 62} H{x + w_ + g_ - 1}", sw=1.1)
    s.rect(56 + 4 * (w_ + g_), ly + 96, 3 * w_ + 2 * g_, 32, stroke=c["red"], dash=True, rx=8)
    s.text(
        56 + 4 * (w_ + g_) + 12,
        ly + 117,
        "on failure: Cancel Swap or Swap Slots back (no approval)",
        size=11.5,
        color=c["red"],
        weight=600,
    )
    return s.render()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    builders = {
        "current-state": current_state,
        "solution": solution,
        "architecture": architecture,
        "pipeline": pipeline,
    }
    for name, fn in builders.items():
        for theme in THEMES:
            path = OUT / f"{name}-{theme}.svg"
            path.write_text(fn(theme), encoding="utf-8")
            print(f"wrote {path.relative_to(OUT.parent.parent)} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

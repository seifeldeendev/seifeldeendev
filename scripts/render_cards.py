"""Render the animated SVG cards of the profile README into cards/.

Reads config.json and data/contributions.json. Run from anywhere:
    python scripts/render_cards.py
    STATIC=1 python scripts/render_cards.py     # final frame only, for screenshots

Every card is shown through an <img> tag, so each one is self-contained: an inline
<style> with CSS keyframes, SMIL for the shimmer, and Inter subset with pyftsubset
and embedded as base64 WOFF. Nothing is loaded from outside the file.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
from collections import OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "cards"
FONTS = ROOT / "fonts"
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DATA = json.loads((ROOT / "data" / "contributions.json").read_text(encoding="utf-8"))
STATIC = os.environ.get("STATIC", "") not in ("", "0", "false")

BG = "#0D0D0D"
TEXT = "#FFFFFF"
SUB = "#9CA3AF"
MUTED = "#6B7280"
PURPLE = "#9333EA"
PURPLE_L = "#A855F7"
PURPLE_XL = "#C084FC"
BLUE = "#2563EB"
LEVELS = ["#1A1A1A", "#3B0764", "#6B21A8", "#9333EA", "#C084FC"]
FAMILY = "Inter"
STACK = f"'{FAMILY}', ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
EASE = "cubic-bezier(.2,.7,.2,1)"

START = {"hero": 0.0, "tiles": 0.45, "activity": 0.9}
TILE_STEP = 0.15
REPO_START, REPO_STEP = 1.35, 0.15


class Font:
    def __init__(self, weight):
        self.weight = weight
        self.path = FONTS / f"Inter-{weight}.ttf"
        f = TTFont(self.path)
        self.upm = f["head"].unitsPerEm
        self.cmap = f.getBestCmap()
        self.hmtx = f["hmtx"].metrics

    def width(self, text, size, tracking=0.0):
        units = 0
        for ch in text:
            g = self.cmap.get(ord(ch)) or self.cmap.get(ord("?"))
            units += self.hmtx[g][0]
        return units * size / self.upm + tracking * max(len(text) - 1, 0)


FONT = {w: Font(w) for w in (400, 500, 600)}


def wrap(text, weight, size, max_w, max_lines=2):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if FONT[weight].width(trial, size) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while FONT[weight].width(lines[-1] + "…", size) > max_w:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] += "…"
    return lines


class Card:
    """Collects SVG parts, the text used per weight (for subsetting) and the CSS."""

    def __init__(self, name, w, h, title, desc):
        self.name, self.w, self.h = name, w, h
        self.title, self.desc = title, desc
        self.parts = []
        self.css = []
        self.glyphs = {400: set(), 500: set(), 600: set()}
        self.uid = 0

    def id(self, prefix):
        self.uid += 1
        return f"{prefix}{self.uid}"

    def text(self, x, y, s, size, weight=400, fill=TEXT, anchor="start", tracking=0, extra="", cls=""):
        self.glyphs[weight].update(s)
        ls = f' letter-spacing="{tracking}"' if tracking else ""
        c = f' class="{cls}"' if cls else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{ls}{c}{extra}>{escape(s)}</text>'
        )

    def add(self, s):
        self.parts.append(s)

    def anim(self, keyframes, dur, delay, ease=EASE, fill="both", count="1"):
        """Inline style for an entrance animation; empty in STATIC mode (the element is drawn at its final state)."""
        if STATIC:
            return ""
        return f' style="animation:{keyframes} {dur}s {ease} {delay:.2f}s {count} {fill}"'

    def font_faces(self):
        faces = []
        for weight, chars in self.glyphs.items():
            if not chars:
                continue
            chars = "".join(sorted(chars | set(" ")))
            with tempfile.TemporaryDirectory() as tmp:
                txt = Path(tmp) / "text.txt"
                out = Path(tmp) / "font.woff"
                txt.write_text(chars, encoding="utf-8")
                subprocess.run(
                    [sys.executable, "-m", "fontTools.subset", str(FONT[weight].path),
                     f"--text-file={txt}", f"--output-file={out}", "--flavor=woff",
                     "--layout-features=kern,liga,calt", "--no-hinting", "--desubroutinize",
                     "--name-IDs=1,2", "--drop-tables+=DSIG"],
                    check=True,
                )
                b64 = base64.b64encode(out.read_bytes()).decode()
            faces.append(
                f"@font-face{{font-family:'{FAMILY}';font-weight:{weight};font-style:normal;"
                f"src:url(data:font/woff;base64,{b64}) format('woff');}}"
            )
        return "".join(faces)

    def render(self):
        base = [
            self.font_faces(),
            f"text{{font-family:{STACK};}}",
            ".s{display:none}",
        ]
        if STATIC:
            base.append(".s{display:inline}")
        else:
            base += KEYFRAMES + self.css + [
                "@media (prefers-reduced-motion: reduce){*{animation:none!important}.m{display:none}.s{display:inline}}"
            ]
        o = [
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-labelledby="t d">',
            f'<title id="t">{escape(self.title)}</title>',
            f'<desc id="d">{escape(self.desc)}</desc>',
            "<style>" + "\n".join(base) + "</style>",
        ]
        o += self.parts
        o.append("</svg>")
        CARDS.mkdir(exist_ok=True)
        path = CARDS / f"{self.name}.svg"
        path.write_text("\n".join(o) + "\n", encoding="utf-8", newline="\n")
        return path


KEYFRAMES = [
    "@keyframes up{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}",
    "@keyframes fade{from{opacity:0}to{opacity:1}}",
    "@keyframes grow{from{transform:scaleY(0)}to{transform:none}}",
    "@keyframes growx{from{transform:scaleX(0)}to{transform:none}}",
    "@keyframes pop{from{opacity:0;transform:scale(.3)}to{opacity:1;transform:none}}",
    "@keyframes breathe{0%,100%{opacity:.55;transform:scale(1)}50%{opacity:1;transform:scale(1.12)}}",
    "@keyframes pulse{0%{opacity:.7;transform:scale(1)}80%,100%{opacity:0;transform:scale(2.6)}}",
    "@keyframes card{from{opacity:0}to{opacity:1}}",
]


def frame(c, glow=True, radius=24):
    """Background like the website: near-black, purple glow top-left, blue glow bottom-right, white/10 border."""
    gp, gb = c.id("gp"), c.id("gb")
    clip = c.id("clip")
    c.add(
        f'<defs><radialGradient id="{gp}"><stop offset="0" stop-color="{PURPLE}" stop-opacity=".28"/>'
        f'<stop offset="1" stop-color="{PURPLE}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="{gb}"><stop offset="0" stop-color="{BLUE}" stop-opacity=".18"/>'
        f'<stop offset="1" stop-color="{BLUE}" stop-opacity="0"/></radialGradient>'
        f'<clipPath id="{clip}"><rect width="{c.w}" height="{c.h}" rx="{radius}"/></clipPath></defs>'
    )
    c.add(f'<g clip-path="url(#{clip})"{c.anim("card", .5, 0, "ease-out")}>')
    c.add(f'<rect width="{c.w}" height="{c.h}" fill="{BG}"/>')
    if glow:
        r1, r2 = min(c.w, 520) * .75, min(c.w, 620) * .75
        sty = "" if STATIC else ' style="transform-box:fill-box;transform-origin:center;animation:breathe 9s ease-in-out infinite"'
        sty2 = "" if STATIC else ' style="transform-box:fill-box;transform-origin:center;animation:breathe 11s ease-in-out -4s infinite"'
        c.add(f'<circle cx="{c.w * .05:.0f}" cy="{c.h * .05:.0f}" r="{r1:.0f}" fill="url(#{gp})"{sty}/>')
        c.add(f'<circle cx="{c.w * .95:.0f}" cy="{c.h * .95:.0f}" r="{r2:.0f}" fill="url(#{gb})"{sty2}/>')
    c.add(f'<rect x=".5" y=".5" width="{c.w - 1}" height="{c.h - 1}" rx="{radius - .5}" fill="#FFFFFF" fill-opacity=".03" stroke="#FFFFFF" stroke-opacity=".10"/>')


def end_frame(c):
    c.add("</g>")


def hero():
    cfg = CONFIG
    W, H = 1000, 330
    c = Card("hero", W, H, cfg["name"], f'{cfg["eyebrow"]}. {cfg["tagline"]}')
    frame(c)
    t0 = START["hero"]
    portrait = cfg.get("portrait")
    has_portrait = bool(portrait) and (ROOT / portrait).exists()
    left = 64
    text_w = 600 if has_portrait else 860

    c.add(f'<g{c.anim("up", .9, t0 + .15)}>')
    c.text(left, 92, cfg["eyebrow"].upper(), 13, 500, MUTED, tracking=3)
    c.add("</g>")

    grad, shim = c.id("ng"), c.id("sh")
    name_size = 64
    while FONT[600].width(cfg["name"], name_size) > text_w and name_size > 36:
        name_size -= 2
    c.add(
        f'<defs><linearGradient id="{grad}" x1="0" x2="1"><stop offset="0" stop-color="#FFFFFF"/>'
        f'<stop offset=".5" stop-color="#F3F4F6"/><stop offset="1" stop-color="{MUTED}"/></linearGradient>'
        f'<linearGradient id="{shim}" gradientUnits="userSpaceOnUse" x1="{left - 400}" x2="{left}" y1="0" y2="0">'
        f'<stop offset="0" stop-color="#FFFFFF" stop-opacity="0"/><stop offset=".5" stop-color="#FFFFFF" stop-opacity=".9"/>'
        f'<stop offset="1" stop-color="#FFFFFF" stop-opacity="0"/>'
        + ("" if STATIC else
           f'<animateTransform attributeName="gradientTransform" type="translate" values="0 0;{text_w + 400} 0;{text_w + 400} 0" '
           f'keyTimes="0;.45;1" dur="6s" begin="{t0 + 1.4:.2f}s" repeatCount="indefinite"/>')
        + "</linearGradient></defs>"
    )
    c.add(f'<g{c.anim("up", 1.0, t0 + .3)}>')
    c.text(left - 3, 168, cfg["name"], name_size, 600, f"url(#{grad})", tracking=-1.2)
    if not STATIC:
        c.text(left - 3, 168, cfg["name"], name_size, 600, f"url(#{shim})", tracking=-1.2, cls="m", extra=' opacity=".35"')
    c.add("</g>")

    lines = wrap(cfg["tagline"], 400, 19, text_w, 2)
    c.add(f'<g{c.anim("up", 1.0, t0 + .5)}>')
    for i, line in enumerate(lines):
        c.text(left, 214 + i * 29, line, 19, 400, SUB)
    c.add("</g>")

    line_y = 214 + len(lines) * 29 + 6
    st = "" if STATIC else f' style="transform-box:fill-box;transform-origin:left;animation:growx .9s {EASE} {t0 + .7:.2f}s 1 both"'
    c.add(f'<rect x="{left}" y="{line_y}" width="96" height="1" fill="#FFFFFF" fill-opacity=".14"{st}/>')

    status = cfg.get("status")
    if status:
        pw = FONT[500].width(status, 13) + 44
        px, py = W - 48 - pw, 62
        c.add(f'<g{c.anim("up", .9, t0 + .25)}>')
        c.add(f'<rect x="{px:.1f}" y="{py}" width="{pw:.1f}" height="32" rx="16" fill="#FFFFFF" fill-opacity=".05" stroke="#FFFFFF" stroke-opacity=".10"/>')
        if not STATIC:
            c.add(f'<circle class="m" cx="{px + 18:.1f}" cy="{py + 16}" r="4" fill="{PURPLE_L}" '
                  f'style="transform-box:fill-box;transform-origin:center;animation:pulse 2.2s ease-out {t0 + 1.2:.2f}s infinite"/>')
        c.add(f'<circle cx="{px + 18:.1f}" cy="{py + 16}" r="4" fill="{PURPLE_L}"/>')
        c.text(px + 30, py + 20.5, status, 13, 500, "#E5E7EB")
        c.add("</g>")

    if has_portrait:
        p = ROOT / portrait
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        b64 = base64.b64encode(p.read_bytes()).decode()
        cx, cy, r = W - 170, 196, 92
        pc = c.id("pc")
        c.add(f'<defs><clipPath id="{pc}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath></defs>')
        c.add(f'<g{c.anim("pop", 1.0, t0 + .45)} style="transform-box:fill-box;transform-origin:center">'
              if not STATIC else "<g>")
        c.add(f'<circle cx="{cx}" cy="{cy}" r="{r + 6}" fill="none" stroke="{PURPLE}" stroke-opacity=".45" stroke-width="1.5"/>')
        c.add(f'<image href="data:{mime};base64,{b64}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" '
              f'preserveAspectRatio="xMidYMid slice" clip-path="url(#{pc})"/>')
        c.add("</g>")
    end_frame(c)
    return c.render()


ICONS = {
    "globe": '<circle cx="0" cy="0" r="10" fill="none" stroke="{c}" stroke-width="1.6"/>'
             '<ellipse cx="0" cy="0" rx="4.2" ry="10" fill="none" stroke="{c}" stroke-width="1.6"/>'
             '<path d="M-10 0H10M-8.6-5H8.6M-8.6 5H8.6" stroke="{c}" stroke-width="1.4" fill="none"/>',
    "linkedin": '<rect x="-10" y="-10" width="20" height="20" rx="4" fill="none" stroke="{c}" stroke-width="1.6"/>'
                '<path d="M-5.5-1V5.5M-1.5 5.5V-1M-1.5 1.4C-1.5-.4 0-1.4 1.8-1.4S5 -.3 5 1.6V5.5" stroke="{c}" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
                '<circle cx="-5.5" cy="-4.4" r="1.2" fill="{c}"/>',
    "mail": '<rect x="-10.5" y="-7.5" width="21" height="15" rx="3" fill="none" stroke="{c}" stroke-width="1.6"/>'
            '<path d="M-9.5-6L0 1.5 9.5-6" fill="none" stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>',
}


def tile(i, t):
    W, H = 330, 150
    c = Card(f"tile-{t['id']}", W, H, t["label"], f"{t['label']}: {t['value']}")
    frame(c, glow=False, radius=20)
    t0 = START["tiles"] + i * TILE_STEP
    gid = c.id("tg")
    c.add(f'<defs><radialGradient id="{gid}" cx="0" cy="0" r="1"><stop offset="0" stop-color="{PURPLE}" stop-opacity=".22"/>'
          f'<stop offset="1" stop-color="{PURPLE}" stop-opacity="0"/></radialGradient></defs>')
    c.add(f'<circle cx="0" cy="0" r="220" fill="url(#{gid})"/>')
    c.add(f'<g{c.anim("up", .8, t0)}>')
    c.add(f'<rect x="24" y="24" width="44" height="44" rx="12" fill="#FFFFFF" fill-opacity=".06" stroke="#FFFFFF" stroke-opacity=".10"/>')
    c.add(f'<g transform="translate(46 46)">{ICONS[t["icon"]].format(c=PURPLE_XL)}</g>')
    c.add(f'<path d="M{W - 44} 50 L{W - 32} 38 M{W - 41} 38 H{W - 32} V47" fill="none" stroke="{MUTED}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')
    c.add("</g>")
    c.add(f'<g{c.anim("up", .8, t0 + .1)}>')
    c.text(24, 102, t["label"].upper(), 11.5, 500, MUTED, tracking=2.2)
    size = 18
    while FONT[600].width(t["value"], size) > W - 48 and size > 12:
        size -= .5
    c.text(24, 128, t["value"], size, 600, TEXT)
    c.add("</g>")
    end_frame(c)
    return c.render()


def stats():
    days = [(date.fromisoformat(d["date"]), d["count"]) for d in DATA["days"]]
    today = days[-1][0]
    i = len(days) - 1
    if days[i][1] == 0:
        i -= 1
    streak = 0
    while i >= 0 and days[i][1] > 0:
        streak += 1
        i -= 1
    longest = run = 0
    for _, n in days:
        run = run + 1 if n else 0
        longest = max(longest, run)
    active = sum(1 for _, n in days if n)
    busiest = max(days, key=lambda x: (x[1], x[0]))
    months = OrderedDict()
    y, m = today.year, today.month
    for _ in range(12):
        months[(y, m)] = 0
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months = OrderedDict(reversed(list(months.items())))
    for d, n in days:
        if (d.year, d.month) in months:
            months[(d.year, d.month)] += n
    return dict(days=days, today=today, streak=streak, longest=longest, active=active, busiest=busiest,
                months=months, total=DATA["total"])


def plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def activity(s):
    W, H = 1000, 400
    busy_d, busy_n = s["busiest"]
    c = Card("activity", W, H, "Contribution activity",
             f'{s["total"]} contributions in the last year. Current streak {plural(s["streak"], "day")}, '
             f'longest {plural(s["longest"], "day")}, {s["active"]} active days, busiest day {busy_d:%d %B %Y} with {busy_n}.')
    frame(c)
    t0 = START["activity"]
    c.add(f'<g{c.anim("up", .8, t0 + .1)}>')
    c.text(40, 58, "CONTRIBUTIONS", 12, 500, MUTED, tracking=3)
    c.text(40, 92, f'{s["total"]:,} in the last year', 26, 600, TEXT, tracking=-.4)
    c.add("</g>")

    tiles = [
        ("Current streak", plural(s["streak"], "day"), f'Longest: {plural(s["longest"], "day")}'),
        ("Active days", str(s["active"]), f'of the last {len(s["days"])}'),
        ("Busiest day", f"{busy_d:%d %b %Y}", plural(busy_n, "contribution")),
    ]
    sx, sw, gap = 40, 296, 16
    for k, (label, value, note) in enumerate(tiles):
        x = sx + k * (sw + gap)
        c.add(f'<g{c.anim("up", .8, t0 + .2 + k * .1)}>')
        c.add(f'<rect x="{x}" y="116" width="{sw}" height="88" rx="16" fill="#FFFFFF" fill-opacity=".04" stroke="#FFFFFF" stroke-opacity=".08"/>')
        c.text(x + 20, 144, label.upper(), 11, 500, MUTED, tracking=2)
        c.text(x + 20, 176, value, 24, 600, TEXT, tracking=-.3)
        c.text(x + sw - 20, 176, note, 12.5, 400, SUB, anchor="end")
        c.add("</g>")

    months = list(s["months"].items())
    top = max(max(v for _, v in months), 1)
    bx0, bx1, by0, by1 = 40, W - 40, 236, 352
    slot = (bx1 - bx0) / len(months)
    bw = slot * .56
    bg = c.id("bar")
    c.add(f'<defs><linearGradient id="{bg}" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="{PURPLE}"/>'
          f'<stop offset="1" stop-color="{PURPLE_XL}"/></linearGradient></defs>')
    c.add(f'<line x1="{bx0}" y1="{by1 + .5}" x2="{bx1}" y2="{by1 + .5}" stroke="#FFFFFF" stroke-opacity=".10"/>')
    for k, ((yy, mm), v) in enumerate(months):
        x = bx0 + k * slot + (slot - bw) / 2
        h = max((by1 - by0 - 18) * v / top, 2 if v else 0)
        d = t0 + .55 + k * .06
        if h:
            st = "" if STATIC else f' style="transform-box:fill-box;transform-origin:bottom;animation:grow .9s {EASE} {d:.2f}s 1 both"'
            c.add(f'<rect x="{x:.1f}" y="{by1 - h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="5" fill="url(#{bg})"{st}/>')
        c.add(f'<g{c.anim("fade", .6, d + .35)}>')
        if v:
            c.text(x + bw / 2, by1 - h - 7, str(v), 11.5, 500, SUB, anchor="middle")
        c.add("</g>")
        c.text(x + bw / 2, by1 + 22, date(yy, mm, 1).strftime("%b"), 12, 400, MUTED, anchor="middle")
    end_frame(c)
    return c.render()


def repo_card(i, r, blurb):
    W, H = 1000, 160
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in r["name"]).lower()
    c = Card(f"repo-{safe}", W, H, r["name"], blurb or r.get("description") or "")
    frame(c, glow=False, radius=20)
    t0 = REPO_START + i * REPO_STEP
    col = r.get("languageColor") or PURPLE_L
    st = "" if STATIC else f' style="transform-box:fill-box;transform-origin:top;animation:grow .9s {EASE} {t0 + .1:.2f}s 1 both"'
    c.add(f'<rect x="0" y="0" width="4" height="{H}" fill="{col}"{st}/>')
    gid = c.id("rg")
    c.add(f'<defs><radialGradient id="{gid}"><stop offset="0" stop-color="{col}" stop-opacity=".14"/>'
          f'<stop offset="1" stop-color="{col}" stop-opacity="0"/></radialGradient></defs>')
    c.add(f'<circle cx="{W}" cy="0" r="260" fill="url(#{gid})"/>')

    c.add(f'<g{c.anim("up", .8, t0)}>')
    c.add(f'<g transform="translate(40 40)"><rect x="-1" y="-15" width="22" height="20" rx="4" fill="none" stroke="{MUTED}" stroke-width="1.5"/>'
          f'<path d="M4-9h12M4-4h8" stroke="{MUTED}" stroke-width="1.5" stroke-linecap="round"/></g>')
    c.text(72, 42, r["name"], 21, 600, TEXT, tracking=-.3)
    c.add(f'<path d="M{W - 48} 42 L{W - 36} 30 M{W - 45} 30 H{W - 36} V39" fill="none" stroke="{MUTED}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>')
    c.add("</g>")

    lines = wrap(blurb or r.get("description") or "", 400, 15.5, W - 120, 2)
    c.add(f'<g{c.anim("up", .8, t0 + .1)}>')
    for k, line in enumerate(lines):
        c.text(40, 78 + k * 23, line, 15.5, 400, SUB)
    c.add("</g>")

    meta_y = H - 26
    c.add(f'<g{c.anim("up", .8, t0 + .2)}>')
    x = 40
    if r.get("language"):
        c.add(f'<circle cx="{x + 6}" cy="{meta_y - 4.5}" r="6" fill="{col}"/>')
        c.text(x + 18, meta_y, r["language"], 13, 500, "#D1D5DB")
        x += 18 + FONT[500].width(r["language"], 13) + 28
    c.add(f'<path transform="translate({x + 7} {meta_y - 4})" d="M0-7l2.1 4.3 4.7.7-3.4 3.3.8 4.7L0 3.3-4.2 5.5-3.4.8-6.8-2.5-2.1-2.7Z" fill="none" stroke="{SUB}" stroke-width="1.3" stroke-linejoin="round"/>')
    c.text(x + 20, meta_y, str(r["stars"]), 13, 500, "#D1D5DB")
    x += 20 + FONT[500].width(str(r["stars"]), 13) + 26
    c.add(f'<g transform="translate({x + 7} {meta_y - 5})" fill="none" stroke="{SUB}" stroke-width="1.3">'
          f'<circle cx="-4" cy="-4" r="2"/><circle cx="4" cy="-4" r="2"/><circle cx="0" cy="5" r="2"/>'
          f'<path d="M-4-2v1.5q0 2 2 2h4q2 0 2-2V-2M0 1.5V3"/></g>')
    c.text(x + 20, meta_y, str(r["forks"]), 13, 500, "#D1D5DB")
    pushed = datetime.strptime(r["pushedAt"], "%Y-%m-%dT%H:%M:%SZ")
    c.text(W - 40, meta_y, f"Updated {pushed:%b %Y}", 13, 400, MUTED, anchor="end")
    c.add("</g>")
    end_frame(c)
    return c.render()


def graph(s, t0):
    days = s["days"]
    first = days[0][0]
    offset = (first.weekday() + 1) % 7
    nonzero = sorted(n for _, n in days if n)

    def level(n):
        if not n:
            return 0
        q = [nonzero[int(len(nonzero) * p)] for p in (.25, .5, .75)]
        return 1 + sum(n > v for v in q)

    weeks = (offset + len(days) + 6) // 7
    cell, gap = 13, 3.2
    gx, gy = 78, 78
    W = int(gx + weeks * (cell + gap) + 34)
    H = 228
    c = Card("graph", W, H, "Contribution graph",
             f'{s["total"]} contributions between {first:%d %B %Y} and {s["today"]:%d %B %Y}.')
    frame(c)
    c.add(f'<g{c.anim("up", .8, t0)}>')
    c.text(34, 46, "CONTRIBUTION GRAPH", 12, 500, MUTED, tracking=3)
    c.text(W - 34, 46, f"{first:%b %Y} – {s['today']:%b %Y}", 12.5, 400, SUB, anchor="end")
    c.add("</g>")
    for k, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.text(gx - 12, gy + k * (cell + gap) + cell - 2.5, lab, 11, 400, MUTED, anchor="end")
    last_label = -9
    for idx, (d, n) in enumerate(days):
        pos = idx + offset
        wk, wd = divmod(pos, 7)
        if wd == 0 and d.day <= 7 and wk - last_label >= 3 and wk < weeks - 2:
            c.text(gx + wk * (cell + gap), gy - 10, d.strftime("%b"), 11, 400, MUTED)
            last_label = wk
        x, y = gx + wk * (cell + gap), gy + wd * (cell + gap)
        cls = f' class="w{wk}"' if not STATIC else ""
        c.add(f'<rect{cls} x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="3" fill="{LEVELS[level(n)]}"/>')
    if not STATIC:
        c.css.append(".w0" + "".join(f",.w{k}" for k in range(1, weeks)) +
                     "{transform-box:fill-box;transform-origin:center;animation:pop .5s " + EASE + " 1 both}")
        for k in range(weeks):
            c.css.append(f".w{k}{{animation-delay:{t0 + .25 + k * .022:.3f}s}}")
    ly = gy + 7 * (cell + gap) + 22
    c.add(f'<g{c.anim("fade", .8, t0 + .25 + weeks * .022)}>')
    lx = W - 34 - 5 * (cell + 3) - FONT[400].width("More", 11) - 8
    c.text(lx - 8, ly + cell - 2.5, "Less", 11, 400, MUTED, anchor="end")
    for k, col in enumerate(LEVELS):
        c.add(f'<rect x="{lx + k * (cell + 3):.1f}" y="{ly}" width="{cell}" height="{cell}" rx="3" fill="{col}"/>')
    c.text(lx + 5 * (cell + 3) + 5, ly + cell - 2.5, "More", 11, 400, MUTED)
    c.text(gx, ly + cell - 2.5, f"Updated {DATA['generatedAt'][:10]}", 11, 400, MUTED)
    c.add("</g>")
    end_frame(c)
    return c.render()


def main():
    written = [hero()]
    for i, t in enumerate(CONFIG["tiles"]):
        written.append(tile(i, t))
    s = stats()
    written.append(activity(s))
    blurbs = {f["repo"].lower(): f.get("blurb") for f in CONFIG["featured"]}
    for i, r in enumerate(DATA["repos"]):
        written.append(repo_card(i, r, blurbs.get(r["name"].lower())))
    written.append(graph(s, REPO_START + len(DATA["repos"]) * REPO_STEP + .1))
    for p in written:
        print(f"{p.relative_to(ROOT)}  {p.stat().st_size / 1024:.1f} KB")
    print("mode:", "STATIC (final frame)" if STATIC else "animated")


if __name__ == "__main__":
    main()

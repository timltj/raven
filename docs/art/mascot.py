"""The mascot: a raven that carries a letter on a string. Clear rows of feathers, soft light. 330 x 296, facing right."""

import math
from collections.abc import Iterable
from typing import Any

Colors = dict[str, Any]

LIGHT: Colors = {
    "top": "#3A5174",
    "mid": "#1A2740",
    "low": "#0A101B",
    "shoulder": ("#4A6B9A", "#22365A"),
    "covert": ("#33507C", "#182843"),
    "arm": ("#2F3C6B", "#161E38"),
    "hand": ("#22324F", "#0C1321"),
    "tail": ("#1C2C49", "#0A101C"),
    "edge": "#8DB4E2",
    "rim": "#A9CDF5",
    "beak": ("#66768B", "#27323F", "#10161F"),
    "leg": ("#5A6A7D", "#2A3543"),
    "claw": "#0E151F",
    "string": "#C2965A",
    "ground": ".20",
    "ink": "#070B13",
}
DARK: Colors = {
    "top": "#6484B2",
    "mid": "#32496A",
    "low": "#1C2A3F",
    "shoulder": ("#7FA3D3", "#456A9B"),
    "covert": ("#5F84B6", "#34527D"),
    "arm": ("#5768A6", "#2F3D69"),
    "hand": ("#456089", "#22324D"),
    "tail": ("#3E5983", "#1D2B43"),
    "edge": "#BAD6F7",
    "rim": "#C4DFFC",
    "beak": ("#A2B2C6", "#5B6C82", "#37455A"),
    "leg": ("#93A5BA", "#5C6F86"),
    "claw": "#2C3949",
    "string": "#E0B77C",
    "ground": ".55",
    "ink": "#0A1019",
}

BODY = "M172 38C205 36 228 57 230 88C231 106 228 116 230 130C233 146 237 160 237 178C236 216 204 243 152 246C114 248 86 240 66 226C86 198 98 166 105 130C109 110 108 100 112 85C120 56 142 39 172 38Z"


def short(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".") if abs(v) >= 0.05 else "0"


def feather(
    x: float,
    y: float,
    angle: float,
    L: float,
    W: float,
    fill: str,
    edge: str,
    tip: float = 0.26,
    bright: float = 0.8,
    shaft: float = 0.0,
) -> str:
    """One feather from its root. The light edge is at its tip and its lower side."""
    a, b, t = short(0.32 * W), short(0.54 * W), short(tip * W)

    def side(s: str) -> str:
        return f"C{short(0.34 * L)} {s}{b} {short(0.72 * L)} {s}{b} {short(0.93 * L)} {s}{t}"

    whole = f"M0 -{a}{side('-')}Q{short(1.03 * L)} 0 {short(0.93 * L)} {t}C{short(0.72 * L)} {b} {short(0.34 * L)} {b} 0 {a}Z"
    light = f"M{short(0.22 * L)} -{short(0.485 * W)}C{short(0.45 * L)} -{b} {short(0.74 * L)} -{b} {short(0.93 * L)} -{t}Q{short(1.03 * L)} 0 {short(0.93 * L)} {t}"
    s = f'<path d="{whole}" fill="url(#{fill})"/><path d="{light}" fill="none" stroke="{edge}" stroke-opacity="{short(bright)}" stroke-width="1.5" stroke-linecap="round"/>'
    if shaft:
        s += f'<path d="M{short(0.3 * L)} 0H{short(0.86 * L)}" stroke="{edge}" stroke-opacity="{shaft}" stroke-width="1.2" stroke-linecap="round"/>'
    return f'<g transform="translate({short(x)} {short(y)})rotate({short(-angle)})">{s}</g>'


def mascot(c: Colors) -> str:
    def lin(
        i: str, stops: Iterable[tuple[float, str]], x1: float = 0, y1: float = 0, x2: float = 0, y2: float = 1
    ) -> str:
        return (
            f'<linearGradient id="{i}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">'
            + "".join(f'<stop offset="{o}" stop-color="{s}"/>' for o, s in stops)
            + "</linearGradient>"
        )

    def along(i: str, pair: tuple[str, str]) -> str:
        return lin(i, ((0, pair[1]), (1, pair[0])), 0, 0, 1, 0)

    def soft(i: str, pair: tuple[str, str]) -> str:
        return f'<linearGradient id="{i}"><stop offset=".06" stop-color="{pair[1]}" stop-opacity="0"/><stop offset=".48" stop-color="{pair[1]}"/><stop offset="1" stop-color="{pair[0]}"/></linearGradient>'

    defs = (
        lin("mb", ((0, c["top"]), (0.4, c["mid"]), (1, c["low"])), 0.35, 0, 0.55, 1)
        + along("ms", c["shoulder"])
        + along("mc", c["covert"])
        + along("ma", c["arm"])
        + along("mh", c["hand"])
        + along("mt", c["tail"])
        + soft("mS", c["shoulder"])
        + soft("mC", c["covert"])
        + soft("mH", (c["hand"][0], c["mid"]))
        + lin("mk", ((0, c["beak"][0]), (0.55, c["beak"][1]), (1, c["beak"][2])))
        + lin("ml", ((0, c["beak"][1]), (1, c["beak"][2])))
        + lin("mg", ((0, c["leg"][0]), (1, c["leg"][1])))
        + f'<linearGradient id="mj" gradientUnits="userSpaceOnUse" x1="0" y1="264" x2="0" y2="284"><stop stop-color="{c["leg"][0]}"/><stop offset="1" stop-color="{c["leg"][1]}"/></linearGradient>'
        + lin("mp", ((0, "#FFFFFF"), (1, "#D3E2F3")))
        + lin("mf", ((0, "#FDFEFF"), (1, "#C6D9EE")))
        + lin("mw", ((0, "#4AA8F0"), (1, "#1262A6")))
        + lin("mi", ((0, "#2F6FAE"), (1, "#BFE0FF")))
        + f'<radialGradient id="mo"><stop stop-color="#000" stop-opacity="{c["ground"]}"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient><radialGradient id="mr" cx=".4" cy=".28" r=".62"><stop stop-color="{c["rim"]}" stop-opacity=".36"/><stop offset="1" stop-color="{c["rim"]}" stop-opacity="0"/></radialGradient>'
        + f'<clipPath id="mv"><path d="{BODY}"/></clipPath><filter id="m6" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="6"/></filter><filter id="m2" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="2"/></filter>'
        + '<filter id="md" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="-1" dy="2.5" stdDeviation="2" flood-color="#000" flood-opacity=".42"/></filter>'
    )
    e = c["edge"]
    g = ['<ellipse cx="160" cy="281" rx="92" ry="10" fill="url(#mo)"/>']
    # The tail, and the legs with their feathers.
    for a, l in ((203, 104), (208, 111), (213, 116), (218, 113), (223, 106)):
        g.append(feather(100, 212, a, l, 27, "mt", e, 0.34, 0.45, 0.22))
    for x in (188, 144):
        for toe, claw in (
            (
                f"M{x} 270C{x - 5} 270 {x - 9} 272 {x - 12} 276",
                f"M{x - 14.5} 273.5C{x - 17} 277 {x - 18} 280 {x - 17.5} 284C{x - 14} 282.5 {x - 11} 280.5 {x - 9.5} 277.5Z",
            ),
            (
                f"M{x} 271C{x + 5} 272 {x + 8} 275 {x + 10} 280",
                f"M{x + 7} 279.5C{x + 9} 284 {x + 12} 286.5 {x + 16} 287.5C{x + 16} 283.5 {x + 15} 280.5 {x + 12.500} 277.5Z",
            ),
            (
                f"M{x} 270C{x + 8} 268 {x + 15} 270 {x + 19} 274.5",
                f"M{x + 16.5} 274.5C{x + 19} 278.5 {x + 22} 280.5 {x + 26} 281C{x + 25.5} 277 {x + 24} 274 {x + 21.500} 271.500Z",
            ),
        ):
            g.append(
                f'<path d="{claw}" fill="{c["claw"]}"/><path d="{toe}" fill="none" stroke="url(#mj)" stroke-width="6.5" stroke-linecap="round"/>'
            )
        g.append(
            f'<path d="M{x} 238V271" stroke="{c["leg"][1]}" stroke-width="7" stroke-linecap="round"/><path d="M{x - 1.4} 242V268" stroke="{c["leg"][0]}" stroke-width="2.6" stroke-linecap="round" stroke-dasharray="4.5 3"/>'
        )
        g += [
            feather(x + d, 228, a, l, 15, "mh", e, 0.2, 0.3) for d, a, l in ((-9, 262, 26), (9, 280, 26), (0, 271, 31))
        ]
    # The body, with light on the head and along the breast.
    g.append(
        f'<path d="{BODY}" fill="url(#mb)"/><g clip-path="url(#mv)"><ellipse cx="170" cy="72" rx="68" ry="52" fill="url(#mr)"/><path d="M236 150C240 212 204 243 152 246" fill="none" stroke="{c["rim"]}" stroke-opacity=".55" stroke-width="8" filter="url(#m6)"/></g>'
    )
    for x, y, a, l in (
        (212, 196, 236, 15),
        (196, 216, 226, 15),
        (219, 176, 243, 14),
        (203, 178, 236, 14),
        (212, 214, 228, 12),
        (182, 228, 214, 13),
        (222, 156, 250, 13),
        (208, 158, 242, 13),
    ):
        r = math.radians(a)
        px, py = x + l * math.cos(r), y - l * math.sin(r)
        g.append(
            f'<path d="M{x} {y}Q{short((x + px) / 2 + 4)} {short((y + py) / 2 + 4)} {short(px)} {short(py)}" fill="none" stroke="{e}" stroke-opacity=".28" stroke-width="2" stroke-linecap="round"/>'
        )
    # The shaggy throat.
    for x, y, a, l in (
        (221, 143, 266, 37),
        (209, 140, 255, 38),
        (224, 128, 270, 36),
        (212, 124, 258, 38),
        (199, 122, 247, 36),
        (222, 110, 272, 34),
        (209, 107, 259, 36),
        (196, 107, 247, 34),
    ):
        g.append(feather(x, y, a, l, 14, "mH", e, 0.05, 0.45))
    # The wing: from its tip to the shoulder, row by row.
    ax, ay, dx, dy, px, py = 171, 142, -0.745, 0.667, 0.667, 0.745

    def row(
        dist: float,
        half: float,
        count: int,
        L: float,
        W: float,
        fill: str,
        bright: float,
        tip: float,
        spread: float,
        arc: float = 9,
        shaft: float = 0.0,
        shift: float = 0.0,
        grow: float = 0.0,
    ) -> str:
        out = ""
        for i in range(count):
            v = 1 - 2 * i / (count - 1)
            d = dist - arc * v * v
            x, y = ax + dx * d + px * (half * v + shift), ay + dy * d + py * (half * v + shift)
            out += feather(x, y, 221.8 - spread * v, L * (1 + grow * v), W, fill, e, tip, bright, shaft)
        return f'<g filter="url(#md)">{out}</g>'

    g.append(row(52, 19, 5, 118, 21, "mh", 0.5, 0.16, 7, 0, 0.2, 4, 0.10))
    g.append(row(38, 27, 6, 88, 22, "ma", 0.6, 0.26, 11, 4, 0.22, 0, 0.06))
    g.append(row(26, 33, 6, 56, 22, "mc", 0.7, 0.3, 15, 8))
    g.append(row(7, 34, 6, 46, 20, "mC", 0.75, 0.32, 18, 9))
    g.append(row(-9, 31, 6, 39, 18, "mS", 0.8, 0.34, 21, 9))
    g.append(row(-19, 25, 5, 32, 17, "mS", 0.85, 0.34, 25, 9))
    g.append(row(-31, 15, 4, 29, 15, "mS", 0.8, 0.34, 28, 7))
    # The letter hangs on a string that lies in the bill.
    s = c["string"]
    g.append(
        f'<path d="M263 112C266 126 266 136 264 149" fill="none" stroke="{s}" stroke-width="2.4" stroke-opacity=".75"/>'
    )
    g.append(
        '<g transform="translate(264 149)rotate(-5)"><rect x="-39" y="5" width="80" height="56" rx="6" fill="#000" fill-opacity=".28" filter="url(#m2)"/><rect x="-41" y="0" width="80" height="56" rx="6" fill="url(#mp)"/><path d="M-39 53L-9 25M37 53L7 25" stroke="#A9C3DF" stroke-width="1.8" stroke-linecap="round"/>'
        '<path d="M-40 4C-40 1.500 -38 0 -35 0H33C36 0 38 1.500 38 4L5 30C1 33 -3 33 -7 30Z" fill="url(#mf)" stroke="#A9C3DF" stroke-width="1.5" stroke-linejoin="round"/>'
        f'<path d="M-1 0V56M-41 30H39" stroke="{s}" stroke-width="2.6"/><circle cx="-1" cy="30" r="11" fill="#0B3E6B" fill-opacity=".35"/><circle cx="-1" cy="29" r="10.500" fill="url(#mw)"/><path d="M-5.500 29l3.500 3.600l6.500 -7.200" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M-1 0C-10 -9 -17 -5 -14 0C-12 3 -6 2 -1 0C8 -9 15 -6 12 -1C10 3 4 2 -1 0Z" fill="none" stroke="{s}" stroke-width="2.4" stroke-linejoin="round"/></g>'
    )
    # The bill: the lower half, the upper half with its hook, and bristles over its root.
    g.append(
        '<path d="M204 101C230 105 256 106 279 105C268 114 241 120 214 116C206 113 203 107 204 101Z" fill="url(#ml)"/>'
        '<path d="M206 71C233 65 262 71 281 89C288 95 292 102 292 109C292 113 288 114 285 111C280 107 273 106 265 106C246 107 226 106 204 102C199 92 199 78 206 71Z" fill="url(#mk)"/>'
        f'<path d="M204 102C226 106 246 107 265 106" fill="none" stroke="{c["ink"]}" stroke-width="1.8" stroke-linecap="round"/><path d="M228 74C247 73 264 79 277 92" fill="none" stroke="#fff" stroke-opacity=".5" stroke-width="3.4" stroke-linecap="round" filter="url(#m2)"/><ellipse cx="240" cy="88" rx="5" ry="2.200" transform="rotate(12 240 88)" fill="{c["ink"]}" fill-opacity=".7"/>'
    )
    for y, a, l in ((99, 1, 34), (94, -2, 43), (88, -4, 47), (82, -7, 45), (76, -11, 37)):
        g.append(feather(192, y, a, l, 9, "mH", e, 0.04, 0.4))
    # The string goes over the lower half, on this side.
    g.append(
        f'<path d="M258 106.500C258 118 261 136 263 149" fill="none" stroke="{s}" stroke-width="2.8" stroke-linecap="round"/>'
    )
    g.append(
        f'<clipPath id="mq"><path d="M164 78C170 70 190 69 202 76V100H164Z"/></clipPath><circle cx="182" cy="81" r="14" fill="{c["ink"]}" fill-opacity=".8"/><g clip-path="url(#mq)"><circle cx="182" cy="81" r="11.500" fill="url(#mi)"/><circle cx="183.500" cy="81.500" r="7.800" fill="{c["ink"]}"/><circle cx="187" cy="78" r="3" fill="#fff"/><circle cx="179.500" cy="86" r="1.500" fill="#fff" fill-opacity=".75"/></g><path d="M164 71C171 62 189 61 201 69.500" fill="none" stroke="{e}" stroke-opacity=".55" stroke-width="2.200" stroke-linecap="round"/>'
    )
    for x, y, a, l in (
        (150, 66, 214, 11),
        (160, 54, 205, 11),
        (146, 84, 226, 11),
        (164, 102, 232, 11),
        (150, 104, 234, 11),
        (176, 52, 196, 10),
        (128, 84, 236, 11),
        (134, 104, 244, 11),
        (122, 116, 248, 12),
        (120, 140, 240, 12),
    ):
        r = math.radians(a)
        qx, qy = x + l * math.cos(r), y - l * math.sin(r)
        g.append(
            f'<path d="M{x} {y}Q{short((x + qx) / 2 - 1)} {short((y + qy) / 2 + 4)} {short(qx)} {short(qy)}" fill="none" stroke="{e}" stroke-opacity=".22" stroke-width="2" stroke-linecap="round"/>'
        )
    return f"<defs>{defs}</defs>" + "".join(g)

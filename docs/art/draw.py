"""Draws the pictures of the README, each one for a light and for a dark page.

    uv run python docs/art/draw.py

To look at one on a Mac, make a small picture of it. A large one fills the context of a coding agent:

    qlmanage -t -s 900 -o <folder> docs/art/architecture-light.svg

Each part has a box and one line that says what it does. Blue always means: you decide.
"""

import re
import sys
from collections.abc import Callable
from pathlib import Path

import mascot

HERE = Path(__file__).parent
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
WIDTH = 1280  # On a phone it becomes about 400, so no text is smaller than 21.
NAME, TEXT = 31, 26

Colors = dict[str, str]
Icon = Callable[[float, float], str]

LIGHT: Colors = {
    "page": "#F4F6F8",
    "zone": "#E9F2FB",
    "line": "#CBD5DF",
    "card": "#FFFFFF",
    "ink": "#15202B",
    "mute": "#566370",
    "you": "#1877C9",
    "soft": "#DCECFA",
    "on you": "#FFFFFF",
    "arrow": "#7D8A97",
    "claude": "#C9623F",
    "telegram": "#2AA1DC",
    "docker": "#1D7FD6",
    "envoy": "#AC6199",
    "mlflow": "#0194E2",
}
DARK: Colors = {
    "page": "#151B23",
    "zone": "#16283A",
    "line": "#3A4754",
    "card": "#212A34",
    "ink": "#E9EEF3",
    "mute": "#A3B0BD",
    "you": "#5CB2F5",
    "soft": "#17354F",
    "on you": "#0D1117",
    "arrow": "#8A98A6",
    "claude": "#E58A68",
    "telegram": "#4DB8EA",
    "docker": "#4BA3F2",
    "envoy": "#CF8ABF",
    "mlflow": "#43B8F3",
}

# Line icons, drawn around 0,0.
PERSON = '<circle cy="-9" r="8"/><path d="M-15 17 a15 14 0 0 1 30 0"/>'
SHIELD = '<path d="M0 -18 l16 6 v11 c0 11 -7 17 -16 21 c-9 -4 -16 -10 -16 -21 v-11 z"/><path d="M-7 1 l5 5 l9 -10"/>'
GLOBE = '<circle r="17"/><ellipse rx="7.5" ry="17"/><path d="M-17 0 h34"/>'
KEY = '<circle cx="-7" cy="4" r="7"/><path d="M-2 -1 l14 -14 M7 -10 l5 5 M12 -15 l4 4"/>'


def text(x: float, y: float, words: str, color: str, size: int = TEXT, weight: int = 400, at: str = "start") -> str:
    return (
        f'<text x="{x}" y="{y}" fill="{color}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{at}">{words}</text>'
    )


def rect(x: float, y: float, w: float, h: float, fill: str, round_: int = 16, line: str = "", width: float = 2) -> str:
    border = f' stroke="{line}" stroke-width="{width}"' if line else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{round_}" fill="{fill}"{border}/>'


def zone(x: float, y: float, w: float, h: float, c: Colors) -> str:
    """A dashed frame around parts that are in the same place."""
    return rect(x, y, w, h, c["zone"], 18, c["docker"], 2.4).replace("/>", ' stroke-dasharray="9 7"/>')


def icon(shape: str, color: str, scale: float = 1.35) -> Icon:
    return lambda x, y: (
        f'<g transform="translate({x} {y}) scale({scale})" fill="none" stroke="{color}" stroke-width="2.4" '
        f'stroke-linecap="round" stroke-linejoin="round">{shape}</g>'
    )


def logo(name: str, color: str, size: float = 46) -> Icon:
    found = re.search(r'<path d="([^"]+)"', (HERE / "icons" / f"{name}.svg").read_text(encoding="utf-8"))
    assert found
    return lambda x, y: (
        f'<path d="{found[1]}" fill="{color}" '
        f'transform="translate({x - size / 2} {y - size / 2}) scale({round(size / 24, 4)})"/>'
    )


def box(x: float, y: float, w: float, h: float, c: Colors, yours: bool = False) -> str:
    return rect(x, y, w, h, c["card"], 16, c["you"] if yours else c["line"], 3 if yours else 2)


def tall(
    x: float, y: float, w: float, h: float, c: Colors, name: str, lines: list[str], sign: Icon, yours: bool = False
) -> str:
    """A box with its icon on top."""
    middle, top = x + w / 2, y + (h - (104 + 34 * len(lines) if lines else 88)) / 2
    drawn = box(x, y, w, h, c, yours) + sign(middle, top + 24)
    drawn += text(middle, top + 88, name, c["ink"], NAME, 650, "middle")
    for number, line in enumerate(lines):
        drawn += text(middle, top + 124 + number * 34, line, c["mute"], at="middle")
    return drawn


def wide(
    x: float, y: float, w: float, h: float, c: Colors, name: str, line: str, sign: Icon, yours: bool = False
) -> str:
    """A box with its icon on the left. A line below the name is only for what the name and the logo don't say."""
    middle = y + h / 2
    drawn = box(x, y, w, h, c, yours) + sign(x + 48, middle)
    if not line:
        return drawn + text(x + 92, middle + 11, name, c["ink"], NAME, 650)
    return drawn + text(x + 92, middle - 7, name, c["ink"], NAME, 650) + text(x + 92, middle + 29, line, c["mute"])


def arrow(path: str, c: Colors, both: bool = True, yours: bool = False) -> str:
    color, end = (c["you"], "your-end") if yours else (c["arrow"], "end")
    start = f' marker-start="url(#{end})"' if both else ""
    return f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.8" marker-end="url(#{end})"{start}/>'


def heading(title: str, line: str, c: Colors) -> str:
    return text(40, 68, title, c["ink"], 42, 700) + (text(40, 110, line, c["mute"], 27) if line else "")


def picture(height: float, title: str, description: str, drawn: str, c: Colors) -> str:
    ends = "".join(
        f'<marker id="{name}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6" markerHeight="6" '
        f'orient="auto-start-reverse"><path d="M1 1 L9 5 L1 9" fill="none" stroke="{color}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/></marker>'
        for name, color in (("end", c["arrow"]), ("your-end", c["you"]))
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
        f'role="img" aria-labelledby="title description"><title id="title">{title}</title>'
        f'<desc id="description">{description}</desc><defs>{ends}</defs>'
        f"{rect(0, 0, WIDTH, height, c['page'], 24)}{drawn}</svg>\n"
    )


def banner(c: Colors) -> str:
    bird = mascot.mascot(mascot.LIGHT if c is LIGHT else mascot.DARK)
    drawn = f'<g transform="translate(46 26)scale(.79)">{bird}</g>'
    drawn += text(312, 130, "Raven", c["ink"], 76, 750)
    drawn += text(315, 184, "Claude drafts your Telegram replies.", c["mute"], 27)
    drawn += text(315, 221, "Nothing goes out without your tap.", c["ink"], 27, 600)
    x: float = 58
    for name, label, w in (
        ("telegram", "Telegram", 172),
        ("claude", "Claude Agent SDK", 262),
        ("docker", "Docker", 154),
    ):
        drawn += rect(x, 288, w, 52, c["card"], 12, c["line"]) + logo(name, c[name], 28)(x + 30, 314)
        drawn += text(x + 54, 322, label, c["ink"], 23, 550)
        x += w + 14
    # A card, as it looks in the bot chat.
    x, y = 822, 26
    drawn += box(796, y, 440, 332, c)
    for top, what, w, words in (
        (42, "New from", 230, "slides are ready!"),
        (136, "Draft for", 266, "looks great, thanks!"),
    ):
        drawn += text(x, y + top, f'{what} <tspan fill="{c["ink"]}" font-weight="650">Alex</tspan>', c["mute"], 24)
        drawn += rect(x, y + top + 14, w, 46, c["page"]) + text(x + 20, y + top + 45, words, c["ink"], 24)
    drawn += button(x, y + 210, 188, "Send", c, main=True) + button(x + 200, y + 210, 188, "Copy to chat", c)
    drawn += button(x, y + 268, 252, "Say what to change", c) + button(x + 264, y + 268, 124, "Dismiss", c)
    description = (
        "A raven has a sealed letter on a string in its bill, and waits. "
        "Claude drafts your Telegram replies. Nothing goes out without your tap."
    )
    return picture(384, "Raven", description, drawn, c)


def button(x: float, y: float, w: float, label: str, c: Colors, main: bool = False) -> str:
    words = text(x + w / 2, y + 33, label, c["on you" if main else "you"], 24, 700 if main else 600, "middle")
    return rect(x, y, w, 50, c["you" if main else "soft"], 12) + words


def said(x: float, y: float, w: float, lines: list[str], c: Colors, yours: bool = False) -> str:
    """One message in the bot chat. What the owner types is blue, and on the right of its panel."""
    drawn = rect(x, y, w, 30 + 34 * len(lines), c["you" if yours else "card"], 18, "" if yours else c["line"])
    for number, line in enumerate(lines):
        drawn += text(x + 22, y + 41 + number * 34, line, c["on you" if yours else "ink"], 25)
    return drawn


def card(x: float, y: float, c: Colors, who: str, draft: str, new: str = "") -> tuple[str, float]:
    """A card with its buttons, as in `card_text.py`. Returns where it ends too."""
    w, parts = 500, [("New from", new), ("Draft for", draft)] if new else [("Draft for", draft)]
    drawn, top = "", y + 22
    for what, words in parts:
        drawn += text(x + 22, top + 24, f"{what} {who}", c["ink"], 25, 700)
        drawn += rect(x + 22, top + 40, w - 44, 50, c["page"], 8) + rect(x + 22, top + 40, 5, 50, c["you"], 2)
        drawn += text(x + 42, top + 74, words, c["ink"], 25)
        top += 110
    end = top + 4
    drawn = rect(x, y, w, end - y, c["card"], 18, c["line"]) + drawn
    drawn += button(x, end + 10, 245, "Send", c, main=True) + button(x + 255, end + 10, 245, "Copy to chat", c)
    drawn += button(x, end + 70, 325, "Say what to change", c) + button(x + 335, end + 70, 165, "Dismiss", c)
    return drawn, end + 120


def chat(c: Colors) -> str:
    left, right, w, top, h = 40, 660, 580, 146, 824
    drawn = heading("Your chat with the bot", "Say what to change, or just ask. Everyone here is made up.", c)
    for x, name in ((left, "When someone writes to you"), (right, "When you want something")):
        drawn += rect(x, top, w, h, c["zone"], 18) + text(x + 24, top + 46, name, c["mute"], 25, 600)
    first, end = card(left + 24, top + 70, c, "Alex", "Thank you so much, I will take a look!", "slides are ready!")
    drawn += first + said(left + w - 324, end + 22, 300, ["shorter, more casual"], c, yours=True)
    drawn += card(left + 24, end + 108, c, "Alex", "nice, thanks! looking now")[0]
    drawn += said(right + w - 494, top + 70, 470, ["what did Alex say about the budget?"], c, yours=True)
    drawn += said(
        right + 24, top + 156, 500, ["Alex wants to stay below 4,000. That was", "on Monday, with the new slides."], c
    )
    drawn += said(right + w - 366, top + 276, 342, ["tell Ben I'm 10 min late"], c, yours=True)
    drawn += card(right + 24, top + 362, c, "Ben", "running 10 min late, sorry!")[0]
    drawn += said(right + w - 386, top + 640, 362, ["Mira's cat is called Biscuit"], c, yours=True)
    drawn += said(right + 24, top + 726, 400, ["Saved: Mira's cat is Biscuit."], c)
    description = (
        "Two parts of the chat between the owner and the bot, with made-up people. "
        "In the first, Alex writes that the slides are ready, and a card shows a draft with the buttons Send, Copy to chat, "
        "Say what to change, and Dismiss. The owner replies: shorter, more casual. A new card has a shorter draft. "
        "In the second, the owner asks what Alex said about the budget and gets the answer. Then they type: tell Ben I'm 10 min "
        "late, and a card with a draft for Ben comes. Last, they say what Mira's cat is called, and the bot saves it."
    )
    return picture(top + h + 40, "Your chat with the bot", description, drawn, c)


def business(c: Colors) -> str:
    columns, w, top, h = (40, 456, 872), 368, 146, 566
    drawn = heading("What happens to a message", "Many chats wait for a reply. Claude prepares it, and you decide.", c)
    for x, name, line, sign in (
        (columns[0], "Telegram", "brings the messages", logo("telegram", c["telegram"])),
        (columns[1], "Claude", "decides what it needs", logo("claude", c["claude"])),
        (columns[2], "You", "have the last word", icon(PERSON, c["you"], 1.25)),
    ):
        drawn += box(x, top, w, h, c, yours=name == "You") + sign(x + 44, top + 52)
        drawn += text(x + 80, top + 47, name, c["ink"], NAME, 700) + text(x + 80, top + 80, line, c["mute"], 24)
    rows = (
        ("Alex", "slides are ready!", "Writes a draft", "in your style", "Send", "or say what to change"),
        ("Sam", "can we meet at 3?", "Asks you first", "before you promise it", "You answer", "then the draft comes"),
        (
            "Jordan",
            "i need sick leave",
            "Writes a draft",
            "and marks it as serious",
            "You review it",
            "then you send it",
        ),
        ("Ben", "ok thanks", "Stays quiet", "no reply needed", "", "nothing to do"),
    )
    for number, (who, said, does, why, act, then) in enumerate(rows):
        y = top + 108 + number * 112
        first, second, third = (x + 18 for x in columns)
        middle = third + (w - 36) / 2
        drawn += rect(first, y, w - 36, 96, c["page"], 12)
        drawn += text(first + 18, y + 38, who, c["mute"]) + text(first + 18, y + 74, said, c["ink"], 28)
        drawn += rect(second, y, w - 36, 96, c["page"], 12)
        drawn += text(second + 18, y + 40, does, c["ink"], 28, 650) + text(second + 18, y + 75, why, c["mute"])
        drawn += arrow(f"M{columns[0] + w + 6} {y + 48} H{columns[1] - 7}", c, both=False)
        if not act:
            drawn += text(middle, y + 57, then, c["mute"], 25, at="middle")
            continue
        drawn += arrow(f"M{columns[1] + w + 6} {y + 48} H{columns[2] - 8}", c, both=False)
        if act == "Send":
            drawn += button(third, y, w - 36, act, c, main=True) + text(
                middle, y + 84, then, c["mute"], 25, at="middle"
            )
        else:
            drawn += rect(third, y, w - 36, 96, c["page"], 12)
            drawn += text(third + 18, y + 40, act, c["you"], 28, 650) + text(third + 18, y + 75, then, c["mute"])
    y, down = top + h + 66, columns[2] + w / 2
    promise = "only after your tap, exactly what is on the card, and only once"
    drawn += wide(40, y, 1200, 100, c, "The bot sends it to Alex", promise, icon(SHIELD, c["you"]), yours=True)
    drawn += arrow(f"M{down} {top + h + 6} V{y - 7}", c, both=False, yours=True)
    drawn += text(down - 18, top + h + 43, "your tap on Send", c["you"], weight=600, at="end")
    description = (
        "Telegram brings the messages, Claude decides what each one needs, and you have the last word. "
        "Alex's slides are ready: Claude writes a draft in your style, and you send it or say what to change. "
        "Sam asks to meet at 3: Claude asks you first, and after your answer the draft comes. "
        "Jordan needs sick leave: Claude writes a draft and marks it as serious, and you review it. "
        "Ben says ok thanks: no reply is needed. "
        "After your tap on Send, the bot sends exactly what is on the card, once."
    )
    return picture(y + 134, "What happens to a message", description, drawn, c)


def volume(x: float, y: float, w: float, h: float, c: Colors, name: str, line: str) -> str:
    """A store of data is a cylinder."""
    r, look = 15, f'stroke="{c["line"]}" stroke-width="2"'
    shape = f"M{x} {y + r} a{w / 2} {r} 0 0 1 {w} 0 v{h - 2 * r} a{w / 2} {r} 0 0 1 -{w} 0 z"
    drawn = f'<path d="{shape}" fill="{c["card"]}" {look}/>'
    drawn += f'<path d="M{x} {y + r} a{w / 2} {r} 0 0 0 {w} 0" fill="none" {look}/>'
    drawn += text(x + w / 2, y + 68, name, c["ink"], NAME, 650, "middle")
    return drawn + text(x + w / 2, y + 101, line, c["mute"], at="middle")


def volume_sign(x: float, y: float, c: Colors) -> str:
    return (
        f'<path d="M{x} {y + 5} a22 5 0 0 1 44 0 v20 a22 5 0 0 1 -44 0 z M{x} {y + 5} a22 5 0 0 0 44 0" '
        f'fill="{c["card"]}" stroke="{c["line"]}" stroke-width="2"/>'
    )


def architecture(c: Colors) -> str:
    drawn = heading("Architecture", "", c)
    drawn += wide(60, 112, 320, 104, c, "Telegram", "Bot API", logo("telegram", c["telegram"]))
    drawn += wide(500, 112, 190, 104, c, "You", "", icon(PERSON, c["you"], 1.25))
    drawn += wide(750, 112, 220, 104, c, "Claude", "API", logo("claude", c["claude"]))
    drawn += wide(990, 112, 250, 104, c, "The web", "only your list", icon(GLOBE, c["you"], 1.25), yours=True)
    # The host.
    drawn += zone(40, 290, 1200, 914, c) + logo("docker", c["docker"], 50)(92, 1126)
    drawn += text(130, 1122, "Your host", c["ink"], NAME, 650) + text(130, 1158, "Docker", c["mute"])
    # The three that do the work.
    drawn += tall(60, 326, 320, 178, c, "raven", [], icon(SHIELD, c["you"]), yours=True)
    drawn += tall(480, 326, 320, 178, c, "raven-agent", ["Claude Agent SDK"], logo("claude", c["claude"], 50))
    drawn += tall(900, 326, 320, 178, c, "raven-proxy", ["Envoy"], logo("envoy", c["envoy"], 54))
    # What they keep and read.
    drawn += volume(110, 592, 270, 126, c, "raven-data", "Telegram chats")
    drawn += volume(480, 592, 320, 126, c, "raven-agent", "Claude sessions, memory")
    drawn += wide(900, 603, 320, 104, c, ".env", "tokens, settings", icon(KEY, c["ink"], 1.25))
    # The traces.
    drawn += tall(480, 794, 320, 178, c, "raven-mlflow", ["MLflow"], logo("mlflow", c["mlflow"], 50))
    drawn += tall(900, 794, 320, 178, c, "raven-trace-page", ["Envoy"], logo("envoy", c["envoy"], 54))
    drawn += volume(480, 1048, 320, 126, c, "raven-traces", "30-day retention")
    drawn += wide(900, 1272, 320, 104, c, "Your browser", "127.0.0.1:5151", icon(PERSON, c["you"], 1.25))
    # Who calls whom, and how.
    for path in (
        "M494 164 H387",
        "M220 320 V223",
        "M386 415 H473",
        "M806 415 H893",
        "M935 320 V223",
        "M1115 320 V223",
        "M170 510 V585",
        "M640 510 V585",
        "M520 510 V548 H330 V585",
        "M1060 597 V511",
        "M84 510 V883 H473",
        "M640 978 V1041",
        "M894 883 H807",
        "M1060 1266 V979",
    ):
        drawn += arrow(path, c, both=False)
    for x, y, words, at in (
        (238, 270, "HTTPS", "start"),
        (953, 270, "HTTPS", "start"),
        (1133, 270, "HTTPS", "start"),
        (430, 401, "HTTP", "middle"),
        (850, 401, "HTTP", "middle"),
        (425, 538, "read-only", "middle"),
        (1078, 561, "only the login", "start"),
        (278, 869, "HTTP", "middle"),
        (850, 869, "HTTP", "middle"),
        (1078, 1246, "HTTP", "start"),
    ):
        drawn += text(x, y, words, c["mute"], 22, at=at)
    # What the shapes mean.
    drawn += rect(62, 1298, 44, 30, c["card"], 8, c["line"]) + text(120, 1322, "Container or service", c["mute"], 23)
    drawn += volume_sign(62, 1346, c) + text(120, 1370, "Stored data", c["mute"], 23)
    drawn += rect(400, 1298, 44, 30, c["card"], 8, c["you"], 3) + text(458, 1322, "You decide", c["mute"], 23)
    drawn += zone(400, 1346, 44, 30, c).replace('rx="18"', 'rx="8"') + text(
        458, 1370, "Runs on your host", c["mute"], 23
    )
    description = (
        "A container diagram after the C4 model. The host is your computer or a cloud server with Docker, and has five "
        "containers. The container raven is the bot: it reads the chats, shows cards, and sends only after your tap. It calls "
        "the Telegram Bot API with long polling, keeps chats and cards in the volume raven-data, and asks the agent for work "
        "over HTTP. The container raven-agent runs Claude through the Claude Agent SDK. It has no secrets and no internet of "
        "its own, can only read the chats, and keeps the conversation and the memory in the volume raven-agent. Its only way "
        "out is the container raven-proxy. That one is Envoy: it adds your login to each request to the Claude API, and opens "
        "only the sites on your allowlist. Of the file .env, each container gets only what it needs, and only the proxy gets "
        "the login. The bot also sends a trace of each run to the container raven-mlflow, which has no internet and keeps it "
        "for 30 days in the volume raven-traces. The container raven-trace-page is a second Envoy, which passes the page of "
        "MLflow on to your browser at 127.0.0.1:5151."
    )
    return picture(1416, "Architecture", description, drawn, c)


def main() -> None:
    to = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    for draw in (banner, chat, business, architecture):
        for name, colors in (("light", LIGHT), ("dark", DARK)):
            (to / f"{draw.__name__}-{name}.svg").write_text(draw(colors), encoding="utf-8")


if __name__ == "__main__":
    main()

"""Builds the branded Title Commitment & Lien Agent user guides (PDF), one per role, for the app's Help page:

    uv run python docs/guide/build_guide.py      ->  web/public/guides/Title_Commitment_Lien_Agent_*_Guide.pdf

TC Guide (Members): sections 1-13 and the Quick Reference Card. Team Leader Guide: the same plus section 14,
approving lessons. Manager Guide: section 14 also covers Team, Settings and Connections. The page (Help, from your
photo) offers each person theirs (web/src/pages/Help.jsx).

Screenshots in docs/guide/shots/ come from the page on the local emulators with made-up sample deals
(titleagent/demo.py, TITLE_AGENT_DEMO=1), never real ones.
Fonts: Baloo 2 and Nunito Sans (SIL Open Font License), the same as the app.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import date
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    Image,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SHOTS = HERE / "shots"
CROPS = HERE / ".crops"  # cropped copies of the screenshots, rebuilt each time (gitignored)
OUT = ROOT / "web" / "public" / "guides"  # served by the page at /guides/…
# reader → (the guide's name, who it's for, its file); web/src/pages/Help.jsx links the same files
GUIDES = {
    "member": ("TC Guide", "For: Transaction Coordinators (Members)", "Title_Commitment_Lien_Agent_TC_Guide.pdf"),
    "lead": ("Team Leader Guide", "For: Team Leaders (and anyone who approves lessons)",
             "Title_Commitment_Lien_Agent_Team_Leader_Guide.pdf"),
    "manager": ("Manager Guide", "For: Managers and the Owner", "Title_Commitment_Lien_Agent_Manager_Guide.pdf"),
}
LOGO = ROOT / "web" / "public" / "logo-full.png"
APP = "Title Commitment &amp; Lien Agent"  # in the guide's text (markup)
APP_TEXT = "Title Commitment & Lien Agent"  # drawn straight on the page

# brand (web/src/styles.css)
INDIGO, RED, GREEN = colors.HexColor("#4D458A"), colors.HexColor("#BD2239"), colors.HexColor("#109648")
INK, BODY, MUTED = colors.HexColor("#211E33"), colors.HexColor("#47445A"), colors.HexColor("#767388")
LAV, ACCENT_SOFT, LINE = colors.HexColor("#F2F1F9"), colors.HexColor("#EAE9F4"), colors.HexColor("#DDDBEA")
WARN_BG, WARN = colors.HexColor("#FFF3D1"), colors.HexColor("#8A5A00")
BAD_BG, GOOD_BG, ORANGE = colors.HexColor("#FBF0F2"), colors.HexColor("#EAF7EF"), colors.HexColor("#B45309")
ORANGE_BG = colors.HexColor("#FFF1E0")

PAGE_W, PAGE_H = letter
MARGIN = 0.75 * inch
WIDTH = PAGE_W - 2 * MARGIN


def fonts() -> None:
    f = HERE / "fonts"
    for name, file in (("Baloo", "Baloo2-700.ttf"), ("Baloo-Semi", "Baloo2-600.ttf"), ("Nunito", "NunitoSans-400.ttf"),
                       ("Nunito-Semi", "NunitoSans-600.ttf"), ("Nunito-Bold", "NunitoSans-700.ttf"),
                       ("Nunito-Italic", "NunitoSans-400i.ttf"), ("Nunito-Black", "NunitoSans-800.ttf")):
        pdfmetrics.registerFont(TTFont(name, str(f / file)))
    pdfmetrics.registerFont(TTFont("DejaVu", str(f / "DejaVuSans.ttf")))  # ✓ ✗ ★ →, missing from the brand fonts
    pdfmetrics.registerFontFamily("Nunito", normal="Nunito", bold="Nunito-Bold", italic="Nunito-Italic",
                                  boldItalic="Nunito-Bold")


fonts()
S = {
    "h1": ParagraphStyle("h1", fontName="Baloo", fontSize=22, leading=26, textColor=INDIGO, spaceAfter=4),
    "h2": ParagraphStyle("h2", fontName="Baloo", fontSize=14.5, leading=18, textColor=INDIGO, spaceBefore=10,
                         spaceAfter=3, keepWithNext=1),
    "lead": ParagraphStyle("lead", fontName="Nunito", fontSize=11, leading=16, textColor=BODY, spaceAfter=8),
    "p": ParagraphStyle("p", fontName="Nunito", fontSize=10, leading=14.5, textColor=BODY, spaceAfter=6),
    "small": ParagraphStyle("small", fontName="Nunito", fontSize=8.5, leading=11.5, textColor=MUTED),
    "cap": ParagraphStyle("cap", fontName="Nunito-Italic", fontSize=8.5, leading=11, textColor=MUTED,
                          alignment=TA_CENTER, spaceBefore=3, spaceAfter=10),
    "cell": ParagraphStyle("cell", fontName="Nunito", fontSize=9, leading=12, textColor=BODY),
    "cellb": ParagraphStyle("cellb", fontName="Nunito-Bold", fontSize=9, leading=12, textColor=INK),
    "th": ParagraphStyle("th", fontName="Nunito-Bold", fontSize=9, leading=12, textColor=colors.white),
    "step": ParagraphStyle("step", fontName="Nunito", fontSize=10, leading=14.5, textColor=BODY),
    "toc": ParagraphStyle("toc", fontName="Nunito-Semi", fontSize=11, leading=20, textColor=INK),
}


# ---------------------------------------------------------------- the in-app guide (Help)
# Each building block below also writes the same content as HTML, so the page's Help shows the guide inside the app
# (web/src/pages/Help.jsx reads OUT/guides.json), as the Universal Team Hub's Help does. Pictures go to OUT/img.
WEB: list[str] | None = None  # the HTML of the guide being built
NAV: list[dict] = []  # its sections, for Help's contents list
WEB_IMG = OUT / "img"
WEB_USED: set[str] = set()


def emit(html: str) -> None:
    if WEB is not None:
        WEB.append(html)


def web(text: str) -> str:
    """The guide's mini-markup (ReportLab) as HTML: <font name=… color=…> becomes a span (bold for the bold faces)."""
    def font(m: re.Match) -> str:
        name, color = re.search(r'name="([^"]*)"', m.group(1)), re.search(r'color="([^"]*)"', m.group(1))
        css = ([f"color:{color.group(1)}"] if color and color.group(1).lower() not in ("white", "#ffffff") else []) + \
              (["font-weight:700"] if name and re.search(r"Bold|Black|Baloo", name.group(1)) else [])
        return f'<span style="{";".join(css)}">' if css else "<span>"
    return re.sub(r"<font\b([^>]*)>", font, text).replace("</font>", "</span>")


def web_image(name: str, crop, box: tuple[int, int]) -> tuple[str, int, int]:
    """A light copy of a (cropped) screenshot for the page: (its /guides/img/… path, width, height)."""
    im = PILImage.open(SHOTS / f"{name}.jpg").convert("RGB")
    if crop:
        w, h = im.size
        im = im.crop((int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)))
    im.thumbnail(box, PILImage.LANCZOS)
    tag = hashlib.sha1(repr(crop).encode()).hexdigest()[:6]
    file = f"{name}-{tag}.jpg"
    if file not in WEB_USED:
        WEB_IMG.mkdir(parents=True, exist_ok=True)
        im.save(WEB_IMG / file, quality=78, optimize=True, progressive=True)
        WEB_USED.add(file)
    return f"/guides/img/{file}", im.width, im.height


# ---------------------------------------------------------------- building blocks
SYMBOLS = "✓✗★→"


def Para(text: str, style: ParagraphStyle, **kw) -> Paragraph:
    for ch in SYMBOLS:
        text = text.replace(ch, f'<font name="DejaVu">{ch}</font>')
    return Paragraph(text, style, **kw)


def P(text: str, style: str = "p") -> Paragraph:
    if style == "h1":  # the Quick Reference Card's heading: a section of its own in Help's contents
        NAV.append({"id": "sec-ref", "num": "★", "title": html.unescape(text)})
        emit(f'<h2 id="sec-ref" data-sec><span class="g-num">★</span>{web(text)}</h2>')
    else:
        tag = {"h2": "h3", "lead": 'p class="g-lead"', "small": 'p class="g-small"'}.get(style, "p")
        emit(f"<{tag}>{web(text)}</{tag.split()[0]}>")
    return Para(text, S[style])


def section(n: int, title: str, lead: str = "", need: float = 3.2) -> list:
    """need: inches the heading and what follows it need, or it starts on a new page."""
    badge = Table([[Para(f'<font name="Nunito-Black" color="white">{n}</font>',
                              ParagraphStyle("b", fontSize=11, leading=13, alignment=TA_CENTER))]],
                  colWidths=[0.32 * inch], rowHeights=[0.32 * inch])
    badge.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), RED), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("ROUNDEDCORNERS", [5, 5, 5, 5]), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    head = Table([[badge, Para(title, S["h1"])]], colWidths=[0.45 * inch, WIDTH - 0.45 * inch])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    head.keepWithNext = True
    NAV.append({"id": f"sec-{n}", "num": f"{n:02d}", "title": html.unescape(title)})  # shown as text, not markup
    emit(f'<h2 id="sec-{n}" data-sec><span class="g-num">{n:02d}</span>{web(title)}</h2>')
    out = [CondPageBreak(need * inch), head]
    if lead:
        intro = P(lead, "lead")
        intro.keepWithNext = True
        out.append(intro)
    return out


def steps(items: list[str]) -> Table:
    emit('<ol class="g-steps">' + "".join(f"<li>{web(t)}</li>" for t in items) + "</ol>")
    rows = []
    for i, t in enumerate(items, 1):
        num = Table([[Para(f'<font name="Nunito-Black" color="#4D458A">{i}</font>',
                                ParagraphStyle("n", fontSize=9.5, leading=11, alignment=TA_CENTER))]],
                    colWidths=[0.24 * inch], rowHeights=[0.24 * inch])
        num.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), ACCENT_SOFT), ("ROUNDEDCORNERS", [12, 12, 12, 12]),
                                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                 ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
        rows.append([num, Para(t, S["step"])])
    t = Table(rows, colWidths=[0.38 * inch, WIDTH - 0.38 * inch])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 1)]))
    return t


def bullets(items: list[str]) -> list:
    emit('<ul class="g-list">' + "".join(f"<li>{web(t)}</li>" for t in items) + "</ul>")
    return [Para(t, ParagraphStyle("bl", parent=S["p"], leftIndent=12, bulletIndent=2, spaceAfter=3),
                      bulletText="•") for t in items]


def box(text: str, kind: str = "tip", title: str = "") -> Table:
    bg, edge, label = {"tip": (ACCENT_SOFT, INDIGO, "Tip"), "warn": (WARN_BG, WARN, "Important"),
                       "bad": (BAD_BG, RED, "Watch out"), "good": (GOOD_BG, GREEN, "Good to know")}[kind]
    emit(f'<div class="g-box g-{kind}"><b>{web(title or label)}.</b> {web(text)}</div>')
    content = Para(f'<font name="Nunito-Bold" color="{edge.hexval()}">{title or label}.</font> {text}', S["p"])
    t = Table([[content]], colWidths=[WIDTH])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("ROUNDEDCORNERS", [8, 8, 8, 8]),
                           ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                           ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                           ("LINEBEFORE", (0, 0), (0, -1), 3, edge)]))
    return KeepTogether([Spacer(1, 3), t, Spacer(1, 7)])


def table(head: list[str], rows: list[list[str]], widths: list[float], first_bold: bool = True) -> Table:
    emit('<div class="g-table"><table><thead><tr>' + "".join(f"<th>{web(h)}</th>" for h in head)
         + "</tr></thead><tbody>"
         + "".join("<tr>" + "".join(f'<td{" class=b" if i == 0 and first_bold else ""}>{web(c)}</td>'
                                    for i, c in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table></div>")
    data = [[Para(h, S["th"]) for h in head]]
    for r in rows:
        data.append([Para(c, S["cellb"] if (i == 0 and first_bold) else S["cell"]) for i, c in enumerate(r)])
    t = Table(data, colWidths=[w * WIDTH for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), INDIGO), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LAV]),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE), ("ROUNDEDCORNERS", [8, 8, 8, 8]),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                           ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7)]))
    return KeepTogether([t, Spacer(1, 8)])


def shot(name: str, caption: str, width: float = 1.0, crop: tuple[float, float, float, float] | None = None,
         max_h: float = 4.6) -> KeepTogether:
    """A screenshot with a thin frame. crop = (left, top, right, bottom) as fractions of the image."""
    CROPS.mkdir(exist_ok=True)
    im = PILImage.open(SHOTS / f"{name}.jpg").convert("RGB")
    if crop:
        w, h = im.size
        im = im.crop((int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)))
    if im.width > 1700:  # about 240 dpi across the page: sharp in print, light enough to email
        im = im.resize((1700, round(im.height * 1700 / im.width)), PILImage.LANCZOS)
    src = CROPS / f"{name}-{'-'.join(f'{c:.2f}' for c in (crop or (0, 0, 1, 1)))}.jpg"
    im.save(src, quality=82, optimize=True)
    pw, ph = im.size
    w = WIDTH * width
    h = w * ph / pw
    if h > max_h * inch:  # keep tall shots on one page
        h = max_h * inch
        w = h * pw / ph
    img = Image(str(src), width=w, height=h)
    frame = Table([[img]], colWidths=[w + 6])
    frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, LINE), ("ROUNDEDCORNERS", [6, 6, 6, 6]),
                               ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    url, iw, ih = web_image(name, crop, (1100, 1400))
    emit(f'<figure class="g-shot" style="max-width:{round(width * 100)}%"><img src="{url}" width="{iw}" height="{ih}" '
         f'alt="" loading="lazy"><figcaption>{web(caption)}</figcaption></figure>')
    return KeepTogether([Spacer(1, 4), frame, Para(caption, S["cap"])])


def pair(left: str, right: str, caption: str, height: float = 4.3) -> KeepTogether:
    """Two phone screenshots side by side."""
    cells = []
    for name in (left, right):
        w, h = PILImage.open(SHOTS / f"{name}.jpg").size
        cells.append(Image(str(SHOTS / f"{name}.jpg"), width=height * inch * w / h, height=height * inch))
    t = Table([cells], colWidths=[WIDTH / 2.6] * 2)
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    imgs = [web_image(n, None, (520, 1000)) for n in (left, right)]
    emit('<figure class="g-pair"><div>'
         + "".join(f'<img src="{u}" width="{w}" height="{h}" alt="" loading="lazy">' for u, w, h in imgs)
         + f"</div><figcaption>{web(caption)}</figcaption></figure>")
    return KeepTogether([Spacer(1, 4), t, Para(caption, S["cap"])])


def flow() -> KeepTogether:
    """The Team Hub connection as a picture: what goes over, and what comes back."""
    def node(title: str, sub: str, bg) -> Table:
        t = Table([[Para(title, ParagraphStyle("nt", fontName="Baloo", fontSize=13, leading=15, textColor=INDIGO,
                                               alignment=TA_CENTER))],
                   [Para(sub, ParagraphStyle("ns", parent=S["cell"], alignment=TA_CENTER))]],
                  colWidths=[1.95 * inch])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("ROUNDEDCORNERS", [8, 8, 8, 8]),
                               ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        return t

    arrow = ParagraphStyle("ar", parent=S["cell"], alignment=TA_CENTER)
    mid = Table([[Para('<font name="Nunito-Bold" color="#BD2239">Closing Blockers →</font><br/>'
                       'one task per deal, one subtask per blocker, with its action, source and due date', arrow)],
                 [Spacer(1, 6)],
                 [Para('<font name="Nunito-Bold" color="#109648">← ticked / unticked</font><br/>'
                       'a blocker ticked done there is Cleared here; unticked is Open again', arrow)]],
                colWidths=[2.3 * inch])
    t = Table([[node(APP, "title.totalchb.com<br/>where the list is worked", LAV), mid,
                node("Universal Team Hub", "hub.totalchb.com<br/>where the team's tasks live", ACCENT_SOFT)]],
              colWidths=[2.15 * inch, 2.7 * inch, 2.15 * inch])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (-1, -1), "CENTER")]))
    emit(f'<div class="g-flow"><div class="g-node"><b>{APP}</b><span>title.totalchb.com, where the list is worked'
         '</span></div><div class="g-arrows"><p><b style="color:#BD2239">Closing Blockers →</b> one task per deal, one '
         'subtask per blocker, with its action, source and due date</p><p><b style="color:#109648">← ticked / '
         'unticked</b> a blocker ticked done there is Cleared here; unticked is Open again</p></div>'
         '<div class="g-node"><b>Universal Team Hub</b><span>hub.totalchb.com, where the team\'s tasks live</span>'
         '</div></div>')
    return KeepTogether([Spacer(1, 4), t, Spacer(1, 10)])


# ---------------------------------------------------------------- pages
def cover(c, doc) -> None:
    c.saveState()
    c.setFillColor(LAV)
    c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    # soft brand glows, like the page's moving background
    for x, y, r, col, alpha in ((0.05, 1.02, 4.2, INDIGO, 0.10), (1.0, 0.95, 3.4, RED, 0.06),
                                (0.6, -0.05, 3.8, GREEN, 0.05)):
        c.setFillColor(col, alpha=alpha)
        c.circle(x * PAGE_W, y * PAGE_H, r * inch, stroke=0, fill=1)
    c.setFillColor(INDIGO)
    c.rect(0, 0, PAGE_W, 1.15 * inch, stroke=0, fill=1)
    lw, lh = PILImage.open(LOGO).size
    c.drawImage(str(LOGO), MARGIN, PAGE_H - 2.55 * inch, width=3.6 * inch, height=3.6 * inch * lh / lw, mask="auto")
    c.setFillColor(INDIGO)
    c.setFont("Baloo", 38)
    c.drawString(MARGIN, PAGE_H - 4.1 * inch, "Title Commitment &")
    c.setFillColor(RED)
    c.drawString(MARGIN, PAGE_H - 4.65 * inch, "Lien Agent")
    c.setFont("Baloo-Semi", 22)
    c.setFillColor(INDIGO)
    c.drawString(MARGIN, PAGE_H - 5.2 * inch, doc.guide[0])
    c.setFont("Nunito", 13)
    c.setFillColor(BODY)
    y = PAGE_H - 5.8 * inch
    for line in ("How to review a title commitment, work the list,",
                 "and get every deal to the closing table."):
        c.drawString(MARGIN, y, line)
        y -= 19
    c.setFont("Nunito-Bold", 11)
    c.setFillColor(INK)
    c.drawString(MARGIN, PAGE_H - 6.85 * inch, doc.guide[1])
    c.setFont("Nunito", 10)
    c.setFillColor(MUTED)
    c.drawString(MARGIN, PAGE_H - 7.12 * inch, f"Version 2.8 · {date.today():%B %Y} · title.totalchb.com")
    c.setFillColor(colors.white)
    c.setFont("Nunito-Bold", 9.5)
    c.drawString(MARGIN, 0.62 * inch, "Total Cash Home Buyers · Internal use only")
    c.setFont("Nunito", 9)
    c.drawRightString(PAGE_W - MARGIN, 0.62 * inch, "Screens show made-up sample deals")
    c.restoreState()


def inner(c, doc) -> None:
    c.saveState()
    lw, lh = PILImage.open(LOGO).size
    c.drawImage(str(LOGO), MARGIN, PAGE_H - 0.62 * inch, width=1.2 * inch, height=1.2 * inch * lh / lw, mask="auto")
    c.setFont("Nunito-Semi", 8.5)
    c.setFillColor(MUTED)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 0.5 * inch, f"{APP_TEXT} · {doc.guide[0]}")
    c.setStrokeColor(LINE)
    c.setLineWidth(0.6)
    c.line(MARGIN, PAGE_H - 0.72 * inch, PAGE_W - MARGIN, PAGE_H - 0.72 * inch)
    c.line(MARGIN, 0.62 * inch, PAGE_W - MARGIN, 0.62 * inch)
    c.drawString(MARGIN, 0.42 * inch, "Total Cash Home Buyers · Internal use only")
    c.setFillColor(INDIGO)
    c.setFont("Nunito-Bold", 9)
    c.drawRightString(PAGE_W - MARGIN, 0.42 * inch, str(doc.page))
    c.restoreState()


SECTIONS = [
    f"What The {APP} Does", "Signing In", "Finding Your Way Around", "Reviewing A New Commitment",
    "Reading A Deal", "Working The List Every Day", "When The Agent Misses Something",
    "Updated Commitments And Re-Runs", "Exporting The List", "The Universal Team Hub Connection",
    "Deals, Closing Out And The Daily Email", "Good Habits", "Quick Answers",
]
LAST = {"lead": "For Team Leaders", "manager": "For Managers"}  # section 14
WHO = {
    "member": "This is the guide for TCs. Read sections 1–11 and keep the Quick Reference Card handy. Team Leaders "
              "and Managers have their own guides with one more section (your photo → Help).",
    "lead": "Read sections 1–11 and keep the Quick Reference Card handy. Section 14 is for you: approving what the "
            "agent learns, and the Team Hub's delete passwords (in the app).",
    "manager": "TCs read sections 1–11 and keep the Quick Reference Card handy. Section 14 is for Managers: the team, "
               "the settings, permissions and connections. Each person finds their own guide under your photo → Help.",
}
DESK = (0.14, 0.0, 0.86, 1.0)  # the page's content column on a desktop screenshot


def story(reader: str) -> list:
    """reader: member | lead | manager (GUIDES)."""
    s: list = [NextPageTemplate("inner"), PageBreak()]

    # ---- contents
    s += [Para("Contents", S["h1"]), Spacer(1, 6)]
    toc = [[Para(f'<font name="Baloo" color="#BD2239">{i}</font>', S["toc"]), Para(t, S["toc"])]
           for i, t in enumerate(SECTIONS + ([LAST[reader]] if reader in LAST else []), 1)]
    toc.append([Para('<font name="Baloo" color="#BD2239">★</font>', S["toc"]),
                Para("Quick Reference Card (last page)", S["toc"])])
    t = Table(toc, colWidths=[0.4 * inch, WIDTH - 0.4 * inch])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 3),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    s += [t, Spacer(1, 14),
          box(WHO[reader], "tip", "Who reads what"),
          box(f"The Title Agent is now the <b>{APP}</b>, at <b>title.totalchb.com</b>. It looks and works like "
              "the Universal Team Hub, you sign in with your company Google account, and its Closing Blockers show "
              "up in the hub as tasks (section 10). Old links from earlier emails still open the right deal. "
              "New in 2.1: the 8 AM email lists Closing Blockers only and goes out on time from Google Cloud; "
              "the Team Hub's date calendar; Team (Managers, from your photo) with roles and photos; "
              "Settings → Permissions for Team Leaders and Members; and picking who gets the email. "
              "New in 2.2: every export is also saved in the team's Google Drive folder, in a folder for its type, "
              "with the date and time in its name; and due dates take a time, as in the Team Hub. "
              "New in 2.3: <b>Help</b> under your photo, with the guide for your role. New in 2.4: Help works as in "
              "the Team Hub: the guide inside the app, the PDFs to open or download, and the Team Hub's delete "
              "passwords for Team Leaders and Managers. New in 2.5: the Team Hub's header, with its clock and "
              "<b>Active</b> (who's online). New in 2.6: the new name, the <b>Title Commitment &amp; Lien Agent</b>; "
              "<b>Add Lien Search Blocker</b>; moving an item to another section, which teaches the agent; deal "
              "cards show how many Closing Blockers are cleared; and the daily email goes to everyone on the team "
              "with Overdue and yesterday's Cleared. New in 2.7: the Training tab is gone (the agent learns from "
              "moved and missing items and your lessons), and the professional checklist takes new checks with "
              "the checklist password. New in 2.8: <b>Previous</b> / <b>Next</b> between deals, and cleared items move "
              "to the bottom of their section.", "good",
              "What's new in version 2")]
    s.append(PageBreak())

    # ---- 1
    s += section(1, f"What The {APP} Does",
                 f"Upload a title commitment, and the {APP} lists everything that has to happen before the deal "
                 "can close, the way a senior title examiner would. Each item shows exactly where it came from, so "
                 "you can check it in seconds.")
    cards = [
        ("Reads every page", "Including scanned pages. It reads Schedule A, every Schedule B-I requirement and every "
                             "B-II exception, plus the purchase contract if you add it."),
        ("Leaves nothing behind", "A separate check (code, not AI) counts every numbered item in the commitment. If "
                                  "anything is unaccounted for, the screen tells you in red."),
        ("Learns from your team", "When it misses something, you report it. Once an admin approves the lesson, the "
                                  "agent checks for it on every deal from then on."),
    ]
    cw = (WIDTH - 0.3 * inch) / 3
    row = []
    for title, text in cards:
        cell = Table([[Para(title, ParagraphStyle("ct", fontName="Baloo", fontSize=12.5, leading=15,
                                                  textColor=INDIGO))],
                      [Para(text, S["cell"])]], colWidths=[cw - 0.1 * inch])
        cell.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        row.append(cell)
    ct = Table([row], colWidths=[cw + 0.1 * inch] * 3)
    ct.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LAV), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LINEAFTER", (0, 0), (1, 0), 4, colors.white), ("ROUNDEDCORNERS", [8, 8, 8, 8]),
                            ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 9),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 9)]))
    s += [ct, Spacer(1, 10)]
    s += [P("What a review gives you", "h2")]
    s += bullets([
        "<b>A list sorted by urgency</b>: Closing Blockers first, then Before Closing, then Review / FYI.",
        "<b>For every item</b>: what to do, who actually has to provide it, a due date counted back from closing, the "
        "amount when there is one, and the exact wording and page in the commitment.",
        "<b>Warnings</b> when the commitment expires before your closing date, or when a numbered item could not be "
        "accounted for.",
        "<b>A live checklist</b> the whole team sees: statuses, due dates and notes change on everyone's screen at "
        "once. Export it to PDF, Word, Excel, CSV or Google Sheets / Docs.",
        "<b>The Closing Blockers in the Universal Team Hub</b>, kept in step both ways (section 10), and a summary "
        "email every weekday at 8:00 AM Eastern.",
    ])
    s += [box(f"The {APP} does not replace the title company or the attorney, and it can be wrong. It makes "
              "sure nothing is overlooked. A person still checks the list and signs off before closing.", "warn")]

    # ---- 2
    s += section(2, "Signing In", "Only company Google accounts (@totalchb.com) can open it. There is no "
                                  "separate password.")
    s += [steps([
        "Go to <b>title.totalchb.com</b> and bookmark it.",
        "Click <b>Sign In With Google</b> and pick your <b>@totalchb.com</b> account.",
        "You stay signed in on that browser. Links from the daily email and from the Team Hub open straight to "
        "the deal.",
        "On a shared computer, click your initials at the top right, then <b>Sign Out</b>.",
    ]), shot("01-signin", "The sign-in screen. Nothing else is visible until you sign in.", 0.78,
             crop=(0.14, 0.0, 0.86, 0.62))]
    s += [box("A personal Gmail or any other account is turned away with \"doesn't have access. Use your "
              "@totalchb.com account.\" Sign in again with your company account.", "tip")]

    # ---- 3
    s += section(3, "Finding Your Way Around", need=5.0)
    s += [shot("12-deals", "Deals, the home page: every open deal with its open Closing Blockers, days to closing and "
                           "how many of its Closing Blockers are cleared.", 1.0, crop=(0.0, 0.0, 1.0, 0.78))]
    s += [table(["Where", "What it's for"], [
        ["DEALS", "Home. Every reviewed deal, with search and Open / Closed / All. The numbers at the top count open "
                  "deals, open Closing Blockers and deals closing in the next 7 days. Each card's ring is the share "
                  "of its Closing Blockers cleared (100% when it has none), whatever else is still open."],
        ["ANALYZE", "Upload a new or updated commitment (section 4)."],
        ["KNOWLEDGE", "What the agent knows: the Feedback Inbox, the team's lessons and the professional checklist "
                      "(anyone with the checklist password can add to it)."],
        ["The clock", "Eastern time from the website's own clock, in the colour of the connection: green when "
                      "everything is saved, indigo while a change is on its way, red when it isn't saved or the "
                      "page is offline. Click it for the details (and <b>Retry Now</b> when that's safe)."],
        ["Active", "How many of the team have the app open right now. Click it for who, and whether on a phone or "
                   "a desktop (anyone seen in the last five minutes). On a phone: your photo → <b>Who's Online</b>."],
        ["Sun / moon", "Light or dark look. Your choice is remembered on that browser."],
        ["Your photo", "Your account and role, <b>Settings</b>, <b>Team</b> (Managers only), <b>Help</b> and "
                       "<b>Sign Out</b>. "
                       "Your initials show until a manager adds your photo."],
    ], [0.2, 0.8])]
    s += [shot("13-menu", "Click your photo (or initials) for Settings, Help and Sign Out.", 0.45,
               crop=(0.6, 0.0, 0.86, 0.32))]
    s += [P("Help", "h2"),
          P("Your photo → <b>Help</b> (or Settings → <b>Open Help</b>) opens this guide inside the app, the one for "
            "your role, as the Team Hub's Help does: the <b>TC Guide</b>, the <b>Team Leader Guide</b> (with approving "
            "lessons and the Team Hub's delete passwords) or the <b>Manager Guide</b>. The contents are on the left (a "
            "row along the top on a tablet or phone) and the guide with its pictures on the right. At the top, "
            "<b>Open</b> or <b>Download</b> the PDF: a Team Leader's or Manager's own copy ends with a page of their "
            "delete passwords. Team Leaders can also send the TC Guide, and Managers all three, without passwords."),
          shot("27-help", "Help: the guide PDFs at the top, the contents on the left, the guide on the right.", 1.0,
               crop=(0.0, 0.0, 1.0, 1.0), max_h=4.4)]
    s += [P("On a phone", "h2"),
          P("Same link, same sign-in. The tabs move to a second row, every item is a card you tap to open, and menus "
            "slide up from the bottom. Everything works on a phone, uploads and exports included; a computer is "
            "easier for long lists."),
          pair("21-phone-deals", "22-phone-deal", "On a phone: the Deals page and a deal's Closing Blockers.")]

    # ---- 4
    s += section(4, "Reviewing A New Commitment",
                 "When the title company sends a commitment, run it through the agent before you do anything else.")
    s += [steps([
        "Click <b>ANALYZE</b> (or <b>Analyze A Commitment</b> on the Deals page).",
        "Drop the commitment PDF on <b>Title Commitment (PDF)</b>, or click it to choose the file. Scanned PDFs are "
        "fine (PDF only, under 50 MB).",
        "Optional but recommended: add the <b>Purchase Contract</b>. The agent then checks the seller, buyer, price "
        "and dates against the commitment.",
        "Leave <b>Is This An Updated Commitment…</b> on <b>No, a new deal</b> (revised commitments: section 8).",
        "Click <b>Read Documents</b>. It takes about a minute; the step it's on shows as it goes.",
    ]), shot("02-analyze", "Step 1: upload the commitment (and the contract if you have it).", 1.0,
             crop=(0.14, 0.12, 0.86, 0.72))]
    s += [P("Confirm the deal", "h2"),
          P("The agent fills in the deal details from the documents. Check each one and fix anything that's off:")]
    s += [table(["Field", "What to check"], [
        ["Property Address / State", "Matches the contract."],
        ["Deal Type", "Wholesale (Assignment), Double Close, Novation / Listing, Fix &amp; Flip, Buy &amp; Hold, "
                      "Subject-To or Seller Financing. It changes which checks the agent runs, so get it right."],
        ["Closing Date", "Click it and pick the day on the calendar, then <b>Set Closing Date</b>. Every due date is "
                         "counted back from it. If you don't know it yet, add it later and re-run."],
        ["TC (Owns Every Item)", "Who owns this deal's list: everyone in TC on Team."],
        ["Title Company", "Usually filled in from the commitment."],
        ["Notes For The Agent", "Anything it can't see in the documents, e.g. \"seller is behind on payments\"."],
    ], [0.27, 0.73])]
    s += [shot("03-confirm", "Step 2: confirm what the agent read, then click Run Full Review.", 0.95,
               crop=(0.14, 0.08, 0.86, 0.86), max_h=5.0)]
    s += [steps([
        "Look at the box at the top. Green <b>Numbering check passed</b> means every numbered requirement and "
        "exception was picked up. Red lists the item numbers to check by hand.",
        "Click <b>Run Full Review</b>. It takes 1–3 minutes: the agent writes the list, then a second, independent "
        "pass looks only for anything missing. You land on the deal when it's done.",
    ])]
    s += [box("You can keep working in another tab while it runs. If you refresh by mistake, the confirm screen "
              "comes back in the same tab. <b>Start Over</b> throws the upload away: nothing is saved as a deal "
              "until you click Run Full Review.", "tip")]

    # ---- 5
    s += section(5, "Reading A Deal",
                 "The deal page is where you'll spend your time. Read it top to bottom the first time.")
    s += [shot("04-deal-top", "The top of a deal: the summary, the actions and the start of the list.", 1.0,
               crop=(0.0, 0.12, 1.0, 1.0))]
    s += [table(["At the top", "Meaning"], [
        ["Deal type and Closing chip", "The chip counts the days to closing; it turns orange inside 7 days and red "
                                       "once the date has passed."],
        ["Previous / Next", "Move to the deal before or after this one in the Deals list as you left it (same tab "
                            "and search); \"2 of 9\" shows where you are."],
        ["Open Blockers", "Closing Blockers not yet Cleared or Waived. Red until there are none."],
        ["Items Cleared", "Done (Cleared or Waived) out of everything on the list. The bar below fills up as you go."],
        ["Coverage", "100% means every numbered item in Schedule B-I and B-II was accounted for. Anything less comes "
                     "with a red <b>Check by hand</b> box naming the item numbers: read those yourself."],
    ], [0.27, 0.73])]
    s += [box("If you see <b>The commitment expires before closing</b>, ask the title company for an updated "
              "commitment right away. Some commitments expire 30 days after their date, not 180.", "bad")]
    s += [P("The three priorities", "h2")]
    s += [table(["Priority", "What it means", "Typical examples"], [
        ['<font color="#BD2239">Closing Blocker</font>',
         "Needs money paid to, or a document from, someone outside the closing table, or a court / government "
         "action. The deal can't close until it's done. These also go to the Team Hub.",
         "Mortgage payoffs and releases, lis pendens and pending foreclosures, judgments (even a prior owner's), "
         "tax lien certificates, taxes sold or certified as a lien, city and state tax liens, workers' comp liens, "
         "code and maintenance liens, delinquent utilities, wind/lease/option memoranda to terminate, errors in the "
         "commitment."],
        ['<font color="#B45309">Before Closing</font>',
         "Needed by closing day, but handled in the normal course.",
         "The deed, LLC documents, FinCEN details, HOA estoppel, affidavits, transfer forms, bring-down of an old "
         "commitment, taxes due or past due shown in Schedule B-II (paid at closing), a certified copy of a quiet "
         "title judgment entry."],
        ['<font color="#4D458A">Review / FYI</font>',
         "Standard exceptions that stay on the policy, and notes. Glance at them.",
         "Utility easements, plat restrictions, mineral rights, road rights of way, taxes not yet due."],
    ], [0.18, 0.37, 0.45])]
    s += [P("An item, opened", "h2"),
          P("Each item is a card: the headline, then exactly what to order, pay, sign or record. Click it to open the "
            "details."),
          shot("05-item-open", "An open item: why it matters, who provides it, the amount, and the exact wording "
                               "from the commitment.", 0.95)]
    s += [table(["Part", "Meaning"], [
        ["Provided by", "Who actually holds or provides it (seller, lender, county, court…)."],
        ["Owner", "Always the deal's TC, who chases it."],
        ["Source", "<b>B-I 4 · p.2</b> means Schedule B-I item 4 on page 2. <b>✓</b> the quoted wording was found "
                   "word for word on that page. <b>✗</b> it wasn't: open the commitment and check. No mark: a "
                   "scanned page or a checklist item, which can't be checked."],
        ["The quote", "The commitment's own words, so you rarely need to open the PDF."],
        ["New", "Added by an updated commitment (section 8)."],
    ], [0.2, 0.8])]

    # ---- 6
    s += section(6, "Working The List Every Day",
                 "The list is the team's live checklist. Keep it current and everyone (the Team Hub and the daily "
                 "email too) stays in step.")
    s += [steps([
        "<b>Tick the box</b> on the left when an item is done: it becomes <b>Cleared</b>, fades and moves to the "
        "bottom of its section, so what's still open stays on top. Tick it again to reopen it.",
        "Click the <b>status</b> (OPEN, ORDERED…) to pick another one.",
        "Click the <b>date</b> (or <b>Due</b>): the Team Hub's calendar opens. Pick the day, set the time with the "
        "<b>−</b> / <b>+</b> buttons (hour, then minutes in steps of 5; Eastern time, 5:00 PM unless you change it), "
        "then <b>Set Due Date</b>. <b>Remove</b> clears both. A blocker's new date and time go to the Team Hub too.",
        "Open the item, type in <b>Notes</b> (e.g. \"Payoff requested from servicer 10/26\") and click "
        "<b>Save Notes</b>.",
        "In the wrong section? Click the <b>arrows</b> button on the item and pick <b>Closing Blocker</b>, "
        "<b>Before Closing</b> or <b>Review / FYI</b>. It moves at once (a Closing Blocker also goes to the Team "
        "Hub) and shows <b>Moved</b>; re-runs keep it where you put it. The agent learns from it (section 7).",
        "The lien search found something? Click <b>Add Lien Search Blocker</b> (next to Report Missing Item), say "
        "what it found and what has to happen, and click <b>Add Blocker</b>. It's added to the Closing Blockers "
        "with a red <b>Lien Search Blocker</b> label and goes to the Team Hub. It's an outside task, so it doesn't "
        "change what the agent learns.",
    ]), shot("28-move", "The arrows button: move an item to another section.", 1.0,
             crop=(0.008, 0.302, 0.992, 0.654)),
        shot("29-lien", "Add A Lien Search Blocker.", 0.55, crop=(0.27, 0.167, 0.73, 0.833), max_h=4.0),
        shot("30-blockers", "A moved item and a Lien Search Blocker in the Closing Blockers.", 1.0,
             crop=(0.008, 0.441, 0.992, 0.661))]
    s += [shot("07-status-menu", "Changing a status. Every change saves at once and shows on everyone's screen.", 1.0,
             crop=(0.14, 0.22, 0.86, 0.66)),
          shot("24-due-picker", "The due date calendar and time, the same as the Team Hub's.", 0.45,
               crop=(0.49, 0.254, 0.777, 0.817))]
    s += [table(["Status", "Use it when"], [
        ["Open", "Nothing has been done yet."],
        ["Ordered", "You've requested it (payoff letter ordered, estoppel requested, affidavit sent for signature)."],
        ["Received", "You have it, but title hasn't confirmed it's satisfied yet."],
        ["Cleared", "Done. Title confirmed, or it's recorded or paid."],
        ["Waived", "Not needed after all (e.g. the buyer accepts it on the policy). Add a note saying why."],
    ], [0.18, 0.82])]
    s += [P("How due dates are set", "h2")]
    s += [table(["Kind of item", "Due before closing"], [
        ["Payoff letters and lien payoffs", "10 days"],
        ["Court, estate and curative work (terminations, corrections)", "14 days"],
        ["Documents (affidavits, entity docs, forms)", "5 days"],
        ["Bring-down of the commitment", "5 days"],
        ["Paid or signed at the closing table", "Closing day"],
    ], [0.7, 0.3])]
    s += [P("Weekends move back to the Friday before. A date shown in red is overdue. Admins can change these "
            "numbers in Settings.")]
    s += [box("Use the filters above the list: <b>Closing Blockers</b>, <b>Before Closing</b> or <b>Review / FYI</b> "
              "shows one group; <b>Open Only</b> hides what's done; <b>Expand All</b> opens every card. A good daily "
              "routine: open each deal, pick Open Only, work anything due in the next 3 days, update statuses.",
              "tip")]

    # ---- 7
    s += section(7, "When The Agent Misses Something",
                 "This is how the agent gets better: every miss you report and every item you move to another "
                 "section becomes a lesson, once an admin approves it. There's no separate training to run.")
    s += [steps([
        "On the deal, click <b>Report Missing Item</b>. (Don't see it? A manager can allow it: Settings → "
        "Permissions.)",
        "Fill in <b>What's Missing</b>, <b>Where In The Document</b> (e.g. B-II #9, page 4) and <b>Why It Would "
        "Stop Or Delay The Closing</b>.",
        "Pick the <b>Priority</b> and <b>Who Has To Provide It</b>. Leave <b>Add it to this deal's list now</b> "
        "ticked so it goes straight onto your list (a Closing Blocker also goes to the Team Hub).",
        "Click <b>Send Feedback</b>. It lands in the Feedback Inbox on the Knowledge tab, where the agent drafts the "
        "lesson as a general rule. Once an admin approves it, the agent checks for it on every deal.",
    ]), shot("08-missing", "Report A Missing Item.", 0.62, crop=(0.305, 0.085, 0.705, 0.965), max_h=4.6)]
    s += [P("An item in the wrong section?", "h2"),
          P("Move it (the <b>arrows</b> button, section 6). Moving an item the agent placed sends one card to the "
            "Feedback Inbox (<b>Moved Section</b>): the agent drafts the general rule that would have put items like "
            "it in the right section, and once an admin approves it, the agent sorts them that way on every deal. "
            "Moving it back where the agent had it withdraws the card. Items your team added (Report Missing Item, "
            "Lien Search Blockers) just move."),
          P("How the agent learns", "h2"),
          table(["You…", "The agent…"], [
              ["Move an item to another section", "Drafts a lesson for the Feedback Inbox; it applies once approved."],
              ["Report a missing item", "Drafts a lesson for the Feedback Inbox; it applies once approved."],
              ["Add a lesson by hand (Knowledge → Add Lesson)", "Follows it from the next review."],
              ["Add a check to the professional checklist (password)", "Runs it on every file from the next review."],
              ["Add a Lien Search Blocker", "Nothing to learn: it's an outside task."],
          ], [0.45, 0.55]),
          P("Each approved lesson shows on the Knowledge tab with <b>Learned from</b>: who moved or reported what, on "
            "which deal. Only the general rule goes to the agent."),
          shot("33-learned", "An approved lesson and where it was learned.", 1.0, crop=(0.008, 0.432, 0.992, 0.569)),
          P("Something on the list is wrong or not needed?", "h2"),
          P("Open the item and click <b>Feedback</b> at the bottom right of the card: <b>Not Needed On This Deal</b> "
            "or <b>Wrong Information</b>. It goes to the Feedback Inbox. Then set the item to <b>Waived</b> with a "
            "note.")]
    s += [P("Adding to the professional checklist", "h2"),
          P("The checklist is what the agent looks for on every file, whatever the commitment says (Knowledge → "
            "<b>The Professional Checklist</b>). To add to it, click <b>Add A Check</b>, pick the group, name the "
            "check, say what to look for (a general rule, nothing from one deal), pick deal types if it only applies "
            "to some (none picked: every deal), type the <b>checklist password</b> and click <b>Add Check</b>. The "
            "agent runs it from the next review. Checks the team added show <b>Team</b> with who added them, and can "
            "be removed with the same password; the built-in ones stay. Ask a manager for the password."),
          shot("34-add-check", "Add A Check, with the checklist password.", 0.55, crop=(0.27, 0.054, 0.73, 0.946),
               max_h=4.4),
          shot("35-team-check", "A check the team added, in its group.", 1.0, crop=(0.008, 0.313, 0.992, 0.56))]


    # ---- 8
    s += section(8, "Updated Commitments And Re-Runs")
    s += [P("When the title company sends a revised commitment", "h2")]
    s += [steps([
        "On the deal, click <b>Updated Commitment</b>. Analyze opens with the deal already picked.",
        "Upload the new PDF, click <b>Read Documents</b>, check the details, then <b>Run Full Review</b>.",
        "Your statuses and notes carry over. New items are marked <b>New</b>; items the title company took off move "
        "to <b>Removed By The Title Company</b>, crossed out.",
    ])]
    s += [P("Re-run", "h2"),
          P("<b>Re-run</b> reads the latest commitment again with the latest team lessons, for example after an "
            "admin approves new lessons or you added a closing date. Statuses and notes are kept. It takes 1–3 "
            "minutes."),
          shot("10-rerun", "Re-run The Review.", 0.62, crop=(0.285, 0.37, 0.73, 0.625))]

    # ---- 9
    s += section(9, "Exporting The List",
                 "Send the checklist to the title company, the seller or the buyer, or keep a copy with the file.")
    s += [steps([
        "On the deal, click <b>Export List</b>.",
        "At the top, pick <b>Everything</b>, <b>No Review / FYI</b> or <b>Closing Blockers Only</b>. The number shows "
        "how many items each one has. A partial export says what was left out, and a blockers-only file is titled "
        "<b>Closing Blockers</b>.",
        "Click <b>PDF</b>, <b>Word</b>, <b>Excel</b> or <b>CSV</b>: the file downloads to your computer with the "
        "property address and the date and time in its name. A copy is also saved in the team's Google Drive "
        "folder, in the folder for its type; the message at the bottom says where it went.",
        "Or click <b>Google Sheets</b> or <b>Google Docs</b>: the file is created only in the team's Google Drive "
        "folder (in <b>Google Sheets</b> or <b>Google Docs</b>) and opens in a new tab. Nothing downloads.",
    ]), shot("09-export", "Export List, set to Closing Blockers Only.", 0.7, crop=(0.27, 0.222, 0.73, 0.778))]
    s += [table(["In the team's Drive folder", "What goes there"], [
        ["PDF · Word · Excel · CSV", "A copy of every download of that type."],
        ["Google Sheets · Google Docs", "Every Google export (they go only here)."],
    ], [0.35, 0.65]),
          P("Each folder is made the first time it's needed. Every file is named with the address, Title Checklist "
            "or Closing Blockers, and the date and time (Eastern), e.g. <i>1427 Maple Ave, Columbus, OH · Closing "
            "Blockers · 2026-10-30 02:05 PM ET.pdf</i>, so earlier exports are kept, never replaced. Everyone with "
            "access to the folder can see them. If the copy can't be saved, the download still works and the "
            "message says why.")]
    s += [box("Exports contain names, addresses and loan numbers. Send them only to people on the deal.", "warn")]

    # ---- 10
    s += section(10, "The Universal Team Hub Connection",
                 f"Every deal's Closing Blockers also live in the Universal Team Hub (hub.totalchb.com), so they sit "
                 f"with the rest of the team's work. You don't do anything to send them: the {APP} does it "
                 "for you, and keeps both sides in step.", need=4.5)
    s += [flow()]
    s += [P("What shows up in the hub", "h2")]
    s += bullets([
        "<b>One task per deal</b>, named <b>Title - </b><i>the property address</i>, in Monz's list and marked as "
        f"added by the {APP}.",
        "<b>One subtask per Closing Blocker</b>: the item's headline, a note with the action and where it comes from "
        "in the commitment (e.g. B-I 4), and the item's due date. The task links back to the deal here.",
        "<b>Only Closing Blockers.</b> Before Closing and Review / FYI items stay here. Exports, PDFs, amounts and "
        "notes are never sent.",
    ])
    s += [P("How it stays in step", "h2")]
    s += [table(["When…", "…this happens"], [
        ["A review or re-run finishes", "The deal's Closing Blockers go to the hub. The first time, the task is "
                                        "created."],
        ["You clear a blocker here (tick or status)", "It's ticked done in the hub."],
        ["Someone ticks a blocker done in the hub", "It turns <b>Cleared</b> here. Unticking it there makes it "
                                                    "<b>Open</b> here again."],
        ["You change a blocker's due date or time", "The subtask's date and time follow (a date without a time is "
                                                    "9:00 AM there)."],
        ["You Report a Missing Closing Blocker (added to the list) or add a Lien Search Blocker",
         "A new subtask appears (a Lien Search Blocker's note says so)."],
        ["You move an item into Closing Blockers", "A new subtask appears."],
        ["You move a Closing Blocker to another section", "It stays in the hub with a note that it left the list."],
        ["An updated commitment removes a blocker", "It's no longer sent to the hub."],
        ["Anything was missed (the hub was busy, a connection dropped)", "It's sent again with the next change, "
                                                                          "and a catch-up runs every weekday "
                                                                          "morning for every open deal."],
    ], [0.42, 0.58])]
    s += [P("Changes normally show on the other side within moments. Only "
            "the tick travels back from the hub: change titles, dates and notes here, where the list is worked.")]
    s += [P("Checking it's working", "h2"),
          P("At the bottom of every deal, under <b>Documents And Review History</b>, a <b>Team Hub</b> line shows when "
            "the Closing Blockers were last sent. If it says <b>Not reached yet</b>, nothing is lost: it's sent again "
            "with the next change and every weekday morning. Admins also see a <b>Team Hub</b> tile in "
            "Settings → Connections."),
          shot("11-records", "The bottom of a deal: the documents, the Team Hub line and Mark Deal Closed.", 1.0,
               crop=(0.14, 0.64, 0.86, 0.86))]
    s += [box("Closing a deal here (Mark Deal Closed) stops sending it to the hub. Clear or waive its blockers "
              "first if you want the hub task to show as done.", "tip")]

    # ---- 11
    s += section(11, "Deals, Closing Out And The Daily Email")
    s += [P("The Deals page", "h2"),
          P("Every reviewed deal, newest first. Each card shows the deal type, closing date, TC and title company, "
            "the open Closing Blockers (or <b>No blockers</b>), the days to closing and how many of its Closing "
            "Blockers are cleared (the ring; 100% when there are none), whatever else is still open. "
            "Search by address, TC, title company or commitment number, and switch between <b>Open</b>, "
            "<b>Closed</b> and <b>All</b>. Click a card to open the deal.")]
    s += [P("Closing out a deal", "h2"),
          P("After it closes, scroll to the bottom of the deal and click <b>Mark Deal Closed</b>. It leaves the open "
            "list, the daily email and the Team Hub catch-up. <b>Reopen Deal</b> brings it back. The original PDFs "
            "stay under <b>Documents And Review History</b>; click one to open it.")]
    s += [P("The daily email", "h2"),
          P(f"Every weekday at 8:00 AM Eastern, everyone on the team gets one email from the <b>{APP}</b> "
            "(title-agent@totalchb.com), titled like <b>Title Commitment &amp; Lien Agent: 21 Closing Blockers, "
            "3 Overdue, 2 Cleared (Nov 18)</b>. It has every open deal's open <b>Closing Blockers</b>, and nothing "
            "else: the totals at the top (open deals, open blockers, overdue, and the Closing Blockers cleared the "
            "day before; on Mondays, Friday through Sunday), then one card per deal with each blocker's headline and "
            "due date (and time, when one is set), then the blockers cleared the day before. "
            "Tap an address to open the deal. Deals without open "
            "blockers are listed at the end. It's built at 8:00 from the list as it stands, so clear what's done "
            "before then. With no open deals it still arrives and says so. The team follows the Universal Team "
            "Hub, so someone added there gets it from the next morning.")]

    # ---- 12
    s += section(12, "Good Habits")
    s += bullets([
        "<b>Run every commitment through the agent</b> the day it arrives, and every revised commitment too.",
        "<b>Always add the closing date.</b> Without it, there are no due dates and no countdown.",
        "<b>Check Coverage.</b> Anything short of 100% or a red box means: read those items yourself.",
        "<b>Check every ✗</b> next to a source against the commitment.",
        "<b>Keep statuses current.</b> The Team Hub, the daily email and the whole team rely on them.",
        "<b>Report every miss.</b> One report can save every future deal.",
        "<b>Keep deal data inside the company.</b> Don't forward exports outside the people on the deal.",
        "<b>A person signs off</b> on the list before closing. The agent helps; it doesn't decide.",
    ])

    # ---- 13
    s += section(13, "Quick Answers")
    s += [table(["Question", "Answer"], [
        ["It says my account doesn't have access.", "Sign in with your @totalchb.com Google account, not a personal "
                                                    "one."],
        ["Does it work on my phone?", "Yes, in the phone's browser with the same link and sign-in."],
        ["\"The AI service is busy\" or another error.", "Wait a minute and click the button again. Nothing is lost."],
        ["\"Couldn't reach the Title Commitment &amp; Lien Agent.\"",
         "Your internet connection dropped. Try again once it's "
                                                           "back."],
        ["The numbering check is red.", "Read the listed item numbers in the commitment yourself and add anything "
                                        "missing with Report Missing Item."],
        ["An item is wrong.", "Open it → Feedback → Wrong Information, then set it to Waived with a note."],
        ["I picked the wrong deal type or date.", "Deal → Updated Commitment, upload the same PDF and fix the details "
                                                  "on the confirm screen."],
        ["Can I upload a scanned PDF?", "Yes. Quotes from scanned pages have no ✓, because there's no text to check "
                                        "them against."],
        ["A blocker isn't in the Team Hub yet.", "Look at the Team Hub line at the bottom of the deal. If it says Not "
                                                 "reached yet, it catches up the next weekday morning; if it still "
                                                 "does after that, tell an admin."],
        ["I ticked a subtask in the hub. Will it clear here?", "Yes, the blocker turns Cleared here, usually within "
                                                               "moments."],
        ["Where are the original PDFs?", "Bottom of the deal → Documents And Review History."],
        ["The daily email didn't arrive.", "Check spam once and mark it Not Spam. Then an admin checks Settings → "
                                           "Connections → Daily Email, which shows what happened."],
        ["Google Sheets / Docs shows an error.", "The message says what's wrong. Use Excel or Word for now and tell an "
                                                 "admin (Settings → Test Google Folder)."],
        ["It says Downloaded, but not saved in the Drive folder.", "You have the file; only the Drive copy is "
                                                                   "missing. Tell an admin (Settings → Test Google "
                                                                   "Folder)."],
        ["I can't see Report Missing Item, or can't approve lessons.", "Your role doesn't allow it yet. A manager "
                                                                         "can turn it on: Settings → Permissions."],
        ["How do I change someone's role or photo?", "In the Universal Team Hub (Managers): your photo → Team "
                                                     "Members. The Title Commitment &amp; Lien Agent follows within 10 "
                                                     "minutes."],
        ["Who sees my changes?", "Everyone on the team, immediately. Your email is recorded on each change."],
        ["Where do I find this guide again?", "Your photo, top right → Help."],
    ], [0.38, 0.62])]

    # ---- 14: for the people who approve lessons (Team Leaders) and the Managers
    if reader == "member":
        return s
    if reader == "manager":
        s += section(14, "For Managers",
                     "Managers set up the team and the settings, and approve what the agent learns. Settings → "
                     "Permissions lets Team Leaders (and Members, if you choose) approve lessons and add missing "
                     "items too.")
    else:
        s += section(14, "For Team Leaders",
                     "Team Leaders approve what the agent learns, as the Managers do, while Settings → Permissions "
                     "allows it, and use the Team Hub's delete passwords. A manager sets up the team and the "
                     "settings.")
    s += [P("Approving lessons (Knowledge tab)", "h2"),
          shot("16-knowledge", "Knowledge: the active lessons, what the team taught it, the checklist, and the "
                               "Feedback Inbox with a moved item and the lesson the agent drafted.", 1.0,
               crop=(0.0, 0.12, 1.0, 1.0), max_h=4.4)]
    s += [steps([
        "Open <b>KNOWLEDGE</b>. <b>Feedback Waiting</b> shows how many items need approving. Managers can always "
        "approve; Team Leaders and Members can if Settings → Permissions allows it.",
        "Read each card in the <b>Feedback Inbox</b> (Moved Section, Missing Item, Not Needed or Wrong Info). For "
        "a moved or missing item, the agent drafts the lesson within moments; it's in the text box.",
        "Edit it into a <b>general rule</b> the agent can apply to every commitment. Good: \"When a city lists unpaid "
        "water or sewer charges, order a final read and list the payoff as a Closing Blocker.\" Bad: names, "
        "addresses, amounts or case numbers from one deal.",
        "Click <b>Approve Lesson</b> (it applies from the next review) or <b>Reject</b>. Approved lessons show "
        "<b>Learned from</b>: who moved or reported what, on which deal.",
    ])]
    s += [P("Under <b>Lessons</b>, every lesson has an on/off switch: turn one off if it causes wrong items. Add your "
            "own in the box below the list with <b>Add Lesson</b>. The first lessons came from the 8 worked "
            "commitments the team provided. Further down: <b>The Professional Checklist</b> (34 built-in checks the "
            "agent runs on every deal, plus any the team added with the checklist password: section 7)."),
          shot("17-lessons", "Lessons: each one can be turned off and on.", 1.0, crop=(0.14, 0.56, 0.86, 1.0))]
    # the Team Hub's delete passwords: only in the app (Help reads them from the hub), never printed
    hub_pw = ("Deleting a task or subtask in the Universal Team Hub that isn't yours asks for its department's "
              "password.")
    s += [Para("Team Hub delete passwords", S["h2"]),
          Para(f"{hub_pw} The ones your role may use are in the app (your photo → Help, section 14), and your own "
               "copy of this PDF from Help ends with a page of them. This shared copy has none.", S["p"])]
    emit(f"<h3>Team Hub delete passwords</h3><p>{hub_pw} "
         + ("Managers see every department's, and the people who have their own." if reader == "manager"
            else "Team Leaders see their departments'.")
         + " They come straight from the Team Hub each time you open this guide, and are never printed.</p>"
         "<div data-hub-pw></div>")
    if reader != "manager":
        return s
    s += [CondPageBreak(4.5 * inch), P("Team (Managers only)", "h2"),
          P("The team comes from the Universal Team Hub: everyone on the hub's Team Members, laid out as the hub "
            "shows it, with their roles and photos. Managers are the admins; everyone in TC is in the TC list when "
            "you confirm a deal. Open it from your photo, top right → <b>Team</b>, to see who's on it."),
          shot("25-menu", "Your photo opens Settings, Team (Managers only), Help and Sign Out.", 0.5,
               crop=(0.6, 0.0, 0.86, 0.37))]
    s += [steps([
        "To add someone, change a role or department, or change a photo, do it in the <b>Universal Team Hub</b>: "
        "your photo → <b>Team Members</b>.",
        "As soon as it's saved there, the hub tells this app and the team here follows: new people appear, roles "
        "change, and anyone removed from the hub leaves this team. Nothing refreshes on a timer.",
        "Anyone else with a @totalchb.com account can still sign in, as a Member.",
    ])]
    s += [P("Someone's name changed, or they handed their deals over? Each deal keeps its TC's name, so at the bottom "
            "of Team, <b>Move Deals To Another TC</b>: pick the old name (names no longer on the team are listed "
            "first, with how many deals), pick who takes them, click <b>Move</b> and confirm. Every deal, open or "
            "closed, then shows the new TC on the deal, on Deals and in the daily email. Their sign-in, the team "
            "list and the daily email follow the Universal Team Hub on their own.")]
    s += [box("<b>Login As User</b> (the owner only): on Team Members, the owner can see the app exactly as "
              "someone sees it. Click <b>Login As User</b> on that person and confirm. An orange bar across the top "
              "shows whose view it is; <b>Back To</b> returns to your own account. Anything changed meanwhile is "
              "recorded as theirs, via you, and each use is logged. It works for anyone who has signed in before.",
              "tip", "Login As User")]
    s += [CondPageBreak(3.6 * inch), P("Settings", "h2"),
          P("Click your photo → <b>Settings</b>. Change what you need, then click <b>Save Settings</b>."),
          shot("26-permissions", "Permissions, and the daily email: everyone on the team (made-up names).", 1.0,
               crop=(0.008, 0.141, 0.992, 0.457), max_h=4.6)]
    s += [table(["Setting", "What to put"], [
        ["Permissions", "Switches for what <b>Team Leaders</b> and <b>Members</b> may do: <b>Approve Lessons</b> "
                        "(the Feedback Inbox and lessons) and <b>Add Missing Items</b> (Report Missing Item). Managers "
                        "can always do both."],
        ["Daily Email: Send To", "Everyone on the team gets the morning summary (the team follows the Universal "
                                 "Team Hub). Someone not on the team: type their email and click <b>Add</b>."],
        ["Daily Email: Send From", "title-agent@totalchb.com (leave as is)."],
        ["Send Me A Test Email", "Today's email as it stands now (with the day before's clears), to you only."],
        ["Due Dates", "Days before closing for each kind of item (payoffs 10, curative 14, documents 5, bring-down 5, "
                      "closing 0)."],
        ["Google Drive Folder", "The link of the shared folder where every export is saved (a folder per type "
                                "inside it). After changing it, Save, then click <b>Test Google Folder</b>. The "
                                "setup steps are under it. If the test says the script is the old version, open the "
                                "script at script.google.com, paste the new one from <b>Copy The Script</b> over "
                                "it, Save, then Deploy → Manage deployments → edit → Version: New version → "
                                "Deploy. The link and key stay the same."],
    ], [0.27, 0.73])]
    s += [P("Connections", "h2"),
          P("The tiles at the bottom of Settings show whether everything the app depends on is working. They're set "
            "in the engine's secrets (GitHub), never on this page."),
          shot("19-connections", "The Connections tiles.", 1.0, crop=(0.14, 0.56, 0.86, 0.9))]
    s += [table(["Tile", "What it tells you"], [
        ["AI (Anthropic)", "<b>Connected</b>: reviews can run."],
        ["Database", "<b>Firestore</b>: the deals live in the company's own Firebase project."],
        ["Google", "<b>Set Up</b>: exports are saved in the Drive folder (by the export script)."],
        ["Team Hub", "<b>Connected</b>: Closing Blockers go to hub.totalchb.com and ticks come back."],
        ["Daily Email", "<b>Sending</b>: it went out (with the time and how many people). <b>Skipped</b> or "
                        "<b>Failed</b>: the reason is shown; a failed email is tried again within minutes, and again "
                        "later that morning."],
    ], [0.22, 0.78])]
    s += [box("Access is the company Google account: when someone leaves and their @totalchb.com account is "
              "closed, they can no longer sign in. Remove them on Team too.", "warn")]
    return s


MARKS = (  # the Quick Reference Card's last row
    ("Source marks", "<b>✓</b> quote found on the page · <b>✗</b> check it yourself · no mark: scanned page or "
                     "checklist item"),
    ("Due dates", "Payoffs 10 days before closing · court / curative 14 · documents 5 · bring-down 5 · paid at "
                  "the table: closing day · weekends move to Friday"),
    ("Team Hub", "Closing Blockers only · one task per deal (Title - address) · ticks travel both ways · "
                 "catch-up every weekday morning"),
)


def reference_card() -> list:
    """The last page, for everyone."""
    s = [PageBreak(), P("Quick Reference Card", "h1"), P("Print this page and keep it at your desk.", "lead")]
    ref = [
        ("New commitment", "ANALYZE → drop the PDF (+ contract) → Read Documents → confirm deal type and closing "
                           "date → Run Full Review."),
        ("Revised commitment", "Deal → Updated Commitment → upload → Read Documents → Run Full Review."),
        ("Every morning", "Read the daily email → open each deal → Open Only → work what's due → update statuses "
                          "and notes."),
        ("Item done", "Tick its box (Cleared). In the Team Hub it's ticked done too."),
        ("Something's missing", "Deal → Report Missing Item → fill it in → Send Feedback."),
        ("Something's wrong", "Open the item → Feedback → Wrong Information / Not Needed → set it to Waived."),
        ("Send the list", "Deal → Export List → Everything / No Review / FYI / Closing Blockers Only → PDF, Word, "
                          "Excel, CSV, Google Sheets or Docs. A copy is kept in the team's Drive folder."),
        ("Set a due date", "Click the date on the item → pick the day → − / + for the time → Set Due Date."),
        ("Deal closed", "Bottom of the deal → Mark Deal Closed."),
    ]
    s.append(table(["I want to…", "Do this"], [[a, b] for a, b in ref], [0.25, 0.75]))
    pri = Table([[Para('<font name="Nunito-Bold" color="#BD2239">Closing Blocker</font><br/>Stops the closing. '
                       'Payoffs, liens, judgments, court items. Also in the Team Hub.', S["cell"]),
                  Para('<font name="Nunito-Bold" color="#B45309">Before Closing</font><br/>Needed by closing '
                       'day. Deed, entity docs, estoppel, forms.', S["cell"]),
                  Para('<font name="Nunito-Bold" color="#4D458A">Review / FYI</font><br/>Stays on the policy. '
                       'Easements, restrictions, notes.', S["cell"])]],
                colWidths=[WIDTH / 3] * 3)
    pri.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), BAD_BG), ("BACKGROUND", (1, 0), (1, 0), ORANGE_BG),
                             ("BACKGROUND", (2, 0), (2, 0), ACCENT_SOFT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LINEAFTER", (0, 0), (1, 0), 4, colors.white), ("TOPPADDING", (0, 0), (-1, -1), 8),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 9),
                             ("ROUNDEDCORNERS", [8, 8, 8, 8])]))
    s += [P("Priorities", "h2"), pri, Spacer(1, 8)]
    emit('<div class="g-cards"><div style="background:#FBF0F2"><b style="color:#BD2239">Closing Blocker</b>Stops the '
         'closing. Payoffs, liens, judgments, court items. Also in the Team Hub.</div><div style="background:#FFF1E0">'
         '<b style="color:#B45309">Before Closing</b>Needed by closing day. Deed, entity docs, estoppel, forms.</div>'
         '<div style="background:#EAE9F4"><b style="color:#4D458A">Review / FYI</b>Stays on the policy. Easements, '
         'restrictions, notes.</div></div>')
    s.append(P("Statuses", "h2"))
    st = Table([[Para(f'<font name="Nunito-Bold">{a}</font><br/>{b}', S["cell"]) for a, b in
                 (("Open", "Not started"), ("Ordered", "Requested"), ("Received", "In hand"),
                  ("Cleared", "Done"), ("Waived", "Not needed + note"))]], colWidths=[WIDTH / 5] * 5)
    st.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LAV), ("LINEAFTER", (0, 0), (3, 0), 3, colors.white),
                            ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                            ("ROUNDEDCORNERS", [8, 8, 8, 8])]))
    marks = Table([[Para(f'<font name="Nunito-Bold">{a}</font><br/>{b}', S["cell"]) for a, b in MARKS]],
                  colWidths=[WIDTH / 3] * 3)
    marks.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LAV), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LINEAFTER", (0, 0), (1, 0), 4, colors.white), ("TOPPADDING", (0, 0), (-1, -1), 8),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 9),
                               ("ROUNDEDCORNERS", [8, 8, 8, 8])]))
    s += [st, Spacer(1, 10), marks]
    emit('<div class="g-cards">' + "".join(f"<div><b>{a}</b>{b}</div>" for a, b in (
        ("Open", "Not started"), ("Ordered", "Requested"), ("Received", "In hand"), ("Cleared", "Done"),
        ("Waived", "Not needed + note"))) + "</div>")
    emit('<div class="g-cards">' + "".join(f"<div><b>{a}</b>{web(b)}</div>" for a, b in MARKS) + "</div>")
    return s


def build() -> list[Path]:
    """The three PDFs, and guides.json with the same guides as HTML for the page's Help."""
    global WEB
    OUT.mkdir(parents=True, exist_ok=True)
    out, guides = [], {}
    for reader, guide in GUIDES.items():
        path = OUT / guide[2]
        doc = BaseDocTemplate(str(path), pagesize=letter, title=f"{APP} {guide[0]}",
                              author="Total Cash Home Buyers", subject=f"How to use the {APP}")
        doc.guide = guide
        cover_frame = Frame(MARGIN, MARGIN, WIDTH, PAGE_H - 2 * MARGIN, id="cover")
        body = Frame(MARGIN, 0.8 * inch, WIDTH, PAGE_H - 1.75 * inch, id="body")
        doc.addPageTemplates([PageTemplate("cover", [cover_frame], onPage=cover),
                              PageTemplate("inner", [body], onPage=inner)])
        WEB, NAV[:] = [], []
        flowables = [*story(reader), *reference_card()]
        guides[reader] = {"title": guide[0], "for": guide[1].removeprefix("For: "), "pdf": f"/guides/{guide[2]}",
                          "sections": list(NAV), "html": "\n".join(WEB)}
        WEB = None
        doc.build([Spacer(1, 1), *flowables])
        out.append(path)
    (OUT / "guides.json").write_text(json.dumps(guides, ensure_ascii=False), encoding="utf-8")
    for old in WEB_IMG.glob("*.jpg"):  # pictures the guides no longer use
        if old.name not in WEB_USED:
            old.unlink()
    return [*out, OUT / "guides.json"]


if __name__ == "__main__":
    print(*build(), sep="\n")

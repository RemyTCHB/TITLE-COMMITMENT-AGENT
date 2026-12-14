"""The daily summary: everyone on the team gets one email each weekday morning covering all open deals: the open
Closing Blockers, how many are overdue, and the Closing Blockers cleared the day before (owner 2026-10-25, updated
2026-11-19). Sent through Resend from the company domain."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo

import requests

from titleagent.models import DONE_STATUSES, LIEN_SEARCH, ActionItem, time_text

RESEND_URL = "https://api.resend.com/emails"
LAST_RUN = "email_last_run"  # settings key the daily script writes, Settings reads
EASTERN = ZoneInfo("America/New_York")
# 8:00 AM Eastern on weekdays, without fail (owner 2026-10-28). GitHub's scheduler runs hours late or not at all,
# so early-morning runs hand the email to Resend with a delivery time and Resend sends it at 8:00 sharp.
SEND_AT = time(8, 0)
LATEST_TO_SCHEDULE = time(7, 58)  # a run after this sends right away instead
SOON_DAYS = 3


def _open(items: list[ActionItem]) -> list[ActionItem]:
    return [i for i in items if i.status not in DONE_STATUSES and i.change != "removed"]


# ---------------------------------------------------------------- the email (owner approved, 2026-10-30)
# The app's look (web/src/styles.css: TCHB indigo / red / green, Baloo 2 headings, Nunito Sans text, white cards on a
# soft grey page) in what email programs accept: tables and inline styles. Baloo 2 and Nunito Sans load where the
# email program allows web fonts (Apple Mail, iPhone); elsewhere (Gmail, Outlook) Arial stands in.
APP = "Title Commitment & Lien Agent"
SITE = "https://title.totalchb.com"
INDIGO, RED, GREEN, ORANGE = "#4D458A", "#BD2239", "#109648", "#B45309"
INK, BODY, MUTED, LINE, PAGE = "#211E33", "#47445A", "#767388", "#EEEDF2", "#F7F7F9"
RED_BG, GREEN_BG, ORANGE_BG, INDIGO_BG = "#FBF0F2", "#EAF7EF", "#FFF1E0", "#F5F4FA"
HEAD = "font-family:'Baloo 2','Nunito Sans',Arial,sans-serif;font-weight:700"
TEXT = "font-family:'Nunito Sans',Arial,sans-serif"
BAR = {"blocker": RED, "before": ORANGE, "fyi": INDIGO}


def _date(v: date | str) -> date:
    """The store gives a deal's closing date as a date and an item's due date as YYYY-MM-DD: take either."""
    return v if isinstance(v, date) else date.fromisoformat(v)


def _day(v: date | str) -> str:
    d = _date(v)
    return f"{d:%b} {d.day}"


def _chip(text: str, color: str, bg: str, size: int = 12) -> str:
    return (f'<span style="{HEAD};display:inline-block;font-size:{size}px;letter-spacing:.04em;color:{color};'
            f'background:{bg};border-radius:999px;padding:3px 10px;white-space:nowrap">{escape(text)}</span>')


def _button(href: str, label: str, color: str = RED) -> str:
    return (f'<a href="{escape(href)}" style="{HEAD};display:inline-block;font-size:15px;color:#ffffff;'
            f'background:{color};border-radius:999px;padding:10px 22px;text-decoration:none">{escape(label)}</a>')


def _due(i: ActionItem, today: date) -> str:
    if not i.due_date:
        return ""
    days, at = (_date(i.due_date) - today).days, f", {time_text(i.due_time)}" if i.due_time else ""
    if days < 0:
        return _chip(f"Overdue · {_day(i.due_date)}", RED, RED_BG, 11)
    if days == 0:
        return _chip(f"Due today{at.replace(',', '')}", ORANGE, ORANGE_BG, 11)
    return _chip(f"Due {_day(i.due_date)}{at}", ORANGE if days <= SOON_DAYS else INDIGO,
                 ORANGE_BG if days <= SOON_DAYS else INDIGO_BG, 11)


def _dot(color: str) -> str:
    return f'<span style="display:inline-block;width:9px;height:9px;border-radius:9px;background:{color}"></span>'


def _row(i: ActionItem, today: date) -> str:
    """One item, one line: a dot in the priority's color, the headline, and the due date on the right."""
    return (f'<tr><td width="16" valign="top" style="padding:7px 0 0">{_dot(BAR.get(i.priority, INDIGO))}</td>'
            f'<td valign="top" style="{TEXT};font-size:14px;line-height:1.4;color:{INK};padding:3px 8px 3px 0">'
            f"{_chip(LIEN_SEARCH, RED, RED_BG, 11) + ' ' if i.origin == 'lien_search' else ''}{escape(i.title)}</td>"
            f'<td valign="top" align="right" style="padding:2px 0;white-space:nowrap">{_due(i, today)}</td></tr>')


def _closing(d: dict, today: date) -> str:
    if not d.get("closing_date"):
        return _chip("No closing date", MUTED, LINE)
    days = (_date(d["closing_date"]) - today).days
    text = (f"{-days}d past closing" if days < 0 else "Closing today" if days == 0
            else f"Closing {_day(d['closing_date'])} · {days}d")
    return _chip(text, RED if days < 0 else ORANGE if days <= 7 else INDIGO,
                 RED_BG if days < 0 else ORANGE_BG if days <= 7 else INDIGO_BG)


def _table(rows: str, style: str = "") -> str:
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:separate;{style}">{rows}</table>')


def _deal(d: dict, rows: list[ActionItem], blockers: int, today: date, base: str) -> str:
    """A deal at a glance: the address (a link to the deal) and its closing chip, its details, then one line per
    open Closing Blocker or item due soon."""
    name = escape(d.get("address") or f"Deal {d['id']}")
    href = f"{base}/#/deal/{d['id']}"
    if base:
        name = f'<a href="{escape(href)}" style="color:{INDIGO};text-decoration:none">{name}</a>'
    meta = " · ".join(x for x in (d.get("deal_type"), f"TC {d.get('tc') or 'unassigned'}") if x)
    count = (f'<b style="color:{RED}">{blockers} open blocker{"s" if blockers != 1 else ""}</b>' if blockers
             else f'<b style="color:{GREEN}">No blockers</b>')
    head = _table(
        f'<tr><td valign="top" style="{HEAD};font-size:17px;line-height:1.3;padding-right:8px">{name}</td>'
        f'<td valign="top" align="right" style="white-space:nowrap">{_closing(d, today)}</td></tr>')
    link = (f'<div style="padding-top:8px;text-align:right"><a href="{escape(href)}" style="{HEAD};font-size:14px;'
            f'color:{RED};text-decoration:none">Open The Deal &rarr;</a></div>' if base else "")
    card = (f'<tr><td style="padding:14px 16px">{head}'
            f'<div style="{TEXT};font-size:13px;color:{MUTED};padding:2px 0 8px">{escape(meta)} · {count}</div>'
            f'<div style="border-top:1px solid {LINE};padding-top:6px">'
            f'{_table("".join(_row(i, today) for i in rows))}</div>{link}</td></tr>')
    return (f'<tr><td style="padding:0 0 12px">'
            f'{_table(card, f"background:#ffffff;border:1px solid {LINE};border-radius:14px")}</td></tr>')


def _stat(value: int, label: str, color: str) -> str:
    return (f'<td width="25%" align="center" style="padding:12px 4px;background:#ffffff;border:1px solid {LINE};'
            f'border-radius:12px"><div style="{HEAD};font-size:28px;line-height:1;color:{color}">{value}</div>'
            f'<div style="{TEXT};font-size:12px;color:{MUTED};padding-top:4px">{escape(label)}</div></td>')


def window(today: date) -> tuple[datetime, datetime, str]:
    """The day before (Eastern): start, end and its label. On Mondays, Friday through Sunday ("Nov 14–16")."""
    first = today - timedelta(days=3 if today.weekday() == 0 else 1)
    last = today - timedelta(days=1)
    start, end = (datetime.combine(d, time(0, 0), tzinfo=EASTERN) for d in (first, today))
    if first == last:
        label = f"{first:%b} {first.day}"
    elif first.month == last.month:
        label = f"{first:%b} {first.day}–{last.day}"
    else:
        label = f"{first:%b} {first.day}–{last:%b} {last.day}"
    return start, end, label


def recipients_for(settings: dict) -> list[str]:
    """The Managers, Admins and the TC department (the team follows the Universal Team Hub, which also lists the other
    departments since 2026-12-14), plus anyone added in Settings → Daily Email."""
    out: list[str] = []
    team = [p for p in settings.get("team") or [] if p.get("role") in ("manager", "admin") or p.get("dept") == "TC"]
    for e in [p.get("email", "") for p in team] + list(settings.get("email_recipients") or []):
        e = (e or "").strip().lower()
        if e and e not in out:
            out.append(e)
    return out


def _cleared(rows: list[tuple[dict, ActionItem]], base: str, label: str) -> str:
    """The Closing Blockers cleared the day before, one line each with its deal."""
    def line(d: dict, i: ActionItem) -> str:
        name = escape(d.get("address") or f"Deal {d['id']}")
        if base:
            name = (f'<a href="{escape(base)}/#/deal/{d["id"]}" style="color:{INDIGO};text-decoration:none">'
                    f"{name}</a>")
        return (f'<tr><td width="16" valign="top" style="{TEXT};font-size:14px;color:{GREEN};padding:3px 0">&#10003;'
                f'</td><td style="{TEXT};font-size:14px;line-height:1.4;color:{INK};padding:3px 0">'
                f'{escape(i.title)}<span style="color:{MUTED}"> · {name}</span></td></tr>')
    card = (f'<tr><td style="padding:14px 16px"><div style="{HEAD};font-size:17px;color:{GREEN};padding-bottom:6px">'
            f"Cleared {escape(label)}</div>{_table(''.join(line(d, i) for d, i in rows))}</td></tr>")
    return (f'<tr><td style="padding:0 0 12px">'
            f'{_table(card, f"background:#ffffff;border:1px solid {LINE};border-radius:14px")}</td></tr>')


def _note(text: str) -> str:
    return (f'<tr><td style="padding:8px 0 16px"><div style="{TEXT};font-size:15px;color:{BODY};'
            f'background:{GREEN_BG};border-radius:12px;padding:16px">{escape(text)}</div></td></tr>')


def _on_track(d: dict, base: str) -> str:
    name = escape(d.get("address") or f"Deal {d['id']}")
    if base:
        name = (f'<a href="{escape(base)}/#/deal/{d["id"]}" style="color:{INDIGO};font-weight:700;'
                f'text-decoration:none">{name}</a>')
    else:
        name = f"<b>{name}</b>"
    closing = f" · closing {_day(d['closing_date'])}" if d.get("closing_date") else ""
    return (f'<tr><td style="{TEXT};font-size:14px;color:{BODY};padding:3px 0"><span style="color:{GREEN}">'
            f'&#10003;</span> {name}<span style="color:{MUTED}">{closing}</span></td></tr>')


FONTS = ("https://fonts.googleapis.com/css2?family=Baloo+2:wght@700&amp;family=Nunito+Sans:wght@400;700"
         "&amp;display=swap")


def summary_html(deals: list[dict], items_by_deal: dict[int, list[ActionItem]], today: date,
                 app_url: str = "", cleared: list[tuple[dict, ActionItem]] | None = None) -> tuple[str, str]:
    """(subject, html): every open deal's open Closing Blockers, and nothing else (owner 2026-10-30), in the app's
    design, then the Closing Blockers cleared the day before (owner 2026-11-19). Deals without open blockers are
    listed at the end, so every open deal shows."""
    base = app_url.rstrip("/")
    cleared = cleared or []
    label = window(today)[2]
    cards, quiet = [], []
    total = overdue = 0
    for d in deals:
        blockers = sorted((i for i in _open(items_by_deal.get(d["id"], [])) if i.priority == "blocker"),
                          key=lambda i: i.due_date or "9999")
        total += len(blockers)
        overdue += sum(1 for i in blockers if i.due_date and i.due_date < today.isoformat())
        if blockers:
            cards.append(_deal(d, blockers, len(blockers), today, base))
        else:
            quiet.append(d)
    plural = "s" if total != 1 else ""
    # owner 2026-11-19: "Title Commitment & Lien Agent: # Closing Blockers, # Overdue, # Cleared (yesterday's date)"
    subject = f"{APP}: {total} Closing Blocker{plural}, {overdue} Overdue, {len(cleared)} Cleared ({label})"
    preheader = (f"{total} open Closing Blocker{plural} across {len(deals)} open deal{'s' if len(deals) != 1 else ''}"
                 + f" · {overdue} overdue · {len(cleared)} cleared {label}")
    if not deals:
        body = _note("No open deals today. Analyze a commitment to start one.")
    elif not cards:
        body = _note("No open Closing Blockers on any deal.")
    else:
        body = "".join(cards)
    if cleared:
        body += _cleared(cleared, base, label)
    if quiet:
        body += (f'<tr><td style="{HEAD};font-size:17px;color:{INDIGO};padding:4px 0 6px">No Open Blockers</td></tr>'
                 + "".join(_on_track(d, base) for d in quiet))
    stats = (_stat(len(deals), "Open Deals", INDIGO)
             + _stat(total, "Open Blockers", RED if total else GREEN)
             + _stat(overdue, "Overdue", RED if overdue else GREEN)
             + _stat(len(cleared), f"Cleared {label}", GREEN))
    header = _table(
        f'<tr><td><img src="{escape(base or SITE)}/logo-full.png" width="150" height="46" '
        f'alt="Total Cash Home Buyers" style="display:block;border:0"></td>'
        f'<td align="right" style="{HEAD};font-size:12px;letter-spacing:.08em;text-transform:uppercase;'
        f'color:{INDIGO}">Daily Summary</td></tr>')
    hero = (f'<div style="{HEAD};font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:{RED}">'
            f"{today:%A}, {today:%B} {today.day}</div>"
            f'<div style="{HEAD};font-size:30px;line-height:1.2;color:{INDIGO};padding-top:4px">'
            f'Title Commitment &amp; Lien <span style="color:{RED}">Agent</span></div>'
            f'<div style="{TEXT};font-size:15px;color:{BODY};padding-top:6px">Every open deal\'s Closing Blockers: '
            f"what still stands between each deal and the closing table.</div>")
    footer = (f"Sent weekdays at 8:00 AM Eastern to everyone on the team. Closing Blockers are also in the "
              f"Universal Team Hub.<br>Total Cash Home Buyers · {escape(APP)} · Internal use only")
    rows = (
        f'<tr><td style="background:#ffffff;border-radius:20px 20px 0 0;padding:18px 24px;'
        f'border-bottom:1px solid {LINE}">{header}</td></tr>'
        f'<tr><td style="background:#ffffff;padding:24px 24px 8px">{hero}</td></tr>'
        f'<tr><td style="background:#ffffff;padding:12px 18px 8px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="6" style="border-collapse:separate">'
        f"<tr>{stats}</tr></table></td></tr>"
        f'<tr><td style="background:#ffffff;padding:0 24px 10px;{TEXT};font-size:12px;color:{MUTED}">'
        f"Cleared: Closing Blockers cleared {escape(label)}"
        f"{' (Friday through Sunday)' if today.weekday() == 0 else ''}. Tap an address to open the deal.</td></tr>"
        f'<tr><td style="background:{INDIGO_BG};padding:16px 16px 6px">{_table(body)}</td></tr>'
        f'<tr><td align="center" style="background:#ffffff;border-radius:0 0 20px 20px;padding:20px 24px 26px">'
        f'{_button(f"{base}/" if base else SITE, f"Open The {APP}", INDIGO)}</td></tr>'
        f'<tr><td align="center" style="{TEXT};font-size:12px;line-height:1.6;color:{MUTED};padding:18px 12px 0">'
        f"{footer}</td></tr>")
    html = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light">'
        f'<title>{escape(subject)}</title><link href="{FONTS}" rel="stylesheet"></head>'
        f'<body style="margin:0;padding:0;background:{PAGE}">'
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAGE}"><tr>'
        f'<td align="center" style="padding:24px 12px">'
        f'<table role="presentation" align="center" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:640px;margin:0 auto">{rows}'
        "</table></td></tr></table></body></html>")
    return subject, html


def send(api_key: str, sender: str, recipients: list[str], subject: str, html: str,
         deliver_at: datetime | None = None) -> None:
    """Sends now, or hands the email to Resend to deliver at deliver_at."""
    if not recipients:
        raise ValueError("No recipients set (Settings → Daily email).")
    body = {"from": f"{APP} <{sender}>", "to": recipients, "subject": subject, "html": html}
    if deliver_at:
        body["scheduled_at"] = deliver_at.isoformat()
    r = requests.post(RESEND_URL, headers={"Authorization": f"Bearer {api_key}"}, timeout=30, json=body)
    if r.status_code >= 300:
        raise RuntimeError(f"Email service returned {r.status_code}: {r.text[:200]}")


def plan(now: datetime) -> tuple[str, datetime | None]:
    """What a run at `now` does: ('skip', None) on a weekend in Eastern time; ('schedule', 8:00 AM ET today) when
    it's early enough; else ('now', None): a late run sends straight away."""
    local = now.astimezone(EASTERN)
    if local.weekday() >= 5:
        return "skip", None
    if local.time() < LATEST_TO_SCHEDULE:
        return "schedule", datetime.combine(local.date(), SEND_AT, tzinfo=EASTERN)
    return "now", None


def already_done(last: dict | None, day: date) -> bool:
    """True when an earlier run already sent or scheduled the email for this day (several runs try each morning)."""
    return bool(last) and last.get("for") == day.isoformat() and last.get("result") in ("sent", "scheduled")


def run_record(result: str, detail: str, now: datetime, day: date | None = None,
               deliver_at: datetime | None = None) -> dict:
    """What the daily script stores after each run. result: scheduled | sent | test | skipped | failed."""
    return {"at": now.isoformat(), "result": result, "detail": detail, "for": day.isoformat() if day else None,
            "deliver_at": deliver_at.isoformat() if deliver_at else None}


def _when(at: datetime) -> str:
    at = at.astimezone(EASTERN)
    return f"{at:%b %d}, {at:%I:%M %p}".replace(", 0", ", ") + " ET"


def run_status(last: dict | None, now: datetime | None = None) -> tuple[str, str, str]:
    """(value, sub, tile class) for the Settings tile. The Resend key lives in GitHub, not in the app, so the last
    run the script recorded is the only honest status."""
    if not last:
        return "No Run Yet", "sent from GitHub each weekday at 8:00 AM ET", "muted"
    when = _when(datetime.fromisoformat(last["at"]))
    detail = escape(last["detail"])
    if last["result"] == "scheduled" and last.get("deliver_at"):
        deliver = datetime.fromisoformat(last["deliver_at"])
        if (now or datetime.now(EASTERN)) >= deliver:
            return "Sending", f"last sent {_when(deliver)} · {detail}", "up"
        return "Scheduled", f"goes out {_when(deliver)} · {detail}", "up"
    if last["result"] in ("sent", "test"):
        return "Sending", f"{'test sent' if last['result'] == 'test' else 'last sent'} {when} · {detail}", "up"
    if last["result"] == "failed":
        return "Failed", f"{when} · {detail}", "down"
    return "Skipped", f"{when} · {detail}", "muted"

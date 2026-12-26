"""Title Commitment & Lien Agent engine (v2, docs/PLAN-v2.md): the private service behind title.totalchb.com.

It holds the AI key and runs everything that needs the server: reading commitments, reviews,
exports, and every change to the data (the page reads Firestore live; the security rules keep it read-only). Every
request carries the person's Firebase ID token; only verified accounts on ALLOWED_DOMAINS (default totalchb.com) or
in ALLOWED_EMAILS get in. Managers (Team tab) change settings; Settings → Permissions says what Team Leaders and
Members may do.

Long steps (read, review, re-run) take 1–3 minutes: the page sends a job id, watches jobs/{id} in
Firestore for the current step, and gets the result in the response (Cloud Run timeout 15 minutes).

    uv run uvicorn engine.main:app --port 8080
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal
from urllib.parse import quote

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from titleagent import daily, emailer, flows, hub
from titleagent.access import email_allowed
from titleagent.config import DEAL_TYPES, DEFAULT_SETTINGS, PERMISSIONS, Secrets, demo_mode, load_secrets
from titleagent.exports import INCLUDE, google
from titleagent.llm import LLM, AgentError, ClaudeLLM
from titleagent.models import STATUSES
from titleagent.storage import open_store

log = logging.getLogger("engine")


def team_key(t) -> list:
    """The same team? (Firestore hands fields back in its own order, so compare the values.)"""
    return [[p.get("name"), p.get("email"), p.get("role"), p.get("dept") or "", p.get("photo") or "",
             list(p.get("sees") or []), bool(p.get("deptView"))] for p in (t or [])]
BOSS = ("manager", "admin")  # an admin (owner 2026-12-14) has a manager's powers here
JOB_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


# ---------------------------------------------------------------- wiring (replaced in tests)
@dataclass
class Engine:
    secrets: Secrets
    store: object  # FirestoreStore in the cloud; any store in tests
    llm: Callable[[], LLM]
    verify: Callable[[str], dict]  # Firebase ID token -> claims
    verify_task: Callable[[str], dict] | None = None  # Google-signed token from Cloud Scheduler -> claims
    accounts: object = None  # Login As User: Firebase Auth lookups and one-time sign-ins (FirebaseAccounts)


class FirebaseAccounts:
    """Firebase Auth for Login As User: find someone's account, and make a one-time sign-in for it (a custom token,
    signed by the engine's own Google identity, which needs the Firebase Authentication Viewer and Service Account
    Token Creator roles: scripts/login_as_setup.sh)."""

    def user_by_email(self, email: str):
        from firebase_admin import auth

        try:
            u = auth.get_user_by_email(email)
        except auth.UserNotFoundError:
            return None
        return {"uid": u.uid, "disabled": u.disabled}

    def sign_in_token(self, uid: str, claims: dict | None = None) -> str:
        from firebase_admin import auth

        token = auth.create_custom_token(uid, claims or None)
        return token.decode() if isinstance(token, bytes) else token


def _firebase_verify(secrets: Secrets) -> Callable[[str], dict]:
    import firebase_admin
    from firebase_admin import auth, credentials

    if not firebase_admin._apps:
        cred = (credentials.Certificate(secrets.firebase_credentials) if secrets.firebase_credentials
                else credentials.ApplicationDefault())
        firebase_admin.initialize_app(cred, {"projectId": secrets.firebase_project})
    return lambda token: auth.verify_id_token(token)


def _google_verify(audience: str | None) -> Callable[[str], dict] | None:
    """Checks a Google-signed token (Cloud Scheduler's) for this engine's address."""
    if not audience:
        return None
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    request = google_requests.Request()
    return lambda token: id_token.verify_oauth2_token(token, request, audience=audience)


def default_engine() -> Engine:
    secrets = load_secrets()
    if demo_mode():  # local development and screen tests only: scripted answers on the made-up sample commitment
        from titleagent import demo

        llm = demo.scripted_llm
    else:
        def llm() -> LLM:
            return ClaudeLLM(secrets.anthropic_api_key or "")
    return Engine(secrets=secrets, store=open_store(secrets), llm=llm, verify=_firebase_verify(secrets),
                  verify_task=_google_verify(secrets.tasks_audience), accounts=FirebaseAccounts())


@dataclass
class User:
    email: str
    uid: str
    admin: bool  # a Manager on the Team tab (before a team is saved: everyone listed in admins, or everyone)
    role: str = "member"  # manager | admin | lead | member (not on the team: member; admin: manager powers)
    can: dict | None = None  # {permission: bool} from Settings → Permissions
    imp: str = ""  # Login As User: the owner or Admin who is signed in as this person ('' normally)

    @property
    def by(self) -> str:
        """Who made a change, for the records: "<their email> (via <owner>)" while the owner views as them."""
        return f"{self.email} (via {self.imp})" if self.imp else self.email


# ---------------------------------------------------------------- request bodies
class ReadIn(BaseModel):
    job_id: str
    commitment_path: str
    commitment_name: str = "Commitment.pdf"
    contract_path: str | None = None
    contract_name: str = "Contract.pdf"
    update_for: int | None = None

class ReviewIn(BaseModel):
    job_id: str
    draft_id: str
    fields: dict

class JobIn(BaseModel):
    job_id: str

class GoogleIn(BaseModel):
    kind: Literal["sheet", "doc"]
    include: str = "all"

class MissingIn(BaseModel):
    what: str
    where: str = ""
    why: str = ""
    priority: Literal["blocker", "before", "fyi"] = "blocker"
    provided_by: str = "Seller"
    add_to_list: bool = True

class DealPatch(BaseModel):
    status: Literal["open", "closed"]

class ItemPatch(BaseModel):
    key: str
    status: str | None = None
    due_date: str | None = Field(default=None, description="YYYY-MM-DD, or empty to clear (the time too)")
    due_time: str | None = Field(default=None, description="HH:MM, 24-hour Eastern, or empty for the day only")
    notes: str | None = None
    priority: Literal["blocker", "before", "fyi"] | None = None  # move it to another section

class LienIn(BaseModel):
    what: str = Field(min_length=1, max_length=300)
    action: str = Field(default="", max_length=2000)
    provided_by: str = Field(default="Title Company / Attorney", max_length=80)

class CheckIn(BaseModel):
    password: str = Field(max_length=200)
    group: str = Field(default="", max_length=60)
    name: str = Field(min_length=3, max_length=120)
    look_for: str = Field(min_length=10, max_length=1500)
    deal_types: list[str] = Field(default=[], max_length=12)  # [] = every deal type

class CheckOff(BaseModel):
    password: str = Field(max_length=200)

class LoginAsIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)

class PresenceIn(BaseModel):
    device: str = Field(pattern=r"^d[a-z0-9]{4,40}$")  # this browser's id (localStorage), a plain field name
    type: Literal["Mobile", "Desktop"] = "Desktop"
    out: bool = False  # Sign Out: this device is gone

class TeamPerson(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=120)
    role: Literal["manager", "lead", "member"]
    dept: Literal["TC", ""] = ""
    photo: str = Field(default="", max_length=120_000, description="'' or a small square JPEG as a data: URL")

class GuestIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    allow: bool


class TeamIn(BaseModel):
    people: list[TeamPerson] = Field(max_length=60)

class HubUpdate(BaseModel):
    key: str
    status: str
    by: str = ""

class HubItemsIn(BaseModel):
    deal_id: int
    updates: list[HubUpdate]

class ItemFeedbackIn(BaseModel):
    item_key: str
    kind: Literal["not_needed", "wrong"]
    note: str = ""

class ResolveIn(BaseModel):
    approve: bool
    lesson: str = ""

class LessonIn(BaseModel):
    text: str

class LessonPatch(BaseModel):
    text: str | None = None
    active: bool | None = None


# ---------------------------------------------------------------- app
def create_app(engine: Engine | None = None) -> FastAPI:
    app = FastAPI(title="Title Commitment & Lien Agent engine", docs_url=None, redoc_url=None, openapi_url=None)
    origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "https://title.totalchb.com").split(",")
               if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"],
                       expose_headers=["Content-Disposition", "X-Drive-Copy", "X-Drive-Note"])
    state = {"engine": engine, "pw_fails": {}}

    def eng() -> Engine:
        if state["engine"] is None:
            state["engine"] = default_engine()
        return state["engine"]

    def save_team(e: Engine, people: list[dict], by: str):
        """The team, the admins (the managers and the hub's Admins) and the TC list (everyone in TC, leaders first)."""
        tc = [p for p in people if p["dept"] == "TC"]
        e.store.set_setting("team", people, by=by)
        e.store.set_setting("admins", [p["email"] for p in people if p["role"] in BOSS], by=by)
        e.store.set_setting("tcs", [p["name"] for p in tc if p["role"] == "lead"]
                            + [p["name"] for p in tc if p["role"] != "lead"], by=by)

    def can_sign_in(e: Engine, email: str, settings: dict | None = None) -> bool:
        """@totalchb.com (ALLOWED_DOMAINS / ALLOWED_EMAILS), or a guest: someone on the hub's team with another Google
        account whom the owner let in on Team Members (owner 2026-12-26; settings/guests, never in this repo)."""
        s = e.secrets
        if email_allowed(email, s.allowed_emails, s.allowed_domains):
            return True
        guests = (settings if settings is not None else e.store.get_settings()).get("guests") or []
        return bool(email) and email.strip().lower() in guests

    def take_team(e: Engine, people: list[dict], by: str) -> str:
        """Saves the hub's team (owner 2026-12-15: only when the hub says it changed, POST /v1/hub/team, or when the
        owner presses Refresh From Hub; no timed reads). Saved only when something changed; the refresh itself (when
        and who) is always recorded for the owner's line on Team Members. No managers in the answer: the team stays
        as it was. Logs counts only."""
        settings = e.store.get_settings()
        sent = {str(p.get("email") or "").strip().lower() for p in people}
        guests = [g for g in settings.get("guests") or [] if g in sent]  # off the hub's team: no longer let in
        allowed = lambda m: can_sign_in(e, m, {"guests": guests})  # noqa: E731
        rows = hub.team_rows(people, allowed)
        if not any(p["role"] == "manager" for p in rows):
            log.warning("team from the hub: no managers in the answer, kept as it was")
            return "failed"
        if guests != list(settings.get("guests") or []):
            e.store.set_setting("guests", guests, by="Universal Team Hub")
            log.info("guests no longer on the hub's team removed; %d left", len(guests))
        same = team_key(settings.get("team")) == team_key(rows)
        if not same:
            save_team(e, rows, by="Universal Team Hub")
            log.info("team from the hub: %d people, %d managers", len(rows), sum(p["role"] == "manager" for p in rows))
        # who the hub sent that can't sign in here: named on Team Members so no one goes missing silently
        e.store.set_setting("team_refresh", {"at": datetime.now(UTC).isoformat(), "by": by,
                                             "left_out": hub.left_out(people, allowed)}, by="Universal Team Hub")
        return "same" if same else "changed"

    def user(authorization: str = Header(default=""), e: Engine = Depends(eng)) -> User:
        token = authorization.removeprefix("Bearer ").strip()
        if not token:
            raise HTTPException(401, "Sign in first.")
        try:
            claims = e.verify(token)
        except Exception as exc:
            raise HTTPException(401, "Your sign-in has expired. Sign in again.") from exc
        email = str(claims.get("email") or "").lower()
        settings = e.store.get_settings()
        if not (claims.get("email_verified") and can_sign_in(e, email, settings)):
            raise HTTPException(403, f"{email or 'This account'} doesn't have access to the Title Commitment & Lien "
                                     "Agent.")
        admins = [a.strip().lower() for a in settings.get("admins", []) if a.strip()]
        is_admin = not admins or email in admins
        on_team = next((p for p in settings.get("team") or [] if p.get("email") == email), None)
        role = ("admin" if (on_team or {}).get("role") == "admin" else "manager") if is_admin \
            else (on_team or {}).get("role", "member")
        rules = {**DEFAULT_SETTINGS["permissions"].get(role, {}), **(settings.get("permissions") or {}).get(role, {})}
        can = {k: is_admin or bool(rules.get(k)) for k in PERMISSIONS}
        return User(email=email, uid=str(claims.get("uid") or claims.get("user_id") or ""), admin=is_admin,
                    role=role, can=can, imp=str(claims.get("imp") or "").lower())

    def admin(u: User = Depends(user)) -> User:
        if not u.admin:
            raise HTTPException(403, "Only managers can do this (Team).")
        return u

    def allowed(permission: str, what: str):
        def check(u: User = Depends(user)) -> User:
            if not (u.can or {}).get(permission):
                raise HTTPException(403, f"You can't {what}: a manager can turn it on (Settings → Permissions).")
            return u
        return check

    lessons = allowed("approve_lessons", "approve or change lessons")
    reporter = allowed("report_missing", "report missing items")

    @app.exception_handler(flows.FlowError)
    def flow_error(_: Request, exc: flows.FlowError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(AgentError)
    def agent_error(_: Request, exc: AgentError):
        return JSONResponse({"detail": str(exc)}, status_code=502)

    # ---- jobs: the step the page shows while the agent works
    def job(e: Engine, job_id: str, kind: str, u: User):
        if not JOB_ID.match(job_id or ""):
            raise HTTPException(400, "Missing or invalid job id.")
        db = getattr(e.store, "db", None)
        ref = db.document(f"jobs/{job_id}") if db else None
        now = datetime.now(UTC)
        if ref:
            ref.set({"id": job_id, "kind": kind, "by": u.email, "status": "running", "step": "Starting",
                     "created_at": now, "updated_at": now})

        def progress(step: str) -> None:
            if ref:
                ref.update({"step": step, "updated_at": datetime.now(UTC)})

        def finish(status: str, detail: str = "") -> None:
            if ref:
                ref.update({"status": status, "step": detail or ("Done" if status == "done" else "Stopped"),
                            "updated_at": datetime.now(UTC)})

        return progress, finish

    def run_job(e: Engine, job_id: str, kind: str, u: User, fn: Callable[[Callable[[str], None]], object]):
        progress, finish = job(e, job_id, kind, u)
        try:
            out = fn(progress)
        except (flows.FlowError, AgentError) as exc:
            finish("error", str(exc))
            raise
        except Exception as exc:
            log.exception("job %s (%s) failed", job_id, kind)
            finish("error", "Something went wrong. Try again; if it keeps happening, tell an admin.")
            raise HTTPException(500, "Something went wrong. Try again; if it keeps happening, tell an admin.") \
                from exc
        finish("done")
        return out

    def upload(e: Engine, u: User, path: str) -> bytes:
        """Files the page put in Storage under uploads/<the person's uid>/ (and nowhere else)."""
        if not u.uid or not path.startswith(f"uploads/{u.uid}/") or ".." in path:
            raise HTTPException(400, "That upload isn't yours.")
        try:
            return e.store.blobs.get(path)
        except Exception as exc:
            raise HTTPException(400, "The upload wasn't found. Upload the file again.") from exc

    def deal_or_404(e: Engine, deal_id: int) -> dict:
        deal = e.store.get_deal(deal_id)
        if not deal:
            raise HTTPException(404, "That deal doesn't exist.")
        return deal

    def checklist_password(e: Engine, u: User, given: str) -> None:
        """The CHECKLIST secret (owner 2026-11-19) guards changes to the professional checklist. Five wrong tries in
        ten minutes locks that person out for the rest of them. Never logged."""
        want = e.secrets.checklist_password
        if not want:
            raise HTTPException(503, "Adding to the checklist isn't set up yet (the CHECKLIST secret).")
        now = time.time()
        fails = [t for t in state["pw_fails"].get(u.email, []) if now - t < 600]
        if len(fails) >= 5:
            raise HTTPException(429, "Too many wrong passwords. Try again in 10 minutes.")
        if not hmac.compare_digest(given.encode(), want.encode()):
            state["pw_fails"][u.email] = [*fails, now]
            log.info("checklist: a wrong password")
            raise HTTPException(403, "That's not the checklist password.")
        state["pw_fails"].pop(u.email, None)

    @app.get("/health")  # not /healthz: Cloud Run reserves paths ending in "z"
    def health():
        return {"ok": True}

    @app.get("/v1/me")
    def me(u: User = Depends(user), e: Engine = Depends(eng)):
        owner = e.secrets.login_as_owner
        return {"email": u.email, "admin": u.admin, "role": u.role, "can": u.can, "imp": u.imp,
                "login_as": bool(e.accounts and not u.imp and ((owner and u.email == owner) or u.role == "admin")),
                "team_from_hub": e.secrets.has_hub,
                "team_owner": bool(owner and u.email == owner and not u.imp)}

    @app.post("/v1/team/guests")
    def team_guest(body: GuestIn, u: User = Depends(user), e: Engine = Depends(eng)):
        """Team Members → Let In / Remove (the owner only, never from a Login As sign-in; owner 2026-12-26): someone
        on the hub's team with a non-company Google account may sign in. Only people the hub sent; the list lives
        in settings/guests (never in this public repo) and the Firestore / Storage rules read it. Then the team is
        read from the hub again so they show (or leave) at once. Kept in audit/; the log has counts only."""
        owner = e.secrets.login_as_owner
        if not (owner and u.email == owner and not u.imp):
            raise HTTPException(403, "Only the owner can let people in.")
        email = body.email.strip().lower()
        settings = e.store.get_settings()
        guests = list(settings.get("guests") or [])
        if body.allow:
            sent = {p.get("email") for p in (settings.get("team_refresh") or {}).get("left_out") or []}
            if email not in sent or not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email):
                raise HTTPException(400, "Only someone on the hub's team can be let in.")
            if email not in guests:
                guests.append(email)
        elif email in guests:
            guests.remove(email)
        else:
            raise HTTPException(404, "They aren't on the list.")
        e.store.set_setting("guests", guests, by=u.by)
        e.store.add_audit("guest let in" if body.allow else "guest removed", by=u.by, email=email)
        log.info("guests: %d", len(guests))
        result = "later"
        if e.secrets.has_hub:
            try:
                people = hub.team(e.secrets)
                me_row = next((p for p in people if str(p.get("email") or "").lower() == u.email), {})
                result = take_team(e, people, by=str(me_row.get("name") or u.email))
            except hub.HubTeamError as exc:
                log.warning("team after guests: %s", type(exc).__name__)
        return {"guests": len(guests), "team": result}

    @app.post("/v1/team/refresh")
    def refresh_team(u: User = Depends(user), e: Engine = Depends(eng)):
        """Team Members → Refresh From Hub: only the owner (owner 2026-12-15), never from a Login As sign-in."""
        owner = e.secrets.login_as_owner
        if not (owner and u.email == owner and not u.imp):
            raise HTTPException(403, "Only the owner can refresh the team.")
        if not e.secrets.has_hub:
            raise HTTPException(409, "The Team Hub isn't connected.")
        try:
            people = hub.team(e.secrets)
        except hub.HubTeamError as exc:
            log.warning("team refresh: %s", type(exc).__name__)
            raise HTTPException(502, "The Team Hub didn't answer. Try again.") from exc
        me_row = next((p for p in people if str(p.get("email") or "").lower() == u.email), {})
        result = take_team(e, people, by=str(me_row.get("name") or u.email))
        if result == "failed":
            raise HTTPException(502, "The Team Hub sent a team with no Managers; the team was kept as it was.")
        return {"ok": True, "changed": result == "changed", "people": len(e.store.get_settings().get("team") or [])}

    @app.post("/v1/email/test")
    def email_test(u: User = Depends(admin), e: Engine = Depends(eng)):
        """Settings → Send Me A Test Email (Managers): today's daily email, built now from the live list (the day
        before's clears included), to the person who asked only. Nothing is recorded; the team gets nothing."""
        if not e.secrets.resend_api_key:
            raise HTTPException(503, "The email service isn't set up (RESEND_API_KEY).")
        day = datetime.now(UTC).astimezone(emailer.EASTERN).date()
        subject, html = daily.build(e.store, day, hub.APP_URL)
        try:
            emailer.send(e.secrets.resend_api_key, e.store.get_settings()["email_from"], [u.email], subject, html)
        except Exception as exc:
            log.warning("test email failed: %s", type(exc).__name__)
            raise HTTPException(502, "The email service didn't take it. Try again in a minute.") from exc
        return {"to": u.email, "subject": subject}

    # ---- the professional checklist: the team's own checks (owner 2026-11-19), with the CHECKLIST password
    @app.post("/v1/checklist")
    def add_check(body: CheckIn, u: User = Depends(user), e: Engine = Depends(eng)):
        """A check the agent runs on every file (or the deal types picked), from the next review. Kept in the app
        database (settings "checklist_extra"); the built-in checks are in titleagent/checklist.py."""
        from titleagent import checklist

        checklist_password(e, u, body.password)
        group = body.group.strip() or checklist.TEAM_GROUP
        if group not in [*checklist.GROUPS, checklist.TEAM_GROUP]:
            raise HTTPException(400, "Pick one of the checklist's groups.")
        if any(t not in DEAL_TYPES for t in body.deal_types):
            raise HTTPException(400, "Pick deal types from the list.")
        extra = list(e.store.get_settings().get("checklist_extra") or [])
        checklist.use(extra)
        name = " ".join(body.name.split())
        if any(c.name.lower() == name.lower() for c in checklist.all_checks()):
            raise HTTPException(400, "The checklist already has a check with that name.")
        # TM1, TM2, …: the built-in checks use one letter (T1 is a built-in tax check)
        n = max([int(x["id"][2:]) for x in extra if re.fullmatch(r"TM\d+", x.get("id", ""))], default=0) + 1
        check = {"id": f"TM{n}", "group": group, "name": name, "look_for": " ".join(body.look_for.split()),
                 "deal_types": body.deal_types, "by": u.by, "at": datetime.now(UTC).isoformat()}
        e.store.set_setting("checklist_extra", [*extra, check], by=u.by)
        log.info("checklist: a check added (%d team checks)", len(extra) + 1)
        return {"id": check["id"]}

    @app.post("/v1/checklist/{check_id}/remove")
    def remove_check(check_id: str, body: CheckOff, u: User = Depends(user), e: Engine = Depends(eng)):
        """Only checks the team added can be removed; the built-in ones stay."""
        checklist_password(e, u, body.password)
        extra = list(e.store.get_settings().get("checklist_extra") or [])
        kept = [x for x in extra if x.get("id") != check_id]
        if len(kept) == len(extra):
            raise HTTPException(404, "Only checks the team added can be removed.")
        e.store.set_setting("checklist_extra", kept, by=u.by)
        return {"ok": True}

    @app.post("/v1/presence")
    def presence(body: PresenceIn, u: User = Depends(user), e: Engine = Depends(eng)):
        """Who's online (the header's Active pill, as in the Team Hub): the page checks in every minute and gets back
        everyone seen in the last five minutes. While the owner views as someone (Login As), nothing is checked in."""
        if not u.imp:
            e.store.check_in(u.email, body.device, body.type, out=body.out)
        return JSONResponse({"online": e.store.online()}, headers={"Cache-Control": "no-store"})

    # ---- Login As User (owner 2026-11-04, as in the hub): the owner signs in as a team member to see their view
    @app.post("/v1/login-as")
    def login_as(body: LoginAsIn, u: User = Depends(user), e: Engine = Depends(eng)):
        """A one-time sign-in for that person, marked imp: whoever asked (they see and change exactly what that person
        can; changes are recorded "<them> (via <who asked>)"). The owner, or an Admin for Team Leaders and Members
        (owner 2026-12-14: never a Manager or another Admin); never from a borrowed sign-in."""
        owner = e.secrets.login_as_owner
        is_owner = bool(owner and u.email == owner)
        if not (e.accounts and not u.imp and (is_owner or u.role == "admin")):
            raise HTTPException(403, "Only the owner and Admins can do this.")
        target = body.email.strip().lower()
        if target in (owner, u.email) or not can_sign_in(e, target):
            raise HTTPException(400, "Which team member?")
        if not is_owner:
            them = next((p for p in e.store.get_settings().get("team") or [] if p.get("email") == target), None)
            if (them or {}).get("role") in BOSS:
                raise HTTPException(403, "Admins can view as Team Leaders and Members only.")
        found = e.accounts.user_by_email(target)
        if not found:
            raise HTTPException(404, "They haven't signed in to the Title Commitment & Lien Agent yet, so there is no "
                                     "account to open.")
        if found["disabled"]:
            raise HTTPException(403, "That account is turned off.")
        token = e.accounts.sign_in_token(found["uid"], {"imp": u.email})
        e.store.add_audit("login as", by=u.email, person=target)
        log.info("login as: ok")
        return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})

    @app.post("/v1/login-as/back")
    def login_back(u: User = Depends(user), e: Engine = Depends(eng)):
        """Back to your own account, from a sign-in the owner or an Admin started (and only from one)."""
        owner = e.secrets.login_as_owner
        admins = [p.get("email") for p in e.store.get_settings().get("team") or [] if p.get("role") == "admin"]
        if not (e.accounts and u.imp and (u.imp == owner or u.imp in admins)):
            raise HTTPException(403, "Not a Login As session.")
        found = e.accounts.user_by_email(u.imp)
        if not found:
            raise HTTPException(500, "Couldn't switch back. Sign in with Google.")
        token = e.accounts.sign_in_token(found["uid"])
        e.store.add_audit("back", by=u.imp, person=u.email)
        log.info("login as: back")
        return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})

    @app.get("/v1/help/passwords")
    def help_passwords(u: User = Depends(user), e: Engine = Depends(eng)):
        """The Team Hub's delete passwords for Help: Team Leaders their departments, Managers all (the hub decides
        from its team), Members none. Fetched from the hub each time, never kept or logged here."""
        if u.role not in ("lead", "manager") and not u.admin:
            out = {"rows": [], "own": []}
        else:
            try:
                out = hub.passwords(e.secrets, u.email)
            except hub.HubPasswordsError as exc:
                raise HTTPException(503, str(exc)) from exc
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.get("/v1/reference")
    def reference(u: User = Depends(user), e: Engine = Depends(eng)):
        """What the page needs from the Python side: deal types, the professional checklist, connections."""
        from titleagent import checklist

        s = e.secrets
        return {
            "deal_types": DEAL_TYPES,
            "checklist": [{"group": g, "checks": [{"id": c.id, "name": c.name, "look_for": c.look_for,
                                                    "deal_types": [] if c.deal_types == checklist.ALL
                                                    else list(c.deal_types)}
                                                   for c in checklist.CHECKS if c.group == g]}
                          for g in checklist.GROUPS],
            "connections": {"ai": s.has_ai or demo_mode(),
                            "google": "script" if s.google_export_url and s.google_export_key
                            else "service_account" if s.google_service_account else None,
                            "hub": s.has_hub},
            "google_script": google.SCRIPT,
            "settings_defaults": {k: v for k, v in DEFAULT_SETTINGS.items() if k != "our_entities"},
        }

    @app.post("/v1/read")
    def read(body: ReadIn, u: User = Depends(user), e: Engine = Depends(eng)):
        commitment = upload(e, u, body.commitment_path)
        contract = upload(e, u, body.contract_path) if body.contract_path else None

        def go(progress):
            draft = flows.read(e.store, e.llm(), commitment, body.commitment_name, u.email, contract,
                               body.contract_name, body.update_for, progress)
            draft_id = e.store.save_draft(draft, u.email)
            for p in filter(None, (body.commitment_path, body.contract_path)):
                e.store.blobs.delete(p)
            return {"draft_id": draft_id, "prefill": draft["prefill"], "summary": draft["summary"],
                    "update_for": draft["update_for"]}

        return run_job(e, body.job_id, "read", u, go)

    def to_hub(bg: BackgroundTasks, e: Engine, deal_id: int) -> None:
        """The deal's Closing Blockers to the Universal Team Hub, after the response (titleagent/hub.py)."""
        bg.add_task(hub.safe_sync, e.store, e.secrets, deal_id)

    def draft(bg: BackgroundTasks, e: Engine, feedback_id: int | None) -> None:
        """The agent drafts the lesson for the Feedback Inbox, after the response (an admin approves it)."""
        def run():
            try:
                flows.draft_lesson(e.store, e.llm(), feedback_id)
            except Exception as exc:  # the inbox shows a plain starting point instead
                log.warning("lesson draft failed: %s", type(exc).__name__)
        if feedback_id:
            bg.add_task(run)

    @app.post("/v1/review")
    def review(body: ReviewIn, bg: BackgroundTasks, u: User = Depends(user), e: Engine = Depends(eng)):
        draft = e.store.get_draft(body.draft_id)
        if not draft:
            raise HTTPException(404, "That upload has expired. Start over from Analyze.")

        def go(progress):
            deal_id = flows.review(e.store, e.llm(), draft, body.fields, u.email, progress)
            e.store.delete_draft(body.draft_id)
            return {"deal_id": deal_id}

        out = run_job(e, body.job_id, "review", u, go)
        to_hub(bg, e, out["deal_id"])
        return out

    @app.post("/v1/deals/{deal_id}/rerun")
    def rerun(deal_id: int, body: JobIn, bg: BackgroundTasks, u: User = Depends(user), e: Engine = Depends(eng)):
        deal_or_404(e, deal_id)
        out = run_job(e, body.job_id, "rerun", u,
                      lambda progress: {"deal_id": flows.rerun(e.store, e.llm(), deal_id, u.email, progress)})
        to_hub(bg, e, deal_id)
        return out

    @app.get("/v1/deals/{deal_id}/export")
    def export(deal_id: int, format: str = "pdf", include: str = "all", u: User = Depends(user),
               e: Engine = Depends(eng)):
        """The file for the person's computer; a copy also goes to its type's folder in the team's Drive folder.
        The copy never holds up the download: X-Drive-Copy says saved / off / failed, X-Drive-Note why."""
        data, checklist = flows.export(e.store, deal_id, format, include)
        folder = e.store.get_settings().get("google_folder_id", "")
        copy, note = "off", "Google Exports aren't set up yet (Settings)."
        if e.secrets.has_google and folder:
            try:
                google.export(e.secrets, folder, checklist.drive_name(include, format), data, format, timeout=30)
                copy, note = "saved", google.FOLDERS[format][0]
            except Exception as exc:  # the download goes ahead either way
                copy = "failed"
                note = str(exc) if isinstance(exc, google.GoogleExportError) else "Google Drive didn't answer."
                log.warning("export: the Drive copy failed (%s)", type(exc).__name__)
        elif e.secrets.has_google:
            note = "Set the Google Drive folder in Settings."
        return Response(data, media_type=flows.FORMATS[format], headers={
            "Content-Disposition": f'attachment; filename="{checklist.filename(format, include)}"',
            "X-Drive-Copy": copy, "X-Drive-Note": quote(note)})

    @app.post("/v1/deals/{deal_id}/google")
    def to_google(deal_id: int, body: GoogleIn, u: User = Depends(user), e: Engine = Depends(eng)):
        """A Google Sheet / Doc, straight into its folder in the team's Drive folder (nothing to download)."""
        if body.include not in INCLUDE:
            raise HTTPException(400, f"Unknown choice: {body.include}.")
        deal_or_404(e, deal_id)
        data, checklist = flows.export(e.store, deal_id, "xlsx" if body.kind == "sheet" else "docx", body.include)
        try:
            link = google.export(e.secrets, e.store.get_settings().get("google_folder_id", ""),
                                 checklist.drive_name(body.include), data, body.kind)
        except google.GoogleExportError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"link": link, "folder": google.FOLDERS[body.kind][0]}

    @app.post("/v1/deals/{deal_id}/missing")
    def missing(deal_id: int, body: MissingIn, bg: BackgroundTasks, u: User = Depends(reporter),
                e: Engine = Depends(eng)):
        deal_or_404(e, deal_id)
        out = {"feedback_id": flows.missing_item(e.store, deal_id, body.what, body.where, body.why, body.priority,
                                                 body.provided_by, u.by, body.add_to_list)}
        if body.add_to_list and body.priority == "blocker":
            to_hub(bg, e, deal_id)
        draft(bg, e, out["feedback_id"])
        return out

    @app.post("/v1/deals/{deal_id}/lien-search")
    def lien_search(deal_id: int, body: LienIn, bg: BackgroundTasks, u: User = Depends(user),
                    e: Engine = Depends(eng)):
        """Add Lien Search Blocker (owner 2026-11-19): a Closing Blocker from the lien search, an outside task. Nothing
        goes to the Feedback Inbox; the Team Hub gets it with the deal's other blockers."""
        deal_or_404(e, deal_id)
        try:
            key = flows.lien_search_blocker(e.store, deal_id, body.what, body.action, body.provided_by, u.by)
        except flows.FlowError as exc:
            raise HTTPException(400, str(exc)) from exc
        to_hub(bg, e, deal_id)
        return {"key": key}

    @app.patch("/v1/deals/{deal_id}")
    def set_deal(deal_id: int, body: DealPatch, u: User = Depends(user), e: Engine = Depends(eng)):
        deal_or_404(e, deal_id)
        e.store.update_deal(deal_id, status=body.status)
        return {"ok": True}

    @app.patch("/v1/deals/{deal_id}/items")
    def set_item(deal_id: int, body: ItemPatch, bg: BackgroundTasks, u: User = Depends(user),
                 e: Engine = Depends(eng)):
        deal_or_404(e, deal_id)
        item = next((i for i in e.store.get_items(deal_id) if i.key == body.key), None)
        if item is None:
            raise HTTPException(404, "That item isn't on this deal's list.")
        changes: dict = {}
        if body.status is not None:
            if body.status not in STATUSES:
                raise HTTPException(400, f"Status must be one of: {', '.join(STATUSES)}.")
            changes["status"] = body.status
        if body.due_date is not None:
            try:
                changes["due_date"] = date.fromisoformat(body.due_date).isoformat() if body.due_date else None
            except ValueError as exc:
                raise HTTPException(400, "Due date must be YYYY-MM-DD.") from exc
            if not body.due_date:
                changes["due_time"] = None
        if body.due_time is not None and body.due_date != "":
            if body.due_time and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", body.due_time):
                raise HTTPException(400, "Due time must be HH:MM (24-hour).")
            changes["due_time"] = body.due_time or None
        if body.notes is not None:
            changes["notes"] = body.notes[:2000]
        if changes:
            e.store.update_item(deal_id, body.key, by=u.by, **changes)
            if item.priority == "blocker" and changes.keys() & {"status", "due_date", "due_time"}:
                to_hub(bg, e, deal_id)
        if body.priority and body.priority != item.priority:  # moved: the agent learns from it (Feedback Inbox)
            if item.change == "removed":
                raise HTTPException(400, "The title company removed this item.")
            draft(bg, e, flows.move_item(e.store, deal_id, item, body.priority, u.by))
            if "blocker" in (item.priority, body.priority):
                to_hub(bg, e, deal_id)
        return {"ok": True}

    # ---- the morning run: Cloud Scheduler at 8:00 AM Eastern on weekdays (titleagent/daily.py)
    @app.post("/v1/tasks/morning")
    def morning(authorization: str = Header(default=""), e: Engine = Depends(eng)):
        """Today's email, then the Team Hub catch-up. Only Cloud Scheduler's service account may call it; a failed
        email answers 500 so Cloud Scheduler tries again (a sent email is recorded, so a retry doesn't resend)."""
        token = authorization.removeprefix("Bearer ").strip()
        caller = (e.secrets.tasks_caller or "").lower()
        try:
            claims = e.verify_task(token) if token and e.verify_task and caller else None
        except Exception:
            claims = None
        if not claims or not claims.get("email_verified") or str(claims.get("email", "")).lower() != caller:
            raise HTTPException(401, "Not the scheduler.")
        now = datetime.now(UTC)
        try:
            result, message = daily.send_summary(e.store, e.secrets, now, hub.APP_URL)
        except Exception as exc:
            log.warning("morning: the email failed: %s", type(exc).__name__)
            raise HTTPException(500, "The email service failed; the next try sends it.") from exc
        counts = daily.hub_catch_up(e.store, e.secrets, hub.APP_URL)
        log.info("morning: email %s; hub %s", result, counts)
        return {"email": result, "message": message, "hub": counts}

    # ---- the Universal Team Hub: blockers ticked or unticked there (signed with HUB_SYNC_SECRET, no sign-in)
    @app.post("/v1/hub/items")
    async def hub_items(request: Request, e: Engine = Depends(eng)):
        raw = await request.body()
        if not hub.verify(e.secrets.hub_secret, raw, request.headers.get("x-hub-timestamp"),
                          request.headers.get("x-hub-signature")):
            raise HTTPException(401, "Bad signature.")
        try:
            body = HubItemsIn.model_validate_json(raw)
        except ValueError as exc:
            raise HTTPException(400, "Not a hub update.") from exc
        deal_or_404(e, body.deal_id)
        applied = hub.apply_updates(e.store, body.deal_id, [u.model_dump() for u in body.updates])
        log.info("hub: %d of %d blocker changes applied", applied, len(body.updates))
        return {"ok": True, "applied": applied}

    # ---- the Universal Team Hub: its Team Members changed (signed with HUB_SYNC_SECRET, no sign-in; owner 2026-12-15)
    @app.post("/v1/hub/team")
    async def hub_team(request: Request, e: Engine = Depends(eng)):
        raw = await request.body()
        if not hub.verify(e.secrets.hub_secret, raw, request.headers.get("x-hub-timestamp"),
                          request.headers.get("x-hub-signature")):
            raise HTTPException(401, "Bad signature.")
        try:
            body = json.loads(raw)
            people, by = list(body["people"]), " ".join(str(body.get("by") or "Universal Team Hub").split())[:80]
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(400, "Not a team update.") from exc
        result = take_team(e, [p for p in people if isinstance(p, dict)], by=by)
        if result == "failed":
            raise HTTPException(400, "No Managers in the team; kept as it was.")
        return {"ok": True, "changed": result == "changed"}

    @app.post("/v1/deals/{deal_id}/feedback")
    def item_feedback(deal_id: int, body: ItemFeedbackIn, u: User = Depends(user), e: Engine = Depends(eng)):
        deal_or_404(e, deal_id)
        titles = {i.key: i.title for i in e.store.get_items(deal_id)}
        if body.item_key not in titles:
            raise HTTPException(404, "That item isn't on this deal's list.")
        text = f"{titles[body.item_key]}: {body.note}".strip(": ")
        return {"feedback_id": e.store.add_feedback(body.kind, text, by=u.by, deal_id=deal_id,
                                                    item_key=body.item_key, detail={"note": body.note})}

    # ---- admins
    @app.post("/v1/feedback/{feedback_id}/resolve")
    def resolve(feedback_id: int, body: ResolveIn, u: User = Depends(lessons), e: Engine = Depends(eng)):
        if body.approve and not body.lesson.strip():
            raise HTTPException(400, "Write the lesson as a general rule before approving it.")
        return {"lesson_id": e.store.resolve_feedback(feedback_id, body.approve, body.lesson, by=u.by)}

    @app.post("/v1/lessons")
    def add_lesson(body: LessonIn, u: User = Depends(lessons), e: Engine = Depends(eng)):
        if not body.text.strip():
            raise HTTPException(400, "Write the lesson first.")
        return {"lesson_id": e.store.add_lesson(body.text, source="manual", by=u.by)}

    @app.patch("/v1/lessons/{lesson_id}")
    def set_lesson(lesson_id: int, body: LessonPatch, u: User = Depends(lessons), e: Engine = Depends(eng)):
        fields = {k: v for k, v in (("text", body.text and body.text.strip()), ("active", body.active))
                  if v is not None and v != ""}
        if fields:
            e.store.set_lesson(lesson_id, **fields)
        return {"ok": True}

    @app.put("/v1/settings")
    def put_settings(body: dict, u: User = Depends(admin), e: Engine = Depends(eng)):
        unknown = set(body) - (set(DEFAULT_SETTINGS) - {"our_entities"})
        if unknown:
            raise HTTPException(400, f"Unknown settings: {', '.join(sorted(unknown))}.")
        for key, value in body.items():
            if key == "google_folder_id":
                value = google.folder_id_from(str(value or ""))
            if key == "permissions":  # Team Leaders and Members: only the known switches, as true / false
                value = {r: {k: bool(dict(dict(value).get(r) or {}).get(k, DEFAULT_SETTINGS["permissions"][r][k]))
                             for k in PERMISSIONS} for r in ("lead", "member")}
            if key == "due_offsets":  # every kind keeps a value: missing ones fall back to the defaults
                value = {**DEFAULT_SETTINGS["due_offsets"],
                         **{k: int(v) for k, v in dict(value).items() if k in DEFAULT_SETTINGS["due_offsets"]}}
            e.store.set_setting(key, value, by=u.by)
        return {"ok": True}

    @app.put("/v1/team")
    def put_team(body: TeamIn, u: User = Depends(admin), e: Engine = Depends(eng)):
        """The Team tab, only while the Team Hub isn't connected (local work, tests): once it is, the team follows the
        hub (sync_team). Also sets who the admins are (the managers) and the TC list (everyone in TC, leaders first)."""
        if e.secrets.has_hub:
            raise HTTPException(409, "The team comes from the Universal Team Hub: change people there (photo → Team "
                                     "Members). Changes show here as soon as they're saved there.")
        s, people, seen = e.secrets, [], set()
        for p in body.people:
            email = p.email.strip().lower()
            if not email_allowed(email, s.allowed_emails, s.allowed_domains):
                raise HTTPException(400, f"{email} isn't a company sign-in (@totalchb.com).")
            if email in seen:
                raise HTTPException(400, f"{email} is on the team twice.")
            if p.photo and not (re.match(r"^data:image/(jpeg|png);base64,[A-Za-z0-9+/=]+$", p.photo)
                                or (p.photo.startswith(hub.PHOTO_HOSTS) and len(p.photo) < 2000)):
                raise HTTPException(400, "A photo must be a picture file.")
            seen.add(email)
            people.append({"name": " ".join(p.name.split()), "email": email, "role": p.role,
                           "dept": "" if p.role == "manager" else p.dept, "photo": p.photo})
        if sum(len(p["photo"]) for p in people) > 700_000:  # one settings record holds them all (1 MB at most)
            raise HTTPException(400, "The photos are too large together: remove one or two.")
        managers = [p["email"] for p in people if p["role"] == "manager"]
        if u.email not in managers:
            raise HTTPException(400, "Keep yourself a Manager: another manager can change your role.")
        save_team(e, people, by=u.by)
        return {"ok": True}

    @app.post("/v1/google/check")
    def google_check(u: User = Depends(admin), e: Engine = Depends(eng)):
        ok, message = google.check(e.secrets, e.store.get_settings().get("google_folder_id", ""))
        return {"ok": ok, "message": message}

    return app


app = create_app()

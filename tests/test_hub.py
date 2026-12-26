"""The Universal Team Hub connection (titleagent/hub.py): only Closing Blockers go, signed; changes made in the hub
come back as statuses; the engine takes signed hub updates and sends deals after changes. Made-up data only."""

import json

import pytest

from titleagent import hub
from titleagent.config import Secrets
from titleagent.models import ActionItem, Source

SECRETS = Secrets(None, None, None, hub_url="https://hub.example/api/title-agent", hub_secret="s3cret")


def item(key, priority="blocker", status="Open", **x):
    return ActionItem(key=key, priority=priority, category="Other", title=f"Item {key}", action=f"Do {key}",
                      provided_by="Seller", sources=[Source(ref=f"B-I {key}")], status=status, **x)


def a_deal(store):
    deal_id = store.create_deal(by="pat.tc@totalchb.com", address="1 Sample Way, Exampleton, OH")
    store.replace_items(deal_id, [item("1", due_date="2026-11-05"), item("2", priority="before"),
                                  item("3", priority="fyi"), item("4", status="Cleared"),
                                  item("5", change="removed")])
    return deal_id


class FakeHub:
    def __init__(self, updates=None):
        self.sent, self.updates = [], updates or []

    def __call__(self, url, data, headers, timeout):
        assert hub.verify("s3cret", data, headers["X-Hub-Timestamp"], headers["X-Hub-Signature"])
        self.sent.append(json.loads(data))
        updates = self.updates

        class R:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"ok": True, "task": "ta-x", "created": True, "changed": True, "updates": updates}

        return R()


def test_signatures():
    body = b'{"a":1}'
    head = hub.signed_headers("s3cret", body, ts=1000)
    assert hub.verify("s3cret", body, head["X-Hub-Timestamp"], head["X-Hub-Signature"], now=1100)
    assert not hub.verify("s3cret", body + b" ", head["X-Hub-Timestamp"], head["X-Hub-Signature"], now=1100)
    assert not hub.verify("other", body, head["X-Hub-Timestamp"], head["X-Hub-Signature"], now=1100)
    assert not hub.verify("s3cret", body, head["X-Hub-Timestamp"], head["X-Hub-Signature"], now=2000)
    assert not hub.verify(None, body, head["X-Hub-Timestamp"], head["X-Hub-Signature"], now=1100)


def test_only_closing_blockers_go_and_hub_changes_come_back(store):
    deal_id = a_deal(store)
    fake = FakeHub(updates=[{"key": "1", "status": "Cleared", "by": "Monz Miller"},
                            {"key": "2", "status": "Cleared", "by": "Monz Miller"}])   # not a blocker: ignored
    out = hub.sync(store, SECRETS, deal_id, post=fake)
    sent = fake.sent[0]
    assert sent["deal"] == {"id": deal_id, "address": "1 Sample Way, Exampleton, OH",
                            "url": f"https://title.totalchb.com/#/deal/{deal_id}"}
    assert [b["key"] for b in sent["blockers"]] == ["1", "4"]                 # no Before Closing / FYI / removed
    assert sent["blockers"][0] == {"key": "1", "priority": "blocker", "title": "Item 1", "action": "Do 1",
                                   "sources": ["B-I 1"], "due_date": "2026-11-05", "status": "Open"}
    assert out["applied"] == 1
    # a time picked here goes as an Eastern time (the hub reads it as is; a day alone is 9:00 AM there)
    store.update_item(deal_id, "4", due_date="2026-11-06", due_time="17:30")
    store.update_item(deal_id, "1", due_date="2026-11-01", due_time="08:05")  # the day the clocks go back
    sent = hub.payload(store, deal_id)["blockers"]
    assert [b["due_date"] for b in sent] == ["2026-11-01T08:05:00-05:00", "2026-11-06T17:30:00-05:00"]
    store.update_item(deal_id, "1", due_date="2026-10-30", due_time="09:00")
    assert hub.payload(store, deal_id)["blockers"][0]["due_date"] == "2026-10-30T09:00:00-04:00"
    items = {i.key: i for i in store.get_items(deal_id)}
    assert items["1"].status == "Cleared" and items["2"].status == "Open"
    assert store.get_deal(deal_id)["hub_task"] == "ta-x"


def test_safe_sync_never_raises(store, monkeypatch):
    deal_id = a_deal(store)

    def down(*a, **k):
        raise ConnectionError("hub down")

    monkeypatch.setattr(hub.requests, "post", down)
    assert hub.safe_sync(store, SECRETS, deal_id) is None
    assert store.get_deal(deal_id)["hub_error"] == "ConnectionError"
    assert hub.safe_sync(store, Secrets(None, None, None), deal_id) is None   # hub not set up: nothing happens


def test_engine_takes_signed_hub_updates_and_sends_changes(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from engine.main import Engine, create_app
    from tests.conftest import firestore_store
    from titleagent import demo

    store = firestore_store()
    fake = FakeHub()
    monkeypatch.setattr(hub.requests, "post", fake)
    tokens = {"tc": {"email": "pat.tc@totalchb.com", "email_verified": True, "uid": "u-tc"}}
    client = TestClient(create_app(Engine(secrets=SECRETS, store=store, llm=demo.scripted_llm,
                                          verify=lambda t: tokens[t])))
    deal_id = a_deal(store)

    body = json.dumps({"deal_id": deal_id, "updates": [{"key": "1", "status": "Cleared", "by": "Monz Miller"}]})
    assert client.post("/v1/hub/items", content=body).status_code == 401                       # unsigned
    bad = hub.signed_headers("wrong", body.encode())
    assert client.post("/v1/hub/items", content=body, headers=bad).status_code == 401
    r = client.post("/v1/hub/items", content=body, headers=hub.signed_headers("s3cret", body.encode()))
    assert r.json() == {"ok": True, "applied": 1}
    assert {i.key: i.status for i in store.get_items(deal_id)}["1"] == "Cleared"
    assert fake.sent == []                                                       # no echo back to the hub

    # a TC reopens a blocker here: the deal goes to the hub; a Before Closing item doesn't trigger it
    client.patch(f"/v1/deals/{deal_id}/items", json={"key": "2", "status": "Cleared"},
                 headers={"Authorization": "Bearer tc"})
    assert fake.sent == []
    client.patch(f"/v1/deals/{deal_id}/items", json={"key": "1", "status": "Open"},
                 headers={"Authorization": "Bearer tc"})
    assert len(fake.sent) == 1 and fake.sent[0]["blockers"][0]["status"] == "Open"


class Answer:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body or {}

    def json(self):
        return self.body


def test_help_passwords_come_from_the_hub_signed():
    asked = []

    def post(url, data, headers, timeout):
        assert hub.verify("s3cret", data, headers["X-Hub-Timestamp"], headers["X-Hub-Signature"])
        asked.append((url, json.loads(data)))
        return Answer(200, {"rows": [{"dept": "TC", "lead": "made-up-1", "sub": "made-up-2", "extra": "x"}],
                            "own": [{"name": "Sample Person", "pw": "made-up-3"}]})

    out = hub.passwords(SECRETS, "Sam.Rivera@totalchb.com", post=post)
    assert asked == [("https://hub.example/api/title-agent/passwords", {"email": "sam.rivera@totalchb.com"})]
    assert out == {"rows": [{"dept": "TC", "lead": "made-up-1", "sub": "made-up-2"}],
                   "own": [{"name": "Sample Person", "pw": "made-up-3"}]}
    with pytest.raises(hub.HubPasswordsError, match="doesn't share"):  # the hub hasn't added the endpoint yet
        hub.passwords(SECRETS, "a@totalchb.com", post=lambda *a, **k: Answer(404))
    with pytest.raises(hub.HubPasswordsError, match="must match"):  # the two apps' secrets differ
        hub.passwords(SECRETS, "a@totalchb.com", post=lambda *a, **k: Answer(401))
    with pytest.raises(hub.HubPasswordsError, match="isn't connected"):
        hub.passwords(Secrets(None, None, None), "a@totalchb.com")


def test_engine_help_passwords_only_for_team_leaders_and_managers(monkeypatch):
    from tests.conftest import firestore_store
    from tests.test_engine import h, verify

    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from engine.main import Engine, create_app
    from titleagent import demo

    store = firestore_store()
    store.set_setting("team", [{"name": "Pat Tc", "email": "pat.tc@totalchb.com", "role": "manager", "dept": ""},
                               {"name": "Owner Lead", "email": "owner@totalchb.com", "role": "lead", "dept": "TC"}],
                      by="test")
    store.set_setting("admins", ["pat.tc@totalchb.com"], by="test")
    asked = []
    monkeypatch.setattr(hub, "passwords", lambda _s, email: asked.append(email) or {"rows": [], "own": []})
    client = TestClient(create_app(Engine(secrets=SECRETS, store=store, llm=demo.scripted_llm, verify=verify)))
    for who in ("tc", "owner"):  # the manager and the Team Leader
        r = client.get("/v1/help/passwords", headers=h(who))
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert asked == ["pat.tc@totalchb.com", "owner@totalchb.com"]
    store.set_setting("team", [{"name": "Pat Tc", "email": "pat.tc@totalchb.com", "role": "manager", "dept": ""},
                               {"name": "Owner", "email": "owner@totalchb.com", "role": "member", "dept": "TC"}],
                      by="test")
    assert client.get("/v1/help/passwords", headers=h("owner")).json() == {"rows": [], "own": []}  # a Member
    assert asked == ["pat.tc@totalchb.com", "owner@totalchb.com"]  # the hub wasn't asked

    def down(*_a):
        raise hub.HubPasswordsError("Couldn't reach the Team Hub. Try again.")

    monkeypatch.setattr(hub, "passwords", down)
    r = client.get("/v1/help/passwords", headers=h("tc"))
    assert r.status_code == 503 and r.json()["detail"] == "Couldn't reach the Team Hub. Try again."


def test_the_team_comes_from_the_hub_signed(monkeypatch):
    monkeypatch.undo()  # the real hub.team, not the tests' unreachable stand-in
    real, asked = hub, []

    def post(url, data, headers, timeout):
        assert real.verify("s3cret", data, headers["X-Hub-Timestamp"], headers["X-Hub-Signature"])
        asked.append((url, json.loads(data)))
        return Answer(200, {"people": [{"name": "Sample Boss", "email": "boss@totalchb.com", "role": "manager"}]})

    assert real.team(SECRETS, post=post) == [{"name": "Sample Boss", "email": "boss@totalchb.com", "role": "manager"}]
    assert asked == [("https://hub.example/api/title-agent/team", {"all": True})]  # the whole team (2026-12-14)
    with pytest.raises(real.HubTeamError, match="401"):
        real.team(SECRETS, post=lambda *a, **k: Answer(401))
    with pytest.raises(real.HubTeamError, match="isn't connected"):
        real.team(Secrets(None, None, None))


def test_team_rows_from_the_hub():
    link = "https://firebasestorage.googleapis.com/v0/b/x/o/p.jpg?alt=media"
    jpeg = "data:image/jpeg;base64,/9j/4AAQSkZJRg=="
    people = [{"name": "Sample  Boss", "email": "Boss@totalchb.com", "role": "manager", "dept": "TC", "photo": link},
              {"name": "Lee Lead", "email": "lee@totalchb.com", "role": "lead", "dept": "TC", "photo": jpeg},
              {"name": "Sam Member", "email": "sam@totalchb.com", "role": "member", "dept": "TC",
               "photo": "javascript:alert(1)"},
              {"name": "Outside", "email": "x@gmail.com", "role": "member", "dept": "TC"},
              {"name": "Again", "email": "sam@totalchb.com", "role": "lead", "dept": "TC"},
              {"name": "Ops Person", "email": "ops@totalchb.com", "role": "odd", "dept": "OPS", "sees": ["OPS", 3],
               "deptView": True},
              {"name": "Ada Admin", "email": "ada@totalchb.com", "role": "admin", "dept": "TC"}]
    rows = hub.team_rows(people, lambda m: m.endswith("@totalchb.com"))
    assert rows == [
        {"name": "Sample Boss", "email": "boss@totalchb.com", "role": "manager", "dept": "", "photo": link,
         "sees": [], "deptView": True},
        {"name": "Lee Lead", "email": "lee@totalchb.com", "role": "lead", "dept": "TC", "photo": jpeg,
         "sees": [], "deptView": False},
        {"name": "Sam Member", "email": "sam@totalchb.com", "role": "member", "dept": "TC", "photo": "",
         "sees": [], "deptView": False},
        {"name": "Ops Person", "email": "ops@totalchb.com", "role": "member", "dept": "OPS", "photo": "",
         "sees": ["OPS"], "deptView": True},
        {"name": "Ada Admin", "email": "ada@totalchb.com", "role": "admin", "dept": "", "photo": "",
         "sees": [], "deptView": True}]


def test_engine_team_follows_the_hub(monkeypatch):
    """Owner 2026-12-15: the team changes only when the hub says its Team Members changed (POST /v1/hub/team, signed)
    or when the owner presses Refresh From Hub; signing in never reads the hub."""
    import json
    from dataclasses import replace

    from tests.conftest import firestore_store
    from tests.test_engine import h, verify

    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from engine.main import Engine, create_app
    from titleagent import demo

    store = firestore_store()
    store.set_setting("team", [{"name": "Pat Tc", "email": "pat.tc@totalchb.com", "role": "manager", "dept": ""}],
                      by="test")
    store.set_setting("admins", ["pat.tc@totalchb.com"], by="test")
    answer = [{"name": "Sample Boss", "email": "boss@totalchb.com", "role": "manager", "dept": "", "photo": ""},
              {"name": "Owner Lead", "email": "owner@totalchb.com", "role": "lead", "dept": "TC", "photo": ""},
              {"name": "Pat Tc", "email": "pat.tc@totalchb.com", "role": "member", "dept": "TC", "photo": ""},
              {"name": "Outside Helper", "email": "helper@example.com", "role": "member", "dept": "TC", "photo": ""}]
    asked = []
    monkeypatch.setattr(hub, "team", lambda _s: asked.append(1) or answer)
    secrets = replace(SECRETS, login_as_owner="owner@totalchb.com")
    client = TestClient(create_app(Engine(secrets=secrets, store=store, llm=demo.scripted_llm, verify=verify)))
    me = client.get("/v1/me", headers=h("tc")).json()
    assert me["admin"] is True and me["team_from_hub"] is True and not me["team_owner"] and not asked  # no reads

    body = json.dumps({"event": "team", "by": "Sample Boss", "people": answer}).encode()
    assert client.post("/v1/hub/team", content=body, headers=hub.signed_headers("wrong", body)).status_code == 401
    r = client.post("/v1/hub/team", content=body, headers=hub.signed_headers("s3cret", body))
    assert r.status_code == 200 and r.json()["changed"] is True
    me = client.get("/v1/me", headers=h("tc")).json()
    assert me["role"] == "member" and not me["admin"]  # the hub says Member now
    s = store.get_settings()
    assert [p["email"] for p in s["team"]] == ["boss@totalchb.com", "owner@totalchb.com", "pat.tc@totalchb.com"]
    assert s["admins"] == ["boss@totalchb.com"] and s["tcs"] == ["Owner Lead", "Pat Tc"]
    assert s["team_refresh"]["by"] == "Sample Boss" and s["team_refresh"]["at"]
    # someone the hub has who can't sign in here is named, not dropped silently (owner 2026-12-25)
    assert s["team_refresh"]["left_out"] == [{"name": "Outside Helper", "email": "helper@example.com"}]
    assert client.get("/v1/me", headers=h("owner")).json()["role"] == "lead" and not asked

    # Refresh From Hub: the owner only
    assert client.post("/v1/team/refresh", headers=h("tc")).status_code == 403
    r = client.post("/v1/team/refresh", headers=h("owner"))
    assert r.status_code == 200 and r.json()["changed"] is False and asked == [1]
    assert store.get_settings()["team_refresh"]["by"] == "Owner Lead"
    assert client.get("/v1/me", headers=h("owner")).json()["team_owner"] is True

    # Let In (owner 2026-12-26): only the owner, only someone the hub sent; then they sign in and are on the team
    assert client.get("/v1/me", headers=h("helper")).status_code == 403
    assert client.post("/v1/team/guests", json={"email": "helper@example.com", "allow": True},
                       headers=h("tc")).status_code == 403
    assert client.post("/v1/team/guests", json={"email": "someone@gmail.com", "allow": True},
                       headers=h("owner")).status_code == 400  # not on the hub's team
    r = client.post("/v1/team/guests", json={"email": "Helper@Example.com", "allow": True}, headers=h("owner"))
    assert r.status_code == 200 and r.json() == {"guests": 1, "team": "changed"}
    s = store.get_settings()
    assert s["guests"] == ["helper@example.com"] and s["team_refresh"]["left_out"] == []
    assert "helper@example.com" in [p["email"] for p in s["team"]]
    assert client.get("/v1/me", headers=h("helper")).json()["role"] == "member"
    assert client.get("/v1/me", headers=h("outsider")).status_code == 403  # everyone else still can't
    # off the hub's team: no longer let in
    without = [p for p in answer if p["email"] != "helper@example.com"]
    body = json.dumps({"event": "team", "by": "Sample Boss", "people": without}).encode()
    assert client.post("/v1/hub/team", content=body, headers=hub.signed_headers("s3cret", body)).status_code == 200
    assert store.get_settings()["guests"] == [] and client.get("/v1/me", headers=h("helper")).status_code == 403
    # Remove: back on the hub's team, let in, then removed by the owner
    monkeypatch.setattr(hub, "team", lambda _s: answer)
    client.post("/v1/team/refresh", headers=h("owner"))
    client.post("/v1/team/guests", json={"email": "helper@example.com", "allow": True}, headers=h("owner"))
    r = client.post("/v1/team/guests", json={"email": "helper@example.com", "allow": False}, headers=h("owner"))
    assert r.status_code == 200 and r.json()["guests"] == 0
    assert client.get("/v1/me", headers=h("helper")).status_code == 403
    assert "helper@example.com" not in [p["email"] for p in store.get_settings()["team"]]

    # with the hub connected, the team isn't changed here
    team = [{"name": "Owner Lead", "email": "owner@totalchb.com", "role": "manager"}]
    r = client.put("/v1/team", json={"people": team}, headers=h("tc"))
    assert r.status_code == 403  # Pat isn't a manager any more
    store.set_setting("admins", ["owner@totalchb.com"], by="test")
    r = client.put("/v1/team", json={"people": team}, headers=h("owner"))
    assert r.status_code == 409 and "Universal Team Hub" in r.json()["detail"]


def test_engine_team_kept_when_the_hub_is_down_or_has_no_managers(monkeypatch):
    import json
    from dataclasses import replace

    from tests.conftest import firestore_store
    from tests.test_engine import h, verify

    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from engine.main import Engine, create_app
    from titleagent import demo

    store = firestore_store()
    kept = [{"name": "Pat Tc", "email": "pat.tc@totalchb.com", "role": "manager", "dept": "", "photo": ""}]
    store.set_setting("team", kept, by="test")
    store.set_setting("admins", ["pat.tc@totalchb.com", "owner@totalchb.com"], by="test")
    secrets = replace(SECRETS, login_as_owner="owner@totalchb.com")
    client = TestClient(create_app(Engine(secrets=secrets, store=store, llm=demo.scripted_llm, verify=verify)))

    def down(_s):
        raise hub.HubTeamError("down")
    monkeypatch.setattr(hub, "team", down)
    assert client.post("/v1/team/refresh", headers=h("owner")).status_code == 502  # unreachable: kept
    lone = [{"name": "Lone", "email": "lone@totalchb.com", "role": "member"}]
    monkeypatch.setattr(hub, "team", lambda _s: lone)
    assert client.post("/v1/team/refresh", headers=h("owner")).status_code == 502  # no managers in the answer: kept
    body = json.dumps({"people": lone}).encode()
    assert client.post("/v1/hub/team", content=body, headers=hub.signed_headers("s3cret", body)).status_code == 400
    assert store.get_settings()["team"] == kept and "team_refresh" not in store.get_settings()
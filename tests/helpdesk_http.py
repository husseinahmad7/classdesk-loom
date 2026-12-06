"""Real Loom HTTP contracts for the local upgrade and fresh control."""
import json
import os
import secrets
import sys
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

base, phase, state_path = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
TICKET = "ClassDesk Help Desk Ticket"
RESOURCE = "/api/resource/" + quote(TICKET)
READ_OWN = "/api/method/classdesk_helpdesk.my_tickets"
REQUESTER = "ClassDesk Help Desk Requester"
AGENT = "ClassDesk Help Desk Agent"
FIELDS = ("id", "owner", "subject", "details", "workflow_state", "docstatus")
A = {"subject":"طلب دخول · Sign-in", "details":"تفاصيل تجريبية\nTicket A"}
B = {"subject":"دعم الطابعة · Printer", "details":"Fictional B\nسطر جديد"}


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def call(session, path, expected, method="GET", body=None):
    if isinstance(expected, int):
        expected = (expected,)
    request = Request(base+path,
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Content-Type":"application/json"}, method=method)
    try:
        response = session.open(request, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        payload = response.read().decode()
        assert response.status in expected, (method, path, response.status, payload[:200])
    return json.loads(payload) if payload.startswith(("{", "[")) else payload


def login(credentials, roles):
    session = client()
    assert call(session, "/api/auth/login", 200, "POST", credentials)["roles"] == roles
    return session


def accounts():
    admin = login({"email":"Administrator", "password":"admin"}, ["Administrator", "System Manager", "All"])
    for role in (REQUESTER, AGENT):
        assert call(admin, "/api/resource/Role/" + quote(role), 200)["data"]["role_name"] == role
    def account(role=None):
        credentials = {"email":f"qa-{secrets.token_hex(6)}@example.test", "password":secrets.token_urlsafe(24)}
        call(client(), "/api/auth/signup", 201, "POST", credentials)
        if role:
            call(admin, "/api/resource/User/"+quote(credentials["email"]), 200, "PUT", {"roles_json":[role]})
        return credentials
    return {"a":account(REQUESTER), "b":account(REQUESTER), "agent":account(AGENT), "outside":account()}


def own(session):
    message = call(session, READ_OWN, 200, "POST", {})["message"]
    assert message["allowed"] is True
    return message["tickets"]


def deny_method(session, params=None):
    # Guest may be rejected by transport auth or app role check; neither can return records.
    response = call(session, READ_OWN, (200, 401, 403), "POST", params if params is not None else {})
    if isinstance(response, dict) and "message" in response:
        assert response["message"] == {"allowed":False, "tickets":[]}


def summary(ticket):
    return {key:ticket[key] for key in FIELDS}


guest = client()
assert "Help Desk" in call(guest, "/", 200)
call(guest, "/ws", 404)
config = call(guest, "/config.json", 200)
assert config["version"] == ("v1" if phase == "v1" else "v2")
assert config["category"] == (phase != "v1")
deny_method(guest)
call(guest, RESOURCE, (401,403))

credentials = accounts() if phase != "upgraded" else json.loads(Path(state_path).read_text())["credentials"]
a, b, agent, outside = (login(credentials[k], role) for k, role in
     (("a",[REQUESTER]), ("b",[REQUESTER]), ("agent",[AGENT]), ("outside",["All"])))
deny_method(agent)
deny_method(outside)
call(outside, RESOURCE, 403)
call(outside, RESOURCE, 403, "POST", A)
call(agent, RESOURCE, 403, "POST", A)
deny_method(a, {"owner":credentials["b"]["email"]})
assert not call(a, "/api/session", 200).get("roles", []) == [AGENT]
call(a, RESOURCE, 403)
call(b, RESOURCE, 403)

if phase == "v1":
    assert own(a) == own(b) == []
    ta = call(a, RESOURCE, 201, "POST", A)["data"]
    tb = call(b, RESOURCE, 201, "POST", B)["data"]
    for ticket, owner in ((ta, credentials["a"]["email"]), (tb, credentials["b"]["email"])):
        assert ticket["owner"] == owner and ticket["docstatus"] == 0
    ka, kb = ta["id"], tb["id"]
    assert ka != kb
    for session, mine, other in ((a, ka,kb),(b,kb,ka)):
        assert [(t["id"], t["workflow_state"]) for t in own(session)] == [(mine, "Open")]
        call(session, f"{RESOURCE}/{other}", 403)
        call(session, f"{RESOURCE}/{other}", 403, "PUT", {"subject":"Updates denied"})
        call(session, f"/api/activity/{quote(TICKET)}/{other}", 403)
        call(session, f"{RESOURCE}/{mine}/submit", 403, "POST")
        call(session, f"{RESOURCE}/{other}/cancel", 403, "POST")
    assert {d["id"] for d in call(agent, RESOURCE, 200)["data"]} == {ka,kb}
    assert call(agent, f"{RESOURCE}/{ka}/submit", 200, "POST")["data"]["workflow_state"] == "Resolved"
    after = [own(a)[0], own(b)[0]]
    assert all(set(t) == set(FIELDS) for t in after)
    fd = os.open(state_path, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"credentials": credentials, "tickets": list(map(summary, after))}, f)
    print("PASS v1: requester A/B isolated; all-ticket queue and resolution limited to agent")
elif phase == "upgraded":
    saved = json.loads(Path(state_path).read_text())["tickets"]
    t1, t2 = own(a), own(b)
    assert len(t1) == len(t2) == 1
    for record, original in zip((t1[0],t2[0]),saved):
        assert summary(record) == original and record["category"] is None and set(record) == set(FIELDS)|{"category"}
    assert set(summary(item)["id"] for item in call(agent, RESOURCE, 200)["data"]) == {t["id"] for t in saved}
    ka = saved[0]["id"]
    call(b, f"{RESOURCE}/{ka}", 403)
    call(b, f"/api/activity/{quote(TICKET)}/{ka}", 403)
    assert call(agent, f"{RESOURCE}/{ka}/cancel", 200,"POST")["data"]["workflow_state"] == "Archived"
    assert own(a)[0]["workflow_state"] == "Archived" and own(b)[0]["workflow_state"] == "Open"
    tc = call(a, RESOURCE, 201, "POST", {"subject":"New v2 · جديد","details":"Optional category now","category":"Access"})["data"]
    assert tc["id"] not in {t["id"] for t in saved}
    assert [t["category"] for t in own(a) if t["id"] == tc["id"]] == ["Access"]
    print("PASS upgraded v2: exact IDs, ownership, roles, statuses and bilingual text preserved; nullable category works")
elif phase == "fresh":
    assert own(a) == own(b) == []
    for session, data, category, account in ((a,A,"Billing","a"),(b,B,None,"b")):
        request = dict(data, category=category) if category is not None else data
        created = call(session, RESOURCE, 201,"POST", request)["data"]
        theirs = own(session)
        assert theirs == [{
            **data, "id":created["id"], "owner":credentials[account]["email"],
            "docstatus":0, "workflow_state":"Open", "category":category,
        }]
    call(a, RESOURCE, 400, "POST", {"subject":"Empty category policy", "details":"Synthetic", "category":"Invalid"})
    assert len(own(a)) == len(own(b)) == 1
    assert len(call(agent,RESOURCE,200)["data"]) == 2
    fd = os.open(state_path, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"credentials":credentials, "tickets":[own(a)[0],own(b)[0]]},f)
    print("PASS fresh v2: same ownership boundary and category optional")
else:
    sys.exit("Unknown test phase")

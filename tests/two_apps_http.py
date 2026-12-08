"""Two native applications in one managed Loom site; the Help Desk owns the frontend."""
import json
import os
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


def own(session):
    result = call(session, READ_OWN, 200, "POST", {})["message"]
    assert result["allowed"] is True
    return result["tickets"]


def fields(ticket):
    return {key: ticket[key] for key in FIELDS}


directory = Path(state_path)
state_path = directory / "multi-app-state.json"
BOOKING_NAME = "Equipment Booking Request"
BOOKING = "/api/resource/" + quote(BOOKING_NAME)
CLERK = "Equipment Booking Clerk"
REVIEWER = "Equipment Booking Reviewer"

guest = client()
call(guest, "/api/auth/signup", 404, "POST", {})
call(guest, "/api/auth/login", 401, "POST", {"email": "Administrator", "password": "admin"})
call(guest, BOOKING, (401, 403))
if os.environ.get("CLASSDESK_TEST_COMBINED_DESKS") == "yes":
    root = call(guest, "/", 200)
    help_desk = "/desks/classdesk_helpdesk/"
    booking_desk = "/desks/equipment_booking/"
    for prefix, title in ((help_desk, "ClassDesk Help Desk"), (booking_desk, "ClassDesk Request Desk")):
        assert prefix + "index.html" in root
        html = call(guest, prefix + "index.html", 200)
        assert title in html and 'src="./app.js"' in html and 'href="./style.css"' in html
        assert 'new URL("./config.json", document.baseURI)' in call(guest, prefix + "app.js", 200)
        assert ":root" in call(guest, prefix + "style.css", 200)
    assert call(guest, booking_desk + "config.json", 200)["title"] == "Equipment Booking"
    config = call(guest, help_desk + "config.json", 200)
else:
    assert "Help Desk" in call(guest, "/", 200)
    config = call(guest, "/config.json", 200)
assert config["version"] == ("v1" if phase == "v1" else "v2")

def synthetic(label, roles):
    email = "Administrator" if label == "admin" else label + "@example.test"
    return login({"email": email, "password": (directory / label).read_text()}, roles)

admin = synthetic("admin", ["Administrator", "System Manager", "All"])
a, b, agent = synthetic("a", [REQUESTER]), synthetic("b", [REQUESTER]), synthetic("agent", [AGENT])
clerk, reviewer = synthetic("clerk", [CLERK]), synthetic("reviewer", [REVIEWER])
call(admin, "/api/resource/User", 403)
for role in (CLERK, REVIEWER):
    assert call(admin, "/api/resource/Role/" + quote(role), 200)["data"]["role_name"] == role
for denied in (a, agent):
    call(denied, BOOKING, 403)
    call(denied, BOOKING, 403, "POST", {"subject": "denied", "purpose": "fixture"})
for denied in (clerk, reviewer):
    call(denied, RESOURCE, 403)
    call(denied, RESOURCE, 403, "POST", A)
    response = call(denied, READ_OWN, (200, 401, 403), "POST", {})
    if isinstance(response, dict) and "message" in response:
        assert response["message"] == {"allowed": False, "tickets": []}

def booking(subject):
    request = {"subject": subject, "purpose": "عرض وهمي · Synthetic purpose"}
    call(reviewer, BOOKING, 403, "POST", request)
    record = call(clerk, BOOKING, 201, "POST", request)["data"]
    assert record["owner"] == "clerk@example.test" and record["workflow_state"] == "Draft"
    path = BOOKING + "/" + quote(record["id"], safe="")
    call(a, path, 403)
    call(clerk, path + "/submit", 403, "POST")
    approved = call(reviewer, path + "/submit", 200, "POST")["data"]
    assert approved["workflow_state"] == "Approved" and approved["docstatus"] == 1
    assert {k: approved[k] for k in request} == request
    return approved

def save(state):
    state_path.write_text(json.dumps(state), encoding="utf-8")

if phase == "v1":
    ta = call(a, RESOURCE, 201, "POST", A)["data"]
    tb = call(b, RESOURCE, 201, "POST", B)["data"]
    call(a, f"{RESOURCE}/{tb['id']}", 403)
    assert call(agent, f"{RESOURCE}/{ta['id']}/submit", 200, "POST")["data"]["workflow_state"] == "Resolved"
    atickets, btickets = own(a), own(b)
    assert [t["id"] for t in atickets] == [ta["id"]]
    assert [t["id"] for t in btickets] == [tb["id"]]
    assert all("category" not in t for t in atickets + btickets)
    save({"tickets": [fields(t) for t in atickets + btickets], "booking": booking("حجز عارض · Projector")})
    print("PASS both apps used over real HTTP with managed auth on one installation")
else:
    state = json.loads(state_path.read_text(encoding="utf-8"))
    old_booking = state["booking"]
    assert call(reviewer, BOOKING + "/" + quote(old_booking["id"], safe=""), 200)["data"] == old_booking
    atickets, btickets = own(a), own(b)
    for ticket in state["tickets"]:
        actual = next(t for t in atickets + btickets if t["id"] == ticket["id"])
        assert fields(actual) == ticket and actual["category"] is None
    call(a, f"{RESOURCE}/{state['tickets'][1]['id']}", 403)
    if phase == "v2":
        request = {"subject":"طلب جديد · New", "details":"Synthetic v2", "category":"Access"}
        new = call(a, RESOURCE, 201, "POST", request)["data"]
        assert any(t["id"] == new["id"] and t["category"] == "Access" for t in own(a))
        state.update(new_booking=booking("حجز غرفة · Room"), new_ticket=new["id"])
        save(state)
        print("PASS Help Desk upgraded, old tickets preserved with NULL Category, both apps accept new writes")
    elif phase == "restart":
        new = state["new_booking"]
        assert call(reviewer, BOOKING + "/" + quote(new["id"], safe=""), 200)["data"] == new
        assert any(t["id"] == state["new_ticket"] and t["category"] == "Access" for t in own(a))
        print("PASS both post-upgrade writes survive a second restart and role boundaries still hold")
    else:
        sys.exit("unknown phase")

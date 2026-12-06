"""Exercise the generated Equipment Booking app through its real Loom HTTP API."""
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
RESOURCE = "/api/resource/" + quote("Equipment Booking Request")
SUBJECT = "حجز عارض / Projector"
PURPOSE = "تجربة وهمية\nRoom A"


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def call(session, path, expected, method="GET", body=None):
    if isinstance(expected, int):
        expected = (expected,)
    request = Request(
        base + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        response = session.open(request, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        payload = response.read().decode()
        assert response.status in expected, (method, path, response.status, payload)
    return json.loads(payload) if payload.startswith(("{", "[")) else payload


def login(credentials, role):
    session = client()
    assert call(session, "/api/auth/login", 200, "POST", credentials)["roles"] == [role]
    return session


guest = client()
assert "Request Desk" in call(guest, "/", 200)
assert "equipment" not in call(guest, "/app.js", 200).lower()  # shared template
assert call(guest, "/config.json", 200)["title"] == "Equipment Booking"
call(guest, RESOURCE, (401, 403))
if phase == "create":
    admin = client()
    call(admin, "/api/auth/login", 200, "POST", {"email": "Administrator", "password": "admin"})
    clerk_role = "Equipment Booking Clerk"
    reviewer_role = "Equipment Booking Reviewer"
    for role in (clerk_role, reviewer_role):
        assert call(admin, "/api/resource/Role/" + quote(role), 200)["data"]["role_name"] == role

    def account(role=None):
        credentials = {"email": f"qa-{secrets.token_hex(6)}@example.test", "password": secrets.token_urlsafe(24)}
        visitor = client()
        call(visitor, "/api/auth/signup", 201, "POST", credentials)
        if role:
            call(admin, "/api/resource/User/" + quote(credentials["email"]), 200, "PUT", {"roles_json": [role]})
        return credentials

    clerk_creds, reviewer_creds, outsider_creds = account(clerk_role), account(reviewer_role), account()
    clerk = login(clerk_creds, clerk_role)
    reviewer = login(reviewer_creds, reviewer_role)
    outsider = login(outsider_creds, "All")
    call(outsider, RESOURCE, 403)
    call(outsider, RESOURCE, 403, "POST", {"subject": SUBJECT, "purpose": PURPOSE})
    call(reviewer, RESOURCE, 403, "POST", {"subject": SUBJECT, "purpose": PURPOSE})
    call(clerk, RESOURCE, 400, "POST", {"subject": "   ", "purpose": PURPOSE})
    draft = call(clerk, RESOURCE, 201, "POST", {"subject": SUBJECT, "purpose": PURPOSE})["data"]
    key = draft["id"]
    assert draft["workflow_state"] == "Draft" and draft["docstatus"] == 0, draft
    assert draft["owner"] == clerk_creds["email"]
    path = f"{RESOURCE}/{key}"
    call(outsider, path, 403)
    call(clerk, path+"/submit", 403, "POST")
    call(clerk, path, 403, "PUT", {"subject": "Not editable in the desk"})
    call(reviewer, path, 403, "DELETE")
    assert call(reviewer, path, 200)["data"]["purpose"] == PURPOSE
    approved = call(reviewer, path+"/submit", 200, "POST")["data"]
    assert approved["workflow_state"] == "Approved" and approved["docstatus"] == 1, approved
    call(clerk, path+"/cancel", 403, "POST")
    fd = os.open(state_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        json.dump({"key": key, "reviewer": reviewer_creds, "clerk": clerk_creds}, file)
    print("PASS generated app, native role fixtures, authenticated role isolation and draft → approved")
elif phase == "restart":
    state = json.loads(Path(state_path).read_text())
    reviewer = login(state["reviewer"], "Equipment Booking Reviewer")
    path = f"{RESOURCE}/{state['key']}"
    approved = call(reviewer, path, 200)["data"]
    assert approved["subject"] == SUBJECT and approved["purpose"] == PURPOSE
    assert approved["workflow_state"] == "Approved" and approved["docstatus"] == 1
    cancelled = call(reviewer, path+"/cancel", 200, "POST")["data"]
    assert cancelled["workflow_state"] == "Cancelled" and cancelled["docstatus"] == 2, cancelled
    call(reviewer, path+"/submit", 400, "POST")
    assert call(reviewer, path, 200)["data"]["workflow_state"] == "Cancelled"
    print("PASS PostgreSQL persistence across Loom restart, bilingual record, approved → cancelled")
else:
    raise SystemExit("unknown test phase")

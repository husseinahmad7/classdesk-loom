"""Generated app proof over real Loom HTTP against fictional PostgreSQL data."""
import json
import os
from pathlib import Path
import sys
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

base, phase, state_path, title, *args = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
RESOURCE = "/api/resource/" + quote(title + " Application")
FIELDS = {
    "Course Enrolment": {"student_name": "رامي عيّنة", "course_title": "مهارات الويب · Web",
                         "statement": "بيانات وهمية"},
    "Library Card": {"reader_name": "ليلى عيّنة", "branch_name": "فرع المدينة · Central",
                     "reading_needs": "بيانات تجريبية"},
}[title]
FIRST_FIELD = next(iter(FIELDS))
LONG_FIELD = next(reversed(FIELDS))


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def call(session, path, status, method="GET", body=None):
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
        expected = status if isinstance(status, tuple) else (status,)
        assert response.status in expected, (method, path, response.status, payload)
        return json.loads(payload) if payload.startswith(("{", "[")) else payload


def login(credentials, role):
    session = client()
    assert call(session, "/api/auth/login", 200, "POST", credentials)["roles"] == [role]
    return session


applicant_role = title + " Applicant"
reviewer_role = title + " Reviewer"
if phase == "create":
    config = call(client(), "/config.json", 200)
    assert [f["key"] for f in config["fields"]] == list(FIELDS)
    call(client(), RESOURCE, (401, 403))
    call(client(), "/api/auth/signup", 404, "POST", {"email": "uninvited@example.test", "password": "unused-fictional-passphrase"})
    call(client(), "/api/auth/login", 401, "POST", {"email": "Administrator", "password": "admin"})
    call(client(), "/api/auth/login", 401, "POST", {"email": "uninvited@example.test", "password": "unused-fictional-passphrase"})
    [directory] = map(Path, args)

    def account(label):
        return {"email": label + "@example.test", "password": (directory / (label + ".password")).read_text().strip()}

    a, r = account("applicant"), account("reviewer")
    applicant, reviewer = login(a, applicant_role), login(r, reviewer_role)
    call(reviewer, RESOURCE, 403, "POST", FIELDS)
    call(applicant, RESOURCE, 403)
    call(applicant, RESOURCE, 400, "POST", {**FIELDS, LONG_FIELD: "  "})
    call(applicant, RESOURCE, 400, "POST", {**FIELDS, LONG_FIELD: "أ" * 2001})
    doc = call(applicant, RESOURCE, 201, "POST", {**FIELDS, "owner": "spoofed@example.test"})["data"]
    assert doc["owner"] == a["email"], doc
    path = RESOURCE + "/" + quote(doc["id"])
    call(applicant, path, 403)
    call(applicant, path + "/submit", 403, "POST")
    call(reviewer, path, 403, "PUT", {FIRST_FIELD: "Changed"})
    public = call(reviewer, path, 200)["data"]
    assert public["owner"] == a["email"] and public["workflow_state"] == "Pending", public
    assert {key: public[key] for key in FIELDS} == FIELDS
    approved = call(reviewer, path + "/submit", 200, "POST")["data"]
    assert approved["docstatus"] == 1 and approved["workflow_state"] == "Approved", approved
    with os.fdopen(os.open(state_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as state:
        json.dump({"applicant": a, "reviewer": r, "id": doc["id"]}, state)
    print("PASS versioned app metadata, server validation and owner, closed signup, applicant/reviewer separation, native approval")
elif phase == "restart":
    state = json.loads(Path(state_path).read_text())
    call(client(), "/api/auth/signup", 404, "POST", {})
    login(state["applicant"], applicant_role)
    reviewer = login(state["reviewer"], reviewer_role)
    saved = call(reviewer, RESOURCE + "/" + quote(state["id"]), 200)["data"]
    assert saved["workflow_state"] == "Approved" and {key: saved[key] for key in FIELDS} == FIELDS
    print("PASS generated app bilingual data and approval persisted across restart")
else:
    raise SystemExit("unknown phase")

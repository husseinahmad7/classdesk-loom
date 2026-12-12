"""Course Enrolment and sibling Booking on real managed Loom/PostgreSQL."""
import json
import os
import sys
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from enrolment_receipt import SimulatedBeforeCommit, receipt_ids, reconcile

base, phase, state_path = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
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


directory = Path(state_path)
state_file = directory / "enrolment-upgrade-state.json"
COURSE = "/api/resource/" + quote("Course Enrolment Application")
BOOKING = "/api/resource/" + quote("Equipment Booking Request")
FORM = {"student_name": "رامي · Fictional student", "course_title": "أساسيات الويب",
        "statement": "طلب تجريبي"}
FIELD = "preferred_schedule"
BOOK = {"subject": "حجز وهمي", "purpose": "تجربة فقط"}


def account(label, role):
    credentials = {"email": label + "@example.test",
                   "password": (directory / (label + ".password")).read_text().strip()}
    return login(credentials, [role])


def record(session, resource, row_id):
    return call(session, resource + "/" + quote(row_id, safe=""), 200)["data"]


def submit(session, resource, row_id):
    return call(session, resource + "/" + quote(row_id, safe="") + "/submit", 200, "POST")["data"]


def new_course(values):
    row = call(applicant, COURSE, 201, "POST", values)["data"]
    assert row["owner"] == "applicant@example.test"
    stored = record(reviewer, COURSE, row["id"])
    assert stored["workflow_state"] == "Pending" and stored["docstatus"] == 0
    call(applicant, COURSE + "/" + quote(row["id"], safe=""), 403)
    call(applicant, COURSE + "/" + quote(row["id"], safe="") + "/submit", 403, "POST")
    return stored


def new_booking():
    row = call(clerk, BOOKING, 201, "POST", BOOK)["data"]
    name = quote(row["id"], safe="")
    assert row["owner"] == "clerk@example.test"
    assert record(booking_reviewer, BOOKING, row["id"])["workflow_state"] == "Draft"
    call(clerk, BOOKING + "/" + name + "/submit", 403, "POST")
    result = submit(booking_reviewer, BOOKING, row["id"])
    assert result["docstatus"] == 1 and result["workflow_state"] == "Approved"
    return result


guest = client()
call(guest, "/api/auth/signup", 404, "POST", {})
call(guest, "/api/auth/login", 401, "POST", {"email": "Administrator", "password": "admin"})
for resource in (COURSE, BOOKING):
    call(guest, resource, (401, 403))
a = call(guest, "/desks/course_enrolment/config.json", 200)
b = call(guest, "/desks/equipment_booking/config.json", 200)
assert b["title"] == "Equipment Booking"
optional = [item for item in a["fields"] if item["key"] == FIELD]
if phase in ("v1", "sample-reopen"):
    assert optional == []
else:
    assert len(optional) == 1 and optional[0]["required"] is False

applicant = account("applicant", "Course Enrolment Applicant")
reviewer = account("reviewer", "Course Enrolment Reviewer")
clerk = account("clerk", "Equipment Booking Clerk")
booking_reviewer = account("book-reviewer", "Equipment Booking Reviewer")
call(reviewer, COURSE, 403, "POST", FORM)
call(applicant, COURSE, 403)
call(booking_reviewer, BOOKING, 403, "POST", BOOK)
for actor, resource, body in ((clerk, COURSE, FORM), (booking_reviewer, COURSE, FORM),
                              (applicant, BOOKING, BOOK), (reviewer, BOOKING, BOOK)):
    call(actor, resource, 403)
    call(actor, resource, 403, "POST", body)

if phase == "v1":
    approved = submit(reviewer, COURSE, new_course(FORM)["id"])
    pending = new_course({**FORM, "student_name": "هدى · Fictional pending"})
    assert approved["workflow_state"] == "Approved" and approved["docstatus"] == 1
    assert pending["workflow_state"] == "Pending" and pending["docstatus"] == 0
    assert FIELD not in approved and FIELD not in pending
    state = {"v1": [record(reviewer, COURSE, row["id"]) for row in (approved, pending)],
             "booking": new_booking()}
    state_file.write_text(json.dumps(state), encoding="utf-8")
    print("PASS managed v1: approved and pending Enrolment decisions and an approved sibling Booking")
elif phase == "sample-reopen":
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert record(booking_reviewer, BOOKING, state["booking"]["id"]) == state["booking"]
    for row in state["v1"]:
        assert record(reviewer, COURSE, row["id"]) == row
    assert state["v1"][0]["student_name"] == FORM["student_name"]
    assert state["v1"][0]["workflow_state"] == "Approved"
    print("PASS reopened original Arabic records, decisions and managed role boundaries")
elif phase in ("v2", "restart", "after-backup", "restored-write", "restored-restart"):
    state = json.loads(state_file.read_text(encoding="utf-8"))
    assert record(booking_reviewer, BOOKING, state["booking"]["id"]) == state["booking"]
    for before in state["v1"]:
        after = record(reviewer, COURSE, before["id"])
        assert after.pop(FIELD) is None and after == before
    if phase == "v2":
        for invalid in (123, "x" * 141):
            call(applicant, COURSE, 400, "POST", {**FORM, FIELD: invalid})
        requested = "مساء الثلاثاء · Tuesday evening"
        row = new_course({**FORM, FIELD: requested})
        approved = submit(reviewer, COURSE, row["id"])
        assert approved[FIELD] == requested and approved["workflow_state"] == "Approved"
        optional_row = new_course(FORM)
        assert record(reviewer, COURSE, optional_row["id"])[FIELD] is None
        state["v2"] = [record(reviewer, COURSE, row["id"]) for row in (approved, optional_row)]
        state["new_booking"] = new_booking()
        state_file.write_text(json.dumps(state), encoding="utf-8")
        if os.environ.get("CLASSDESK_ENROLMENT_RECEIPT_TEST") == "yes":
            ledger = directory / "synthetic-receipts.sqlite3"
            empty = lambda: []
            assert reconcile(empty, ledger) == 0
            reviewer_page = lambda: call(reviewer, COURSE, 200)["data"]
            expected = {state["v1"][0]["id"], state["v2"][0]["id"]}
            try:
                reconcile(reviewer_page, ledger, fail_before_commit=True)
            except SimulatedBeforeCommit:
                assert receipt_ids(ledger) == set()
            else:
                raise AssertionError("The pre-commit fault was not encountered")
            assert reconcile(reviewer_page, ledger) == len(expected)
            assert reconcile(reviewer_page, ledger) == 0
            assert receipt_ids(ledger) == expected
            print("PASS optional receipts: reviewer-only reconciliation, precommit rollback, retry and duplicates")
        print("PASS v2 validates optional schedule, old decisions unchanged, both apps accept new writes")
    else:
        assert record(booking_reviewer, BOOKING, state["new_booking"]["id"]) == state["new_booking"]
        for previous in state["v2"]:
            assert record(reviewer, COURSE, previous["id"]) == previous
        if phase == "after-backup":
            late = new_course({**FORM, "student_name": "مصدر لاحق · After backup"})
            state["late"] = record(reviewer, COURSE, late["id"])
            state_file.write_text(json.dumps(state), encoding="utf-8")
            print("PASS recorded a source-only write after the backup")
        elif phase in ("restored-write", "restored-restart"):
            # The restored sequence may reuse an abandoned source ID; do not
            # mistake the abandoned content for a legitimate new submission.
            records = call(reviewer, COURSE, 200)["data"]
            assert all(row["student_name"] != state["late"]["student_name"] for row in records)
            if phase == "restored-write":
                request = new_course({**FORM, FIELD: "بعد الاستعادة · After restore"})
                decision = submit(reviewer, COURSE, request["id"])
                assert decision["workflow_state"] == "Approved"
                assert decision[FIELD] == "بعد الاستعادة · After restore"
                state["restored_course"] = record(reviewer, COURSE, decision["id"])
                state["restored_booking"] = new_booking()
                state_file.write_text(json.dumps(state), encoding="utf-8")
                print("PASS restored apps accept authorized writes; the later source-only record is absent")
            else:
                restored = state["restored_course"]
                assert record(reviewer, COURSE, restored["id"]) == restored
                restored = state["restored_booking"]
                assert record(booking_reviewer, BOOKING, restored["id"]) == restored
                print("PASS restored writes, saved decisions, booking records and role boundaries survived restart")
        else:
            if os.environ.get("CLASSDESK_ENROLMENT_RECEIPT_TEST") == "yes":
                ledger = directory / "synthetic-receipts.sqlite3"
                expected = {state["v1"][0]["id"], state["v2"][0]["id"]}
                assert receipt_ids(ledger) == expected
                assert reconcile(lambda: call(reviewer, COURSE, 200)["data"], ledger) == 0
                assert receipt_ids(ledger) == expected
                print("PASS optional receipts: another process and restarted Loom still have the same IDs")
            print("PASS later restart retained both apps' writes and role boundaries")
else:
    sys.exit("Unknown test phase")

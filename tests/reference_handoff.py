"""Run against the existing synthetic managed-auth fixture; no real provider."""
import json
import sys
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from playwright.sync_api import expect, sync_playwright
import os

base, passwords, mode = sys.argv[1:]
assert urlsplit(base).scheme == "http" and urlsplit(base).hostname == "127.0.0.1"
passwords = Path(passwords)
route = "/api/classdesk/handoff/v1"
requester = "ClassDesk Help Desk Requester"

def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

def post(session, path, body, origin=base):
    headers = {"Content-Type": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    request = Request(base + path, data=json.dumps(body).encode(), headers=headers)
    try:
        response = session.open(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        payload = json.loads(response.read()) if response.status == 200 else {}
        return response.status, payload, response.headers

subject = {"version": 1, "fields": {"subject": "طلب المساعدة · 🙂"}}
if mode == "off":
    assert post(client(), route, subject)[0] in (404, 405)
    print("PASS reference adapter off by default")
    raise SystemExit(0)

assert mode == "on"
def login(label):
    session = client()
    result = post(session, "/api/auth/login", {
        "email": label+"@example.test", "password": (passwords/("a-new" if label == "a" else label)).read_text(),
    })
    assert result[0] == 200, result[0]
    return session

assert post(client(), route, subject)[0] == 401
assert post(login("agent"), route, subject)[0] == 403
a = login("a")
assert post(a, route, subject, None)[0] == 403
assert post(a, route, subject, "http://example.test")[0] == 403
for invalid in (
    {"version": 2, "fields": {"subject": "x"}},
    {"version": 1, "fields": {}},
    {"version": 1, "fields": {"subject": "x"*141}},
    {"version": 1, "fields": {"details": "🙂"*1001}},
    {"version": 1, "fields": {"subject": "x", "owner": "example.test"}},
):
    assert post(a, route, invalid)[0] == 422
status, payload, headers = post(a, route, subject)
assert status == 200 and headers["Cache-Control"] == "no-store"
assert set(payload) == {"version", "draft"} and payload["version"] == 1
assert subject["fields"]["subject"] in payload["draft"]

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page(viewport={"width":360,"height":800})
    page.goto(base + "/")
    page.get_by_label("Email or username").fill("a@example.test")
    page.get_by_label("Password").fill((passwords/"a-new").read_text())
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#identity")).to_contain_text(requester)
    page.get_by_role("button", name="Refresh").click()
    expect(page.get_by_text("طلب أ · A", exact=True)).to_be_visible()
    count = page.get_by_role("listitem").count()
    page.get_by_text("Draft a support handoff", exact=True).click()
    page.get_by_label("Subject", exact=True).fill("موضوع تجريبي")
    page.get_by_label("Details", exact=True).fill("NOT_SELECTED_TEST_DETAIL")
    with page.expect_response(lambda resp: resp.url == base + route) as sent:
        page.get_by_role("button", name="Send selected fields to AI").click()
    assert sent.value.status == 200
    assert sent.value.request.post_data_json == {"version":1,"fields":{"subject":"موضوع تجريبي"}}
    expect(page.get_by_label("AI suggestion")).to_have_value(sent.value.json()["draft"])
    assert "NOT_SELECTED_TEST_DETAIL" not in sent.value.json()["draft"]
    expect(page.get_by_label("Handoff draft")).to_be_hidden()
    page.get_by_role("button", name="Use suggestion", exact=True).click()
    expect(page.get_by_label("Handoff draft")).to_be_visible()
    assert page.get_by_role("listitem").count() == count
    browser.close()

# Browser and HTTP calls share the real account budget; anonymous and bad DTOs do not.
for _ in range(8):
    assert post(a, route, subject)[0] == 200
assert post(a, route, subject)[0] == 429
assert post(a, "/api/auth/logout", {})[0] == 200
assert post(a, route, subject)[0] == 401
print("PASS local reference adapter: real requester session, wrong role, exact origin, strict DTO, bounded rate, Arabic mobile and no ticket mutation")


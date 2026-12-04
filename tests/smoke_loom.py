"""Run once against a disposable loopback instance using the converted schema."""
import json
import secrets
import sys
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

BASE = sys.argv[1].rstrip("/")
if urlsplit(BASE).hostname != "127.0.0.1":
    sys.exit("Use a disposable loopback instance only.")
RESOURCE = "/api/resource/" + quote("ClassDesk Bridge Registration")
NAME = "ليان خالد (Layan)"
NOTE = "سجل تجريبي / Fictional record\nSecond line"


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def call(session, path, statuses, method="GET", body=None):
    if isinstance(statuses, int):
        statuses = (statuses,)
    request = Request(
        BASE + path, data=None if body is None else json.dumps(body).encode(),
        method=method, headers={"Content-Type": "application/json"},
    )
    try:
        response = session.open(request, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        payload = response.read().decode()
        assert response.code in statuses, (method, path, response.code, payload)
    return json.loads(payload) if payload.startswith(("{", "[")) else payload


guest = client()
assert call(guest, "/api/health", 200) == "ok"
call(guest, RESOURCE, (401, 403))
admin = client()
call(admin, "/api/auth/login", 200, "POST", {"email": "Administrator", "password": "admin"})
doc = call(admin, RESOURCE, 201, "POST", {"student_name": NAME, "note": NOTE})["data"]
key = doc["id"]
assert isinstance(key, str) and key.isdecimal() and "name" not in doc, doc
path = f"{RESOURCE}/{key}"
assert call(admin, path, 200)["data"]["note"] == NOTE
assert [rec["id"] for rec in call(admin, RESOURCE + "?search_term=" + quote(NAME), 200)["data"]] == [key]

reader = client()
credentials = {
    "email": f"reader-{secrets.token_hex(4)}@example.test",
    "password": secrets.token_urlsafe(24),
}
call(reader, "/api/auth/signup", 201, "POST", credentials)
assert call(reader, "/api/auth/login", 200, "POST", credentials)["roles"] == ["All"]
assert call(reader, path, 200)["data"]["student_name"] == NAME
call(reader, RESOURCE, 403, "POST", {"student_name": "not allowed"})
call(reader, path, 403, "PUT", {"student_name": "not allowed"})
call(reader, path, 403, "DELETE")
assert call(admin, path, 200)["data"]["student_name"] == NAME
call(admin, path, (200, 204), "DELETE")
call(admin, path, 404)
print("PASS: generated Loom table and REST, generated id, mixed-script round trip, search, guest read denied, read-only role cannot add/edit/delete, admin delete")

PRIVATE = "/api/resource/" + quote("ClassDesk Private Notes")
call(guest, PRIVATE, (401, 403))
note = call(admin, PRIVATE, 201, "POST", {"title": "خاص / Private", "body": NOTE})["data"]
private_path = f"{PRIVATE}/{note['id']}"
assert call(admin, private_path, 200)["data"]["body"] == NOTE
call(reader, PRIVATE, 403)
call(reader, private_path, 403)
call(admin, private_path, (200, 204), "DELETE")
print("PASS: second generated DocType, signed-in non-admin cannot list or read administrator-only notes")

"""Synthetic authentication and owner-scoped Help Desk proof."""
import json
import subprocess
import sys
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote,urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

base, phase, directory, cli = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
directory = Path(directory)
resource = "/api/resource/" + quote("ClassDesk Help Desk Ticket")
own = "/api/method/classdesk_helpdesk.my_tickets"
auth = "/api/auth/login"
requester = "ClassDesk Help Desk Requester"
agent_role = "ClassDesk Help Desk Agent"


def client():
    return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def call(session, path, status, body=None):
    req = Request(base+path, data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type":"application/json"})
    try:
        response = session.open(req, timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == status, (path,response.status,status)
        return json.loads(response.read()) if status in (200,201) else None


def login(label, status=200, secret=None):
    session=client()
    email="Administrator" if label=="admin" else label+"@example.test"
    data=call(session, auth, status, {"email":email,"password":(directory/(secret or label)).read_text()})
    return session, data


def rotate(label, secret, accepted):
    replacement = (directory / secret).read_bytes()
    email = "Administrator" if label == "admin" else label + "@example.test"
    result = subprocess.run(
        [cli, "local-account", "rotate-password", email],
        input=replacement,
        capture_output=True,
        check=False,
    )
    output = result.stdout + result.stderr
    assert replacement not in output and b"$argon2id$" not in output
    assert (result.returncode == 0) is accepted



call(client(), "/api/auth/signup", 404, {})
call(client(), auth, 401, {"email":"Administrator","password":"admin"})
admin, data=login("admin")
assert data["roles"] == ["Administrator","System Manager","All"]
call(admin,"/api/resource/User",403)
a, data=login("a", secret="a" if phase == "create" else "a-new")
assert data["roles"] == [requester]
agent, data=login("agent")
assert data["roles"] == [agent_role]
if phase=="create":
    b,data=login("b")
    assert data["roles"] == [requester]
    ta=call(a,resource,201,{"subject":"طلب أ · A","details":"تجريبي"})["data"]["id"]
    tb=call(b,resource,201,{"subject":"طلب ب · B","details":"Synthetic"})["data"]["id"]
    assert [t["id"] for t in call(a,own,200,{})["message"]["tickets"]]==[ta]
    assert [t["id"] for t in call(b,own,200,{})["message"]["tickets"]]==[tb]
    assert call(agent,f"{resource}/{ta}/submit",200,{})["data"]["workflow_state"]=="Resolved"
    rotate("admin", "a-new", False)
    rotate("missing", "a-new", False)
    rotate("a", "a", False)
    call(a, "/api/session", 200)
    rotate("a", "a-new", True)
    call(a, "/api/session", 401)
    login("a", 401)
    a_new, data = login("a", secret="a-new")
    assert data["roles"] == [requester]
    assert [t["id"] for t in call(a_new, own, 200, {})["message"]["tickets"]] == [ta]
    assert [t["id"] for t in call(b, own, 200, {})["message"]["tickets"]] == [tb]
    print("PASS rotation revoked the old cookie and password without affecting another requester")
    subprocess.run([cli,"local-account","disable","b@example.test"],check=True,capture_output=True)
    call(b,"/api/session",401)
    login("b",403)
    rotate("b", "a-new", False)
    login("b", 403, secret="a-new")
    print("PASS synthetic admin, requesters A/B, agent, isolated tickets, and immediate disable")
else:
    login("a",401)
    login("b",403)
    assert call(a,own,200,{})["message"]["tickets"][0]["workflow_state"]=="Resolved"
    assert len(call(agent,resource,200)["data"])==2
    print("PASS restart preserved the new credential, roles, disabled identity and ticket state")

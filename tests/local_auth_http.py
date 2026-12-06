"""Verify default and opt-in auth against disposable loopback Loom only."""
import json
import secrets
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

base, mode, secret_path = sys.argv[1:]
assert urlsplit(base).hostname == "127.0.0.1"
client = build_opener(ProxyHandler({}))


def request(endpoint, status, body):
    req = Request(
        base + endpoint, json.dumps(body).encode(),
        {"Content-Type":"application/json"}, method="POST",
    )
    try:
        response = client.open(req, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status, (endpoint, response.status, status)
        return json.loads(response.read()) if status == 200 else None


login = "/api/auth/login"
signup = "/api/auth/signup"
user = {"email":f"qa-{secrets.token_hex(6)}@example.test", "password":secrets.token_urlsafe(24)}
if mode == "demo":
    assert "Administrator" in request(login, 200, {"email":"Administrator", "password":"admin"})["roles"]
    request(signup, 201, user)
    print("PASS default demo retained: demo administrator and disposable signup")
elif mode == "closed":
    request(signup, 404, user)
    request(login, 401, {"email":"Administrator", "password":"admin"})
    password = Path(secret_path).read_text(encoding="ascii")
    assert "Administrator" in request(login, 200, {"email":"Administrator", "password":password})["roles"]
    print("PASS closed mode: signup absent, demo password denied, generated administrator works")
else:
    sys.exit("Unknown test mode")

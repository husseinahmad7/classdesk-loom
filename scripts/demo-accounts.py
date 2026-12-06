"""Create two synthetic app accounts with random passwords in a disposable Loom."""
import getpass
import json
import secrets
import sys
from http.cookiejar import CookieJar
from urllib.parse import quote, urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

if len(sys.argv) != 2:
    raise SystemExit("Usage: python3 scripts/demo-accounts.py http://127.0.0.1:PORT")
base = sys.argv[1].rstrip("/")
url = urlsplit(base)
if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
        or url.username or url.password or url.path or url.query or url.fragment):
    raise SystemExit("Use only the local disposable Loom instance on 127.0.0.1.")
if input("Create two fictional accounts in this disposable local database? [yes/no] ") != "yes":
    raise SystemExit("Nothing changed.")
browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))


def call(path, method="GET", data=None):
    payload = None if data is None else json.dumps(data).encode()
    request = Request(base+path, payload, {"Content-Type": "application/json"}, method=method)
    with browser.open(request, timeout=8) as response:
        return json.load(response)


config = call("/config.json")
admin = getpass.getpass("Local Administrator password: ")
login = call("/api/auth/login", "POST", {"email": "Administrator", "password": admin})
if "Administrator" not in login["roles"]:
    raise SystemExit("The local account does not have the Administrator role.")
assignments = (
    (("requester-a", "requester"), ("requester-b", "requester"), ("agent", "agent"))
    if config.get("profile") == "helpdesk" else (("clerk", "clerk"), ("reviewer", "reviewer"))
)
for key, field in assignments:
    role = config[field]
    call("/api/resource/Role/" + quote(role, safe=""))
    email = f"{key}-{secrets.token_hex(4)}@example.test"
    password = secrets.token_urlsafe(20)
    call("/api/auth/signup", "POST", {"email": email, "password": password})
    call("/api/resource/User/" + quote(email, safe=""), "PUT", {"roles_json": [role]})
    print(f"Fictional {role}: {email}\nTemporary password: {password}")
